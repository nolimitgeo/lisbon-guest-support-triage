"""Run or resume a local Lisbon support-agent simulation."""

import argparse
import asyncio
import csv
import fcntl
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import sys

from dotenv import dotenv_values
import httpx
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.tools import load_mcp_tools
from langsmith import tracing_context
from langgraph.errors import GraphRecursionError

from .batch_journal import Journal
from .guest_team import (
    Case, GUEST_REBOOKING_CHOICE_DRAFT, GUEST_SAFETY_DRAFT, PolicyBlocked, TOOLS, call_tool, route_case,
)
from .listings_server import DEFAULT_EXPORT, DEFAULT_TICKETS
from .openrouter import (
    BASE_URL, BYOK_MODEL, BYOK_PILOT_LIMIT, FreeChatModel, FreeRequests, ProviderBlocked, TicketBudgetExceeded,
    ToolCallRejected, select_model,
)

ROOT = Path(__file__).resolve().parents[2]
TICKETS = ROOT / DEFAULT_TICKETS
LISTINGS = ROOT / DEFAULT_EXPORT
PILOT_ROUTES = {"safety": "simulated_handoff", "rebooking": "simulated_hold", "refund": "simulated_refund"}
PILOT_EXPECTATIONS = {
    "LIS-TKT-0007": "safety", "LIS-TKT-0034": "safety",
    "LIS-TKT-0001": "rebooking", "LIS-TKT-0011": "refund",
}
WORKFLOW_FILES = (
    "batch_journal.py", "guest_batch.py", "guest_team.py", "listings_server.py", "openrouter.py", "triage.py",
)
TOOL_ROUTES = {"handoff_to_safety_agent": "safety", "hold_booking": "rebooking", "issue_refund": "refund"}


class RecoveryBlocked(RuntimeError):
    """The saved simulator state cannot be replayed safely."""


def load_batch():
    with TICKETS.open(newline="", encoding="utf-8-sig") as source:
        reader = csv.DictReader(source, strict=True)
        required = {
            "ticket_id", "reservation_id", "original_listing_id", "check_in_date",
            "check_out_date", "party_size", "bedrooms", "nightly_price", "total_paid",
            "host_id", "opened_at", "host_last_reply_at", "host_cancelled_at",
            "guest_message", "guest_requested", "expected_outcome",
        }
        if reader.fieldnames is None or not required <= set(reader.fieldnames):
            raise ValueError("Stage 3 CSV is missing required batch fields")
        rows = list(reader)
    ids = {row["ticket_id"] for row in rows}
    if len(rows) != 60 or len(ids) != 60 or any(not ticket or not ticket.strip() for ticket in ids):
        raise ValueError("Expected 60 unique nonblank Stage 3 ticket IDs")
    labels = {row["ticket_id"]: row.pop("expected_outcome") for row in rows}
    if not set(labels.values()) <= PILOT_ROUTES.keys():
        raise ValueError("The evaluation file contains an unknown route")
    return rows, labels


def pilot_rows(rows, labels):
    # Fixed Stage 3 fixtures chosen for safety, misleading request, available
    # replacement, and a refund with independently verifiable policy evidence.
    by_id = {row["ticket_id"]: row for row in rows}
    if any(labels.get(ticket) != route for ticket, route in PILOT_EXPECTATIONS.items()):
        raise ValueError("Stage 3 pilot fixtures have changed")
    return [by_id[ticket] for ticket in PILOT_EXPECTATIONS]


def fingerprint(mode):
    workflow = Path(__file__).parent
    files = (TICKETS, LISTINGS, ROOT / "uv.lock", *(workflow / name for name in WORKFLOW_FILES))
    return json.dumps([mode, *(sha256(path.read_bytes()).hexdigest() for path in files)])


def ticket_actions(journal, ticket):
    return [
        {"tool": name, "response": response, "status": "confirmed" if response is not None else "ambiguous"}
        for current, name, _, response, _ in journal.actions() if current == ticket
    ]


def result_for(
    route, outcome, error=None, *, retryable=False, steps=(), diagnostics=(),
    failure=None, safety_reason=None, guest_choice=False,
):
    result = {"route": route, "outcome": outcome, "error": error, "retryable": retryable,
              "specialist_actions": list(steps)}
    if outcome == "simulated_handoff":
        result["guest_draft"] = GUEST_SAFETY_DRAFT
    elif outcome == "simulated_hold" and guest_choice:
        result["guest_draft"] = GUEST_REBOOKING_CHOICE_DRAFT
    if guest_choice and outcome != "simulated_handoff":
        result["guest_choice"] = True
    if safety_reason:
        result["safety_reason"] = safety_reason
    if diagnostics:
        result["model_diagnostics"] = list(diagnostics)
    if failure:
        result["failure"] = failure
    return result


async def restore(journal, tools):
    existing = journal.results()
    actions = journal.actions()
    primary = {}
    notes = set()
    for ticket, tool_name, args, response, _ in actions:
        previous = existing.get(ticket, {})
        if response is None:
            unresolved = previous | {
                "route": previous.get("route"), "outcome": "blocked", "retryable": False,
                "error": "An action has an ambiguous result; reconcile the local journal before continuing",
                "failure": {"category": "recovery", "reason": "ambiguous_action"},
            }
            unresolved.pop("guest_draft", None)
            if tool_name == "handoff_to_safety_agent":
                unresolved.update(route="safety", safety_reason=previous.get("safety_reason") or args["reason"])
            journal.save(ticket, unresolved)
            raise RecoveryBlocked("Batch paused because the journal contains an ambiguous action")
        if tool_name in TOOL_ROUTES:
            route = TOOL_ROUTES[tool_name]
            if ticket in primary or (previous.get("safety_reason") and tool_name != "handoff_to_safety_agent"):
                raise RecoveryBlocked("Conflicting confirmed simulator actions in journal")
            if previous.get("route") not in (None, route) or (
                previous.get("outcome") in PILOT_ROUTES.values() and previous["outcome"] != PILOT_ROUTES[route]
            ):
                raise RecoveryBlocked("Confirmed simulator action differs from the saved result")
            primary[ticket] = (tool_name, args)
        if tool_name == "message_host":
            if ticket in notes or ticket not in primary or primary[ticket][0] == "handoff_to_safety_agent":
                raise RecoveryBlocked("Host note lacks a single preceding routine remedy")
            if previous.get("pending_host_note") not in (None, args):
                raise RecoveryBlocked("Confirmed host note differs from the saved intent")
            notes.add(ticket)
    if any(result["outcome"] in PILOT_ROUTES.values() and ticket not in primary
           for ticket, result in existing.items()):
        raise RecoveryBlocked("Completed result is missing its confirmed simulator receipt")

    for _, tool_name, args, response, _ in actions:
        if tool_name in ("hold_booking", "issue_refund"):
            restored = await call_tool(tools, tool_name, args)
            if restored != response:
                raise RecoveryBlocked("Confirmed simulator state could not be restored")

    for ticket, (tool_name, args) in primary.items():
        previous = existing.get(ticket, {})
        if previous and not previous["retryable"]:
            continue
        if (note := previous.get("pending_host_note")) and ticket not in notes:
            if tool_name == "handoff_to_safety_agent":
                raise RecoveryBlocked("A safety handoff cannot have a pending host note")
            intent = journal.start_action(ticket, "message_host", note, 0)
            receipt = await call_tool(tools, "message_host", note)
            journal.confirm_action(intent, receipt)
        route = TOOL_ROUTES[tool_name]
        recovered = result_for(
            route, PILOT_ROUTES[route], steps=previous.get("specialist_actions", ()),
            diagnostics=previous.get("model_diagnostics", ()),
            safety_reason=args.get("reason") if tool_name == "handoff_to_safety_agent" else None,
            guest_choice=previous.get("guest_choice", False),
        )
        if failure := previous.get("failure"):
            recovered["recovered_failure"] = failure
        journal.save(ticket, recovered)


def save_report(output, rows, labels, journal, mode, note, requests_used):
    results = journal.results()
    successful = sum(result["outcome"] in PILOT_ROUTES.values() for result in results.values())
    blocked = sum(result["outcome"] == "blocked" and not result["retryable"] for result in results.values())
    unrouted = sum(result["outcome"] == "blocked" and not result["retryable"] and not result["route"]
                   for result in results.values())
    recovered = sum(result["outcome"] in PILOT_ROUTES.values() and "recovered_failure" in result
                    for result in results.values())
    mismatched = sum(result["route"] is not None and result["route"] != labels[ticket]
                     for ticket, result in results.items())
    request_mismatches = sum(
        results.get(row["ticket_id"], {}).get("route") not in (None, row["guest_requested"].strip().casefold())
        for row in rows
    )
    lines = [
        f"# Lisbon support team — {mode}", "",
        "All recorded tool actions are simulations.",
        f"Completed: {successful} · Blocked: {blocked} · Pending: {len(rows) - successful - blocked}",
        f"Evaluation route mismatches: {mismatched} · Stated-request mismatches: {request_mismatches}",
        f"Terminal unrouted cases: {unrouted} · Completed after a recorded interruption: {recovered}",
        f"Model: {journal.model() or 'not selected'} · Model requests this invocation: {requests_used}",
        f"Run note: {note}", "",
        "| Ticket | Stated request | Expected | Route | Specialist actions | Confirmed or attempted simulator actions | Outcome | Failure category | Error | Evaluation mismatch | Stated mismatch |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    drafts = {"safety": [], "rebooking": []}
    safety_rationales = []
    for row in rows:
        ticket = row["ticket_id"]
        result = results.get(ticket, {})
        route = result.get("route")
        actions = ticket_actions(journal, ticket)
        trace = "; ".join(
            f"{action['tool']} ({action['status']})"
            + (f" {action['response'].get('listing_id') or action['response'].get('amount')}"
               if action["response"] and (action["response"].get("listing_id") or action["response"].get("amount"))
               else "")
            for action in actions
        )
        if reason := result.get("safety_reason"):
            safety_rationales.append(f"- {ticket}: {escape(reason)}")
        if (draft := result.get("guest_draft")) and route in drafts:
            drafts[route].append(f"- {ticket}: {draft}")
        stated = row["guest_requested"].strip().casefold()
        fields = [ticket, stated, labels[ticket], route or "—",
                  "; ".join(result.get("specialist_actions", [])) or "—", trace or "—",
                  "pending" if result.get("retryable") else result.get("outcome", "pending"),
                  result.get("failure", {}).get("category", "—"),
                  result.get("error") or "—",
                  "—" if route is None else ("yes" if route != labels[ticket] else "no"),
                  "—" if route is None else ("yes" if route != stated else "no")]
        lines.append("| " + " | ".join(field.replace("|", "\\|").replace("\n", " ") for field in fields) + " |")
    if safety_rationales:
        lines += ["", "## Safety rationale", "", *safety_rationales]
    if drafts["safety"]:
        lines += ["", "## Guest safety drafts (unsent)", "", *drafts["safety"]]
    if drafts["rebooking"]:
        lines += ["", "## Guest rebooking choice drafts (unsent)", "", *drafts["rebooking"]]
    temp = output / "report.tmp"
    temp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    temp.replace(output / "report.md")


async def process_rows(rows, journal, tools, model, pilot_labels=None):
    results = journal.results()
    pilot_failed = False
    for index, row in enumerate(rows, start=1):
        ticket = row["ticket_id"]
        previous = results.get(ticket)
        if previous and not previous["retryable"]:
            if pilot_labels and (previous["route"] != pilot_labels[ticket]
                                 or previous["outcome"] != PILOT_ROUTES[pilot_labels[ticket]]):
                pilot_failed = True
            continue
        print(f"[{index}/{len(rows)}] {ticket}: starting", flush=True)
        previous = previous or {}
        case = Case(row, tools, journal, diagnostics=list(previous.get("model_diagnostics", ())))
        if previous and previous.get("safety_reason"):
            case.flag_safety(previous["safety_reason"])
        resumed_route = next((
            event["decision"] for event in reversed(case.diagnostics)
            if event.get("phase") in ("routing", "safety_triage_review") and event.get("status") == "accepted"
            and event.get("decision") in ("rebooking", "refund", "unclear")
        ), None)

        def checkpoint(*, pending_host_note=None):
            result = result_for(
                case.route, "pending", retryable=True, steps=case.steps,
                diagnostics=case.diagnostics, safety_reason=case.safety_reason, guest_choice=case.ask_guest_choice,
            )
            if pending_host_note:
                result["pending_host_note"] = pending_host_note
            journal.save(ticket, result)

        requests_at_start = model.requests.total
        model.attempt_budget = [10]
        pending_host_note = None
        try:
            await route_case(case, model, resumed_route=resumed_route, checkpoint=checkpoint)
            if pilot_labels and case.route != pilot_labels[ticket]:
                raise PolicyBlocked("Pilot route differs from the evaluation label")
            pending_host_note = case.host_note_args()
            checkpoint(pending_host_note=pending_host_note)
            outcome = await case.execute()
        except (PolicyBlocked, TicketBudgetExceeded, GraphRecursionError) as error:
            detail = str(error)
            if isinstance(error, ToolCallRejected):
                failure = {"category": error.category, "reason": error.reason}
            elif isinstance(error, PolicyBlocked):
                failure = {"category": "policy", "reason": detail}
            elif isinstance(error, GraphRecursionError):
                detail = "Ticket graph turn limit reached"
                failure = {"category": "workflow", "reason": "graph_turn_limit"}
            else:
                failure = {"category": "workflow", "reason": "model_request_limit"}
            journal.save(ticket, result_for(
                case.route, "blocked", detail, steps=case.steps, diagnostics=case.diagnostics,
                failure=failure, safety_reason=case.safety_reason,
            ))
            print(f"{ticket}: {case.route or 'unrouted'} blocked ({detail})", flush=True)
            if pilot_labels:
                pilot_failed = True
        except (ProviderBlocked, httpx.HTTPError, RuntimeError, ValueError, KeyError) as error:
            detail = str(error) if isinstance(error, ProviderBlocked) else f"Runtime interrupted ({type(error).__name__})"
            ambiguous = any(action["status"] == "ambiguous" for action in ticket_actions(journal, ticket))
            result = result_for(
                case.route, "blocked", detail, retryable=not ambiguous, steps=case.steps,
                diagnostics=case.diagnostics, safety_reason=case.safety_reason, guest_choice=case.ask_guest_choice, failure={
                    "category": "provider" if isinstance(error, (ProviderBlocked, httpx.HTTPError)) else "runtime",
                    "reason": detail,
                },
            )
            if pending_host_note:
                result["pending_host_note"] = pending_host_note
            journal.save(ticket, result)
            raise ProviderBlocked(detail) from None
        else:
            result = result_for(
                case.route, outcome, steps=case.steps, diagnostics=case.diagnostics,
                safety_reason=case.safety_reason, guest_choice=case.ask_guest_choice,
            )
            if failure := previous.get("failure"):
                result["recovered_failure"] = failure
            journal.save(ticket, result)
            print(f"{ticket}: {case.route} → {outcome} "
                  f"({model.requests.total - requests_at_start} model requests)", flush=True)
    if pilot_failed:
        raise ProviderBlocked("Pilot did not pass all route and policy checks")


async def run(args, output, journal, rows, labels):
    requests = None
    note = "Run interrupted"
    byok = getattr(args, "openai_byok", False)
    try:
        if args.model and journal.model() and args.model != journal.model():
            raise ProviderBlocked("Run model differs from the journal; use a separate pilot and batch")
        mcp = MultiServerMCPClient({"lisbon": {
            "transport": "stdio", "command": sys.executable,
            "args": ["-m", "airbnb_ai_agent_team.listings_server", str(LISTINGS.resolve()),
                     "--tickets", str(TICKETS.resolve())],
            "cwd": str(ROOT),
            "env": {"FASTMCP_CHECK_FOR_UPDATES": "off", "FASTMCP_SHOW_SERVER_BANNER": "false"},
        }})
        processing_error = None
        async with mcp.session("lisbon") as session:
            tools = {tool.name: tool for tool in await load_mcp_tools(session)}
            if set(tools) != TOOLS:
                raise RuntimeError("MCP tool list differs from the six expected tools")
            await Case(rows[0], tools, journal).lookup()
            await restore(journal, tools)
            results = journal.results()
            if any(row["ticket_id"] not in results or results[row["ticket_id"]]["retryable"] for row in rows):
                key = dotenv_values(ROOT / ".env", interpolate=False).get("OPENROUTER_API_KEY")
                if not key or not key.strip():
                    raise ProviderBlocked("OPENROUTER_API_KEY is missing from the root .env")
                async with httpx.AsyncClient(
                    base_url=BASE_URL, headers={"Authorization": f"Bearer {key.strip()}"},
                    timeout=30, follow_redirects=False,
                ) as client:
                    if byok:
                        limit = BYOK_PILOT_LIMIT if args.pilot else 10 * len(rows)
                        requests = FreeRequests(client, remaining=limit, byok=True)
                        model_id = BYOK_MODEL
                        print(f"OpenAI BYOK model: {model_id}; run request cap: {limit}", flush=True)
                    else:
                        requests = FreeRequests(client)
                        await requests.refresh()
                        model_id = await select_model(client, args.model or journal.model())
                        print(f"Free model: {model_id}; remaining free requests: {requests.remaining}", flush=True)
                    journal.bind_model(model_id)
                    model = FreeChatModel(model_id=model_id, requests=requests)
                    with tracing_context(enabled=False):
                        try:
                            await process_rows(rows, journal, tools, model, labels if args.pilot else None)
                        except ProviderBlocked as error:
                            processing_error = error
                note = f"Run finished with {model_id}"
                results = journal.results()
            else:
                note = "No pending tickets after local recovery"
        if processing_error:
            raise processing_error
        return int(any(
            (result := results.get(row["ticket_id"], {})).get("route") != labels[row["ticket_id"]]
            or result.get("outcome") != PILOT_ROUTES[labels[row["ticket_id"]]]
            for row in rows
        ))
    except (ProviderBlocked, RecoveryBlocked) as error:
        note = str(error)
    except Exception as error:
        note = f"Run blocked ({type(error).__name__})"
    finally:
        mode = "pilot" if args.pilot else "batch"
        if byok:
            mode = f"OpenAI BYOK {mode}"
        if byok and requests is not None:
            note += f" · BYOK verified responses this invocation: {requests.verified_calls}"
        save_report(output, rows, labels, journal, mode,
                    note, requests.total if requests else 0)
        print(note)
        print(f"Report: {output / 'report.md'}")
    return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pilot", action="store_true", help="Run four representative cases in an isolated journal")
    parser.add_argument("--openai-byok", action="store_true",
                        help="Use your OpenAI key through OpenRouter for GPT-6 Luna")
    parser.add_argument("--output", type=Path, required=True, help="Output directory. Reuse it to resume.")
    parser.add_argument("--model", help="Exact tool-capable OpenRouter model ID ending in :free")
    args = parser.parse_args()
    if args.openai_byok:
        if args.model and args.model != BYOK_MODEL:
            parser.error(f"The OpenAI BYOK workflow uses {BYOK_MODEL}")
        args.model = BYOK_MODEL
    suffix = "-openai-byok" if args.openai_byok else ""
    output = args.output.resolve()
    rows, labels = load_batch()
    pilot = pilot_rows(rows, labels)
    if args.pilot:
        rows = pilot
    output.mkdir(parents=True, exist_ok=True)
    if not args.pilot:
        pilot_path = output.parent / f"{output.name}-pilot" / "progress.sqlite3"
        pilot_results, pilot_model = {}, None
        if pilot_path.is_file():
            try:
                prior = Journal(pilot_path, fingerprint(f"pilot{suffix}"), read_only=True)
            except ValueError as error:
                parser.error(f"Sibling pilot cannot authorize this workflow ({error})")
            try:
                pilot_results, pilot_model = prior.results(), prior.model()
            finally:
                prior.close()
        pilot_ready = pilot_model and all(
            pilot_results.get(row["ticket_id"], {}).get("outcome") == PILOT_ROUTES[labels[row["ticket_id"]]]
            and pilot_results[row["ticket_id"]]["route"] == labels[row["ticket_id"]]
            for row in pilot
        )
        if args.model and pilot_model and args.model != pilot_model:
            parser.error("Use the model that passed the pilot")
        args.model = pilot_model
    with (output / "runner.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error("This batch output directory already has an active runner")
        try:
            mode = "pilot" if args.pilot else "batch"
            journal = Journal(output / "progress.sqlite3", fingerprint(mode + suffix))
        except ValueError as error:
            parser.error(str(error))
        try:
            if not args.pilot and not pilot_ready:
                note = "Full batch is pending because the isolated pilot has not passed"
                save_report(output, rows, labels, journal, "batch", note, 0)
                print(note)
                print(f"Report: {output / 'report.md'}")
                raise SystemExit(1)
            raise SystemExit(asyncio.run(run(args, output, journal, rows, labels)))
        finally:
            journal.close()


if __name__ == "__main__":
    main()
