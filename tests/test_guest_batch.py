import asyncio
from decimal import Decimal
import json
import sqlite3
import sys
from types import SimpleNamespace

import httpx
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.tools import load_mcp_tools
import pytest

from airbnb_ai_agent_team import guest_batch
from airbnb_ai_agent_team.batch_journal import Journal
from airbnb_ai_agent_team.guest_batch import (
    fingerprint, load_batch, pilot_rows, process_rows, restore, result_for, run,
)
from airbnb_ai_agent_team.guest_team import Case, PolicyBlocked, TOOLS, declined_rebooking, route_case
from airbnb_ai_agent_team.openrouter import BYOK_MODEL, FreeChatModel, FreeRequests, ProviderBlocked, ToolCallRejected


@pytest.fixture(autouse=True)
def batch_exports(monkeypatch, synthetic_tickets, synthetic_listings):
    monkeypatch.setattr(guest_batch, "TICKETS", synthetic_tickets)
    monkeypatch.setattr(guest_batch, "LISTINGS", synthetic_listings)
    monkeypatch.setattr(guest_batch, "PILOT_EXPECTATIONS", {
        "fixture-medical": "safety", "fixture-threat": "safety",
        "fixture-booking": "rebooking", "fixture-refund": "refund",
    })


def case_row(rows, name):
    return next(row for row in rows if row["ticket_id"] == f"fixture-{name}")


def mcp_client():
    return MultiServerMCPClient({"local": {
        "transport": "stdio", "command": sys.executable,
        "args": ["-m", "airbnb_ai_agent_team.listings_server", str(guest_batch.LISTINGS),
                 "--tickets", str(guest_batch.TICKETS)],
        "env": {"FASTMCP_CHECK_FOR_UPDATES": "off", "FASTMCP_SHOW_SERVER_BANNER": "false"},
    }})


def model_with_responses(responses):
    queue = iter(responses)

    def handler(request):
        payload = json.loads(request.content)
        assert payload["model"] == "fixture:free"
        assert payload["provider"]["allow_fallbacks"] is False
        assert payload["provider"]["max_price"]["completion"] == 0
        assert "expected_outcome" not in request.content.decode()
        response = next(queue)
        if isinstance(response, dict):
            message = response
        elif isinstance(response, str):
            assert "tools" not in payload
            assert "tool_choice" not in payload
            message = {"content": response}
        else:
            name, arguments = response
            assert name in {item["function"]["name"] for item in payload["tools"]}
            assert payload["tool_choice"] == "required"
            message = {"tool_calls": [{
                "id": f"call-{name}", "function": {"name": name, "arguments": json.dumps(arguments)},
            }]}
        return httpx.Response(200, json={"choices": [{"message": message}]})

    client = httpx.AsyncClient(base_url="https://example.invalid", transport=httpx.MockTransport(handler))
    return client, FreeChatModel(model_id="fixture:free", requests=FreeRequests(client, remaining=20))


def test_mcp_stage_three_pilot_and_recovery(tmp_path):
    async def exercise():
        rows, labels = load_batch()
        safety, misleading, rebook, refund = pilot_rows(rows, labels)
        journal = Journal(tmp_path / "batch.db", "fixture")
        try:
            async with mcp_client().session("local") as session:
                tools = {item.name: item for item in await load_mcp_tools(session)}
                assert set(tools) == TOOLS
                for row in (safety, misleading):
                    case = Case(row, tools, journal)
                    await case.lookup()
                    assert case.safety_reason
                    case.proposed_refund = True
                    case.proposed_listing = "fixture-unused-listing"
                    assert await case.execute() == "simulated_handoff"
                booking = Case(rebook, tools, journal)
                assert "expected_outcome" not in booking.row
                assert rebook["guest_name"] not in booking.model_input().content
                options = await booking.search()
                assert options
                selected = options[0]["listing_id"]
                client, model = model_with_responses([
                    "rebooking",
                    ("search_open_listings", {}),
                    ("hold_booking", {"listing_id": selected}), "finish",
                ])
                async with client:
                    await route_case(booking, model)
                assert booking.route == "rebooking"
                assert await booking.execute() == "simulated_hold"
                assert selected not in {option["listing_id"] for option in await booking.search()}

                refund_case = Case(refund | {
                    "guest_message": "I already booked a hotel and want a refund.",
                }, tools, journal)
                client, model = model_with_responses([
                    "refund", ("issue_refund", {}), "finish",
                ])
                async with client:
                    await route_case(refund_case, model)
                assert await refund_case.execute() == "simulated_refund"
                with pytest.raises(PolicyBlocked, match="already has a simulated remedy"):
                    await refund_case.execute()
            async with mcp_client().session("local") as session:
                tools = {item.name: item for item in await load_mcp_tools(session)}
                await restore(journal, tools)
                assert journal.results()[rebook["ticket_id"]]["outcome"] == "simulated_hold"
                assert journal.results()[refund["ticket_id"]]["outcome"] == "simulated_refund"
                assert selected not in {
                    option["listing_id"] for option in await Case(rebook, tools, journal).search()
                }
        finally:
            journal.close()

    asyncio.run(exercise())


@pytest.mark.parametrize("decision", ["safety", "finish safety"])
def test_late_review_suspends_pending_remedy(tmp_path, decision):
    async def exercise():
        rows, labels = load_batch()
        _, _, rebook, _ = pilot_rows(rows, labels)
        journal = Journal(tmp_path / "batch.db", "fixture")
        try:
            async with mcp_client().session("local") as session:
                tools = {item.name: item for item in await load_mcp_tools(session)}
                case = Case(rebook, tools, journal)
                options = await case.search()
                client, model = model_with_responses([
                    "unclear",
                    ("search_open_listings", {}),
                    ("hold_booking", {"listing_id": options[0]["listing_id"]}),
                    decision,
                ])
                async with client:
                    await process_rows([rebook], journal, tools, model)
                result = journal.results()[case.ticket]
                if decision == "safety":
                    assert result["route"] == "safety"
                    assert result["outcome"] == "simulated_handoff"
                    assert "refund" not in result["guest_draft"]
                    assert [name for _, name, *_ in journal.actions()] == ["handoff_to_safety_agent"]
                else:
                    assert result["failure"] == {"category": "routing", "reason": "invalid_route_decision"}
                    assert journal.actions() == []
        finally:
            journal.close()

    asyncio.run(exercise())


@pytest.mark.parametrize("message", [
    "We will drive back to our house. Please refund the unused stay.",
    "I am staying with colleagues. No need to rebook. Please refund me.",
    "I have decided to cut the trip short. Please send 275 euros back to us.",
    "I would rather not risk another host. Could you refund the reservation?",
    "I will stay with my aunt instead. Please return the money back to my card.",
    "We will just get a hostel for the final three nights. Do you offer a full refund?",
    "We will stay with friends for the rest of the conference. Please refund this reservation.",
    "I will go to Riverton tomorrow instead and change my plans. Please refund the full stay.",
    "I would rather go home. Please refund all the unused nights.",
    "We are not staying in Lisbon. Please send the refund.",
    "We found a room ourselves. Could you refund this booking?",
    "I will spend the rest of the trip elsewhere. How can I request a refund?",
    "We have decided to go home with our children. Please refund us.",
    "I don't trust another flat now, so please refund my payment and I will book a hotel myself.",
])
def test_clear_decline_scenarios(message):
    assert declined_rebooking(message)


@pytest.mark.parametrize("message", [
    "Refund me, please.",
    "Someone can put me up for the first night. Please refund both nights.",
    "My company may book a hotel. Please refund me.",
    "I don't want another flat downtown. Please find me another by the station.",
    "I don't want this replacement. Please refund me if there's no other choice.",
    "No need to rebook the first night. We still need a place for the rest of the trip.",
    "I will go to the library tomorrow instead and change my plans. Please refund the entire booking.",
])
def test_decline_requires_evidence_for_the_stay(message):
    assert not declined_rebooking(message)


def test_corrects_hold_attempts_and_rechecks_inventory(tmp_path):
    async def exercise():
        rows, _ = load_batch()
        journal = Journal(tmp_path / "batch.db", "fixture")
        try:
            async with mcp_client().session("local") as session:
                tools = {item.name: item for item in await load_mcp_tools(session)}
                case = Case(case_row(rows, "booking"), tools, journal)
                selected = (await case.search())[0]["listing_id"]
                client, model = model_with_responses([
                    "rebooking",
                    ("hold_booking", {"listing_id": selected}),
                    ("lookup_reservation", {}),
                    ("lookup_reservation", {}),
                    ("search_open_listings", {}),
                    ("hold_booking", {"listing_id": " ", "private": "guest@example.invalid"}),
                    ("hold_booking", {"listing_id": selected}),
                    "finish",
                ])
                async with client:
                    await route_case(case, model)
                assert case.proposed_listing == selected
                rejected = [event for event in case.diagnostics if event["status"] == "rejected"]
                assert [event["reason"] for event in rejected] == [
                    "listing_not_offered", "repeated_tool", "missing_listing_id",
                ]
                assert rejected[2]["calls"] == [{
                    "tool": "hold_booking", "arguments": {"listing_id": "[blank]"},
                    "redacted_argument_count": 1, "status": "rejected", "reason": "missing_listing_id",
                }]
                # Another local simulator call consumes the previously offered listing.
                await tools["hold_booking"].ainvoke({"listing_id": selected})
                with pytest.raises(PolicyBlocked, match="no longer comparable and available"):
                    await case.execute()
                assert journal.actions() == []
        finally:
            journal.close()

    asyncio.run(exercise())


def test_batch_journals_routing_and_tool_failures_separately_from_rebooking_choice(tmp_path):
    async def exercise():
        rows, _ = load_batch()
        chosen = [case_row(rows, name) for name in ("cancelled-arrival", "partial-night", "drive-home", "booking")]
        invalid = {"content": "private guest text", "tool_calls": [{
            "id": "private ID", "function": {"name": "hold_booking", "arguments": "private invalid JSON"},
        }]}
        journal = Journal(tmp_path / "batch.db", "fixture")
        try:
            async with mcp_client().session("local") as session:
                tools = {item.name: item for item in await load_mcp_tools(session)}
                listing = (await Case(chosen[1], tools, journal).search())[0]["listing_id"]
                client, model = model_with_responses([
                    "", "",
                    "refund", ("search_open_listings", {}), ("hold_booking", {"listing_id": listing}), "finish",
                    "refund", ("issue_refund", {}), "finish",
                    "rebooking", invalid, invalid,
                ])
                async with client:
                    await process_rows(chosen, journal, tools, model)
            unrouted, ambiguous, clear, malformed = [
                journal.results()[row["ticket_id"]] for row in chosen
            ]
            assert unrouted["failure"] == {"category": "routing", "reason": "missing_route_decision"}
            assert ambiguous["outcome"] == "simulated_hold"
            assert ambiguous["route"] == "rebooking"
            assert ambiguous["guest_draft"].count("?") == 1
            assert "refund" in ambiguous["guest_draft"]
            assert clear["outcome"] == "simulated_refund"
            assert malformed["failure"] == {"category": "tool_call", "reason": "invalid_arguments_json"}
            assert malformed["model_diagnostics"][-1]["calls"] == [{
                "tool": "hold_booking", "status": "rejected", "reason": "invalid_arguments_json",
            }]
            assert "private" not in json.dumps(malformed)
            assert [(ticket, name) for ticket, name, *_ in journal.actions()] == [
                (chosen[1]["ticket_id"], "hold_booking"),
                (chosen[2]["ticket_id"], "issue_refund"),
            ]
        finally:
            journal.close()

    asyncio.run(exercise())


def test_ambiguous_action_blocks_restore(tmp_path):
    journal = Journal(tmp_path / "batch.db", "fixture")
    try:
        journal.start_action("ticket", "hold_booking", {"listing_id": "LST-1"}, Decimal(0))
        with pytest.raises(RuntimeError, match="ambiguous action"):
            asyncio.run(restore(journal, {}))
        assert journal.results()["ticket"]["outcome"] == "blocked"
    finally:
        journal.close()


@pytest.mark.parametrize(("scenario", "triage", "outcome"), [
    ("employer", "refund", "simulated_hold"),
    ("company-hotel", "rebooking", "simulated_hold"),
    ("compare-options", "unclear", "simulated_hold"),
    ("change-plans", "rebooking", "simulated_refund"),
    ("self-arrange", "refund", "simulated_hold"),
])
def test_routine_policy_routes_and_drafts(tmp_path, scenario, triage, outcome):
    from airbnb_ai_agent_team.guest_batch import save_report

    async def exercise():
        rows, labels = load_batch()
        row = case_row(rows, scenario)
        ticket = row["ticket_id"]
        journal = Journal(tmp_path / "batch.db", "fixture")
        try:
            async with mcp_client().session("local") as session:
                tools = {item.name: item for item in await load_mcp_tools(session)}
                if outcome == "simulated_hold":
                    listing = (await Case(row, tools, journal).search())[0]["listing_id"]
                    proposals = [("search_open_listings", {}), ("hold_booking", {"listing_id": listing})]
                else:
                    proposals = [("issue_refund", {})]
                client, model = model_with_responses([triage, *proposals, "finish"])
                async with client:
                    await process_rows([row], journal, tools, model)
                result = journal.results()[ticket]
                assert result["outcome"] == outcome
                if outcome == "simulated_hold":
                    assert result["route"] == "rebooking"
                    assert result["guest_draft"].count("?") == 1
                    assert "decline the replacement and choose a refund" in result["guest_draft"]
                    assert [tool for _, tool, *_ in journal.actions()] == ["hold_booking"]
                    save_report(tmp_path, [row], labels, journal, "test", "Local test", model.requests.total)
                    assert "## Guest rebooking choice drafts (unsent)" in (tmp_path / "report.md").read_text()
                else:
                    assert result["route"] == "refund"
                    assert "guest_draft" not in result
                    assert [tool for _, tool, *_ in journal.actions()] == ["issue_refund"]
        finally:
            journal.close()

    asyncio.run(exercise())


def test_unclear_guest_receives_full_refund_without_comparable_inventory(tmp_path, monkeypatch):
    async def no_comparable_homes(case):
        return []

    async def exercise():
        rows, _ = load_batch()
        row = case_row(rows, "partial-night")
        journal = Journal(tmp_path / "batch.db", "fixture")
        try:
            async with mcp_client().session("local") as session:
                tools = {item.name: item for item in await load_mcp_tools(session)}
                client, model = model_with_responses(["unclear", ("issue_refund", {}), "finish"])
                async with client:
                    await process_rows([row], journal, tools, model)
            result = journal.results()[row["ticket_id"]]
            assert result["route"] == "refund"
            assert result["outcome"] == "simulated_refund"
            assert "guest_draft" not in result
            [(_, tool, args, _, _)] = journal.actions()
            assert tool == "issue_refund"
            assert Decimal(str(args["amount"])) == Decimal(row["total_paid"])
        finally:
            journal.close()

    monkeypatch.setattr(Case, "search", no_comparable_homes)
    asyncio.run(exercise())


def test_restore_preserves_choice_draft_for_confirmed_hold(tmp_path):
    async def exercise():
        rows, _ = load_batch()
        row = case_row(rows, "partial-night")
        journal = Journal(tmp_path / "batch.db", "fixture")
        try:
            async with mcp_client().session("local") as session:
                tools = {item.name: item for item in await load_mcp_tools(session)}
                case = Case(row, tools, journal)
                listing = (await case.search())[0]["listing_id"]
                journal.save(case.ticket, result_for("rebooking", "pending", retryable=True, guest_choice=True))
                await case.record("hold_booking", {"listing_id": listing})
            async with mcp_client().session("local") as session:
                tools = {item.name: item for item in await load_mcp_tools(session)}
                await restore(journal, tools)
            result = journal.results()[case.ticket]
            assert result["outcome"] == "simulated_hold"
            assert result["guest_draft"].count("?") == 1
            assert "refund" in result["guest_draft"]
            assert len(journal.actions()) == 1
        finally:
            journal.close()

    asyncio.run(exercise())


@pytest.mark.parametrize("mode", ["pilot", "batch"])
def test_legacy_journal_cannot_authorize_current_workflow(tmp_path, mode):
    path = tmp_path / "progress.sqlite3"
    current = fingerprint(mode)
    legacy = json.dumps(json.loads(current)[:3])
    journal = Journal(path, legacy)
    journal.close()
    before = path.read_bytes()
    with pytest.raises(ValueError, match="workflow changed"):
        Journal(path, current, read_only=mode == "pilot")
    assert path.read_bytes() == before
    with sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True) as db:
        assert db.execute("SELECT signature FROM batch").fetchone() == (legacy,)


@pytest.mark.parametrize("pilot_mode", ["pilot-openai-byok", "pilot"])
def test_byok_full_batch_requires_matching_byok_pilot(tmp_path, monkeypatch, pilot_mode):
    from airbnb_ai_agent_team.guest_batch import PILOT_ROUTES, main

    rows, labels = load_batch()
    output = tmp_path / "luna"
    pilot_path = tmp_path / "luna-pilot"
    pilot_path.mkdir()
    journal = Journal(pilot_path / "progress.sqlite3", fingerprint(pilot_mode))
    try:
        journal.bind_model(BYOK_MODEL)
        for row in pilot_rows(rows, labels):
            route = labels[row["ticket_id"]]
            journal.save(row["ticket_id"], result_for(route, PILOT_ROUTES[route]))
    finally:
        journal.close()
    calls = []

    async def fake_run(args, output_path, journal, submitted, _labels):
        calls.append((args.openai_byok, args.pilot, args.model, len(submitted)))
        return 0

    monkeypatch.setattr("airbnb_ai_agent_team.guest_batch.run", fake_run)
    monkeypatch.setattr(sys, "argv", ["guest_batch", "--openai-byok", "--output", str(output)])
    with pytest.raises(SystemExit) as result:
        main()
    if pilot_mode == "pilot-openai-byok":
        assert result.value.code == 0
        assert calls == [(True, False, BYOK_MODEL, 60)]
    else:
        assert result.value.code == 2
        assert calls == []


def test_resume_reuses_validated_route_after_provider_interruption(tmp_path):
    async def exercise():
        rows, _ = load_batch()
        row = case_row(rows, "refund")
        path = tmp_path / "batch.db"
        journal = Journal(path, "fixture")
        try:
            client, model = model_with_responses(["", "refund"])
            model.requests.remaining = 2
            async with client:
                with pytest.raises(ProviderBlocked, match="allowance exhausted"):
                    await process_rows([row], journal, {}, model)
            interrupted = journal.results()[row["ticket_id"]]
            assert interrupted["retryable"]
            assert interrupted["route"] == "refund"
            assert [event["status"] for event in interrupted["model_diagnostics"]] == ["rejected", "accepted"]
            assert journal.actions() == []
        finally:
            journal.close()

        journal = Journal(path, "fixture")
        try:
            async with mcp_client().session("local") as session:
                tools = {item.name: item for item in await load_mcp_tools(session)}
                await restore(journal, tools)
                client, model = model_with_responses([("issue_refund", {}), "finish"])
                async with client:
                    await process_rows([row], journal, tools, model)
                    await process_rows([row], journal, tools, model)
            result = journal.results()[row["ticket_id"]]
            assert result["outcome"] == "simulated_refund"
            assert result["model_diagnostics"][2] == {"phase": "routing", "status": "resumed", "decision": "refund"}
            assert result["specialist_actions"][0] == "resumed validated refund route"
            assert result["recovered_failure"]["category"] == "provider"
            assert model.requests.total == 2
            assert [tool for _, tool, *_ in journal.actions()] == ["issue_refund"]
        finally:
            journal.close()

    asyncio.run(exercise())


@pytest.mark.parametrize("note_state", ["unattempted", "confirmed", "ambiguous"])
def test_restore_completes_only_unattempted_note_after_confirmed_refund(tmp_path, note_state):
    async def exercise():
        rows, _ = load_batch()
        row = case_row(rows, "refund")
        ticket = row["ticket_id"]
        path = tmp_path / "batch.db"
        journal = Journal(path, "fixture")
        note = Case(row, {}, journal, host_note=True).host_note_args()
        event = {"phase": "routing", "decision": "refund", "status": "accepted"}
        try:
            journal.save(ticket, result_for("refund", "pending", retryable=True, diagnostics=[event])
                         | {"pending_host_note": note})
            async with mcp_client().session("local") as session:
                tools = {item.name: item for item in await load_mcp_tools(session)}
                case = Case(row, tools, journal)
                await case.record("issue_refund", {"ticket": ticket, "amount": float(row["total_paid"])})
                if note_state == "confirmed":
                    await case.record("message_host", note)
                if note_state == "ambiguous":
                    journal.start_action(ticket, "message_host", note, 0)
        finally:
            journal.close()

        journal = Journal(path, "fixture")
        try:
            async with mcp_client().session("local") as session:
                tools = {item.name: item for item in await load_mcp_tools(session)}
                if note_state == "ambiguous":
                    with pytest.raises(RuntimeError, match="ambiguous action"):
                        await restore(journal, tools)
                else:
                    await restore(journal, tools)
            actions = journal.actions()
            assert [action[1] for action in actions] == ["issue_refund", "message_host"]
            assert (actions[-1][3] is None) == (note_state == "ambiguous")
            result = journal.results()[ticket]
            assert result["model_diagnostics"] == [event]
            assert result["outcome"] == ("blocked" if note_state == "ambiguous" else "simulated_refund")
        finally:
            journal.close()

    asyncio.run(exercise())


@pytest.mark.parametrize(("expected", "status"), [("refund", 0), ("rebooking", 1)])
def test_run_recovers_last_receipt_without_provider_preflight(tmp_path, monkeypatch, expected, status):
    def unexpected_provider_preflight(*args, **kwargs):
        pytest.fail("Local recovery must not read provider credentials")

    async def exercise():
        rows, _ = load_batch()
        row = case_row(rows, "refund")
        ticket = row["ticket_id"]
        journal = Journal(tmp_path / "batch.db", "fixture")
        try:
            async with mcp_client().session("local") as session:
                tools = {item.name: item for item in await load_mcp_tools(session)}
                await Case(row, tools, journal).record(
                    "issue_refund", {"ticket": ticket, "amount": float(row["total_paid"])},
                )
            monkeypatch.setattr("airbnb_ai_agent_team.guest_batch.dotenv_values", unexpected_provider_preflight)
            assert await run(SimpleNamespace(model=None, pilot=False), tmp_path, journal, [row], {ticket: expected}) == status
            assert journal.results()[ticket]["outcome"] == "simulated_refund"
            assert len(journal.actions()) == 1
            assert "Model requests this invocation: 0" in (tmp_path / "report.md").read_text()
        finally:
            journal.close()

    asyncio.run(exercise())


def test_daily_quota_stops_requests():
    async def exercise():
        async with httpx.AsyncClient() as client:
            requests = FreeRequests(client, remaining=0)
            with pytest.raises(ProviderBlocked, match="allowance exhausted"):
                await requests.complete({}, attempt_budget=[10])
            assert requests.total == 0

    asyncio.run(exercise())


def test_required_tool_rejects_text_only_response():
    async def exercise():
        from langchain_core.messages import HumanMessage
        from langchain_core.tools import tool

        from airbnb_ai_agent_team.openrouter import TicketBudgetExceeded

        @tool
        def propose() -> str:
            """Propose a simulated action."""
            return "proposal"

        client, model = model_with_responses([{"content": "Review completed"}] * 2)
        async with client:
            with pytest.raises(TicketBudgetExceeded, match="required tool call"):
                await model.bind_tools([propose], tool_choice="required").ainvoke(
                    [HumanMessage(content="Test required tool use")]
                )

    asyncio.run(exercise())


def test_persistent_429_stops_after_one_retry():
    async def exercise():
        attempts = 0

        def handler(request):
            nonlocal attempts
            if request.url.path.endswith("/key"):
                return httpx.Response(200, json={"data": {"free_model_daily_requests": {"remaining": 50}}})
            attempts += 1
            return httpx.Response(429, headers={"Retry-After": "0"})

        async with httpx.AsyncClient(base_url="https://example.invalid", transport=httpx.MockTransport(handler)) as client:
            requests = FreeRequests(client, remaining=50)
            with pytest.raises(ProviderBlocked, match="HTTP 429"):
                await requests.complete({}, attempt_budget=[10])
            assert attempts == requests.total == 2

    asyncio.run(exercise())


def test_multiple_live_style_calls_prioritize_safety():
    async def exercise():
        from langchain_core.messages import HumanMessage

        def handler(request):
            calls = [
                {"id": str(index), "function": {"name": name, "arguments": "{}"}}
                for index, name in enumerate(("issue_refund", "flag_safety"))
            ]
            return httpx.Response(200, json={"choices": [{"message": {"tool_calls": calls}}]})

        async with httpx.AsyncClient(base_url="https://example.invalid", transport=httpx.MockTransport(handler)) as client:
            model = FreeChatModel(model_id="fixture:free", requests=FreeRequests(client, remaining=5))
            tools = [
                {"type": "function", "function": {"name": name, "description": name,
                                                   "parameters": {"type": "object"}}}
                for name in ("issue_refund", "flag_safety")
            ]
            reply = await model.bind_tools(tools).ainvoke([HumanMessage(content="Test safety priority")])
            assert [call["name"] for call in reply.tool_calls] == ["flag_safety"]

    asyncio.run(exercise())


@pytest.mark.parametrize("malformed_tool", ["search_open_listings", "flag_safety"])
def test_duplicate_read_does_not_discard_valid_call(malformed_tool):
    from langchain_core.messages import HumanMessage
    from langchain_core.tools import tool

    from airbnb_ai_agent_team.openrouter import ToolCallRejected

    @tool
    def search_open_listings() -> list:
        """Read comparable listings."""
        return []

    @tool
    def flag_safety() -> str:
        """Suspend routine remedies."""
        return "Safety flagged"

    async def exercise():
        response = {"tool_calls": [
            {"id": "malformed", "function": {"name": malformed_tool, "arguments": ""}},
            {"id": "valid", "function": {"name": "search_open_listings", "arguments": "{}"}},
        ]}
        client, model = model_with_responses([response, response])
        diagnostics = []
        bound = model.bind_tools(
            [search_open_listings, flag_safety], tool_choice="required", diagnostic=diagnostics.append,
        )
        async with client:
            if malformed_tool == "flag_safety":
                with pytest.raises(ToolCallRejected, match="invalid tool call"):
                    await bound.ainvoke([HumanMessage(content="Review the case")])
            else:
                answer = await bound.ainvoke([HumanMessage(content="Review the case")])
                assert [call["name"] for call in answer.tool_calls] == ["search_open_listings"]
                assert [call["status"] for call in diagnostics[0]["calls"]] == ["rejected", "accepted"]
                assert model.requests.total == 1

    asyncio.run(exercise())


@pytest.mark.parametrize("scenario", ["cancelled-arrival", "check-in-code", "booking"])
@pytest.mark.parametrize("safety_cue", ["", " We have nowhere safe to wait tonight."])
def test_rebooking_and_safety_boundary(tmp_path, scenario, safety_cue):
    async def exercise():
        rows, _ = load_batch()
        row = case_row(rows, scenario)
        ticket = row["ticket_id"]
        row = {**row, "guest_message": row["guest_message"] + safety_cue}
        journal = Journal(tmp_path / "batch.db", "fixture")
        try:
            async with mcp_client().session("local") as session:
                tools = {item.name: item for item in await load_mcp_tools(session)}
                if safety_cue:
                    responses = []
                else:
                    listing = (await Case(row, tools, journal).search())[0]["listing_id"]
                    responses = [
                        "rebooking",
                        ("search_open_listings", {}),
                        ("hold_booking", {"listing_id": listing}),
                        "finish",
                    ]
                client, model = model_with_responses(responses)
                async with client:
                    await process_rows([row], journal, tools, model)
                result = journal.results()[ticket]
                recorded_tools = [name for _, name, *_ in journal.actions()]
                if safety_cue:
                    assert result["route"] == "safety"
                    assert "nowhere_safe_to_wait" in result["safety_reason"]
                    assert recorded_tools == ["handoff_to_safety_agent"]
                    assert model.requests.total == 0
                else:
                    assert result["route"] == "rebooking"
                    assert result["outcome"] == "simulated_hold"
                    assert recorded_tools == ["hold_booking"]
        finally:
            journal.close()

    asyncio.run(exercise())


@pytest.mark.parametrize("flag, expected", [
    ({}, "No verifiable guest excerpt supplied"),
    ({"category": None, "evidence": ["invalid"], "question": 1}, "No verifiable guest excerpt supplied"),
    ({"category": "nowhere_safe_to_wait", "evidence": "Camping outside in a storm."},
     "No verifiable guest excerpt supplied"),
    ({"category": "uncertain_safety", "evidence": "There is water spilling near a live socket.",
      "question": "Can the guest wait away from the socket?"},
     "Guest evidence: There is water spilling near a live socket."),
])
def test_specialist_safety_flag_records_rationale_and_suspends_remedies(tmp_path, flag, expected):
    from airbnb_ai_agent_team.guest_batch import save_report

    async def exercise():
        rows, labels = load_batch()
        row = case_row(rows, "cancelled-arrival")
        ticket = row["ticket_id"]
        if isinstance(flag.get("question"), str):
            row = {**row, "guest_message": row["guest_message"] + " " + flag["evidence"]}
        journal = Journal(tmp_path / "batch.db", "fixture")
        try:
            async with mcp_client().session("local") as session:
                tools = {item.name: item for item in await load_mcp_tools(session)}
                client, model = model_with_responses([
                    "rebooking",
                    ("flag_safety", flag),
                ])
                async with client:
                    await process_rows([row], journal, tools, model)
            result = journal.results()[ticket]
            assert result["route"] == "safety"
            assert result["outcome"] == "simulated_handoff"
            reason = result["safety_reason"]
            assert "rationale needs review" in reason
            assert expected in reason
            if isinstance(flag.get("question"), str):
                assert flag["question"] in reason
            assert "Camping outside in a storm." not in reason
            [(action_ticket, name, args, response, _)] = journal.actions()
            assert action_ticket == ticket
            assert name == "handoff_to_safety_agent"
            assert args["reason"] == reason
            assert response["status"] == "simulated_with_human"
            save_report(tmp_path, [row], labels, journal, "test", "Local test", model.requests.total)
            assert expected in (tmp_path / "report.md").read_text()
        finally:
            journal.close()

    asyncio.run(exercise())


@pytest.mark.parametrize(("response", "reason"), [
    ("", "missing_route_decision"),
    ("  ", "missing_route_decision"),
    ("refund\nrebooking", "invalid_route_decision"),
    ("safety/rebooking", "invalid_route_decision"),
    ("{\"route\":\"rebooking\"", "invalid_route_decision"),
    ("transfer_to_rebooking", "invalid_route_decision"),
    ({"content": ["rebooking"]}, "invalid_route_response"),
    ({"content": "rebooking", "refusal": "Do not proceed"}, "invalid_route_response"),
    ({"content": "rebooking", "function_call": {"name": "transfer_to_rebooking"}}, "invalid_route_response"),
    ({"content": "rebooking", "tool_calls": [{
        "id": "legacy-call",
        "function": {"name": "transfer_to_rebooking", "arguments": ""},
    }]}, "invalid_route_response"),
])
def test_invalid_route_never_dispatches(tmp_path, response, reason):
    async def exercise():
        rows, _ = load_batch()
        row = case_row(rows, "check-in-code")
        journal = Journal(tmp_path / "batch.db", "fixture")
        try:
            attempts = 2 if reason == "missing_route_decision" else 1
            client, model = model_with_responses([response] * attempts)
            async with client:
                await process_rows([row], journal, {}, model)
            result = journal.results()[row["ticket_id"]]
            assert result["failure"] == {"category": "routing", "reason": reason}
            assert result["route"] is None
            assert result["specialist_actions"] == []
            assert result["model_diagnostics"][0]["reason"] == reason
            assert "legacy-call" not in json.dumps(result)
            assert journal.actions() == []
            assert model.requests.total == attempts
        finally:
            journal.close()

    asyncio.run(exercise())


def test_truncated_route_retries_without_accepting_partial_output():
    from langchain_core.messages import SystemMessage

    async def exercise():
        sent = []
        events = []

        def handler(request):
            sent.append(json.loads(request.content))
            first = len(sent) == 1
            return httpx.Response(200, json={
                "choices": [{
                    "finish_reason": "length" if first else "stop",
                    "message": {"content": "rebooking" if first else "safety"},
                }],
                "usage": {"completion_tokens_details": {"reasoning_tokens": 1024 if first else 0}},
            })

        async with httpx.AsyncClient(base_url="https://example.invalid", transport=httpx.MockTransport(handler)) as client:
            model = FreeChatModel(model_id="fixture:free", requests=FreeRequests(client, remaining=5))
            route = await model.choose_route(
                [SystemMessage(content="Choose one route")], choices=("rebooking", "safety"),
                phase="routing", diagnostic=events.append,
            )
        assert route == "safety"
        assert [item["max_tokens"] for item in sent] == [2048, 4096]
        assert [(event["status"], event["finish_reason"]) for event in events] == [
            ("rejected", "length"), ("accepted", "stop"),
        ]

    asyncio.run(exercise())


@pytest.mark.parametrize(("is_byok", "content", "error"), [
    (True, '{"decision":"rebooking"}', None),
    (False, '{"decision":"rebooking"}', ProviderBlocked),
    (None, '{"decision":"rebooking"}', ProviderBlocked),
    (True, '{"decision":"safety","decision":"rebooking"}', ToolCallRejected),
])
def test_openai_byok_route_requires_usage_confirmation_and_one_decision(is_byok, content, error):
    from langchain_core.messages import SystemMessage

    async def exercise():
        events = []

        def handler(request):
            assert request.url.path.endswith("/chat/completions")
            payload = json.loads(request.content)
            assert payload["model"] == BYOK_MODEL
            assert payload["provider"] == {"only": ["openai"], "allow_fallbacks": False, "require_parameters": True}
            assert payload["reasoning"] == {"effort": "none"}
            assert payload["usage"] == {"include": True}
            assert payload["response_format"]["json_schema"]["strict"] is True
            assert payload["response_format"]["json_schema"]["schema"]["properties"]["decision"]["enum"] == [
                "safety", "rebooking",
            ]
            assert "tools" not in payload
            return httpx.Response(200, json={
                "choices": [{"finish_reason": "stop", "message": {"content": content}}],
                "usage": {"is_byok": is_byok, "prompt_tokens": 100, "completion_tokens": 8},
            })

        async with httpx.AsyncClient(base_url="https://example.invalid", transport=httpx.MockTransport(handler)) as client:
            requests = FreeRequests(client, remaining=2, byok=True)
            model = FreeChatModel(model_id=BYOK_MODEL, requests=requests)
            call = model.choose_route(
                [SystemMessage(content="Choose a route")], choices=("safety", "rebooking"),
                phase="routing", diagnostic=events.append,
            )
            if error:
                with pytest.raises(error):
                    await call
            else:
                assert await call == "rebooking"
                assert events[0]["is_byok"] is True
                assert events[0]["prompt_tokens"] == 100
            assert requests.total == 1
            assert requests.verified_calls == (1 if is_byok is True else 0)

    asyncio.run(exercise())


def test_openai_byok_specialist_uses_supported_tool_parameters():
    from langchain_core.messages import HumanMessage
    from langchain_core.tools import tool

    @tool
    def lookup_reservation() -> dict:
        """Read verified reservation details."""
        return {}

    async def exercise():
        def handler(request):
            payload = json.loads(request.content)
            assert payload["provider"]["only"] == ["openai"]
            assert payload["reasoning"] == {"effort": "none"}
            assert payload["tool_choice"] == "required"
            assert "parallel_tool_calls" not in payload
            return httpx.Response(200, json={
                "choices": [{"finish_reason": "tool_calls", "message": {"tool_calls": [{
                    "id": "call-lookup",
                    "function": {"name": "lookup_reservation", "arguments": "{}"},
                }]}}],
                "usage": {"is_byok": True},
            })

        async with httpx.AsyncClient(base_url="https://example.invalid", transport=httpx.MockTransport(handler)) as client:
            requests = FreeRequests(client, remaining=2, byok=True)
            model = FreeChatModel(model_id=BYOK_MODEL, requests=requests)
            result = await model.bind_tools([lookup_reservation], tool_choice="required").ainvoke(
                [HumanMessage(content="Look up reservation")]
            )
            assert [call["name"] for call in result.tool_calls] == ["lookup_reservation"]
            assert requests.verified_calls == 1

    asyncio.run(exercise())


@pytest.mark.parametrize("review", ["safety", "not a valid decision"])
def test_unresolved_triage_safety_still_hands_off(tmp_path, review):
    async def exercise():
        rows, _ = load_batch()
        journal = Journal(tmp_path / "batch.db", "fixture")
        try:
            async with mcp_client().session("local") as session:
                tools = {item.name: item for item in await load_mcp_tools(session)}
                client, model = model_with_responses([" safety\n", review])
                row = case_row(rows, "booking")
                async with client:
                    await process_rows([row], journal, tools, model)
                result = journal.results()[row["ticket_id"]]
                assert result["outcome"] == "simulated_handoff"
                assert result["model_diagnostics"][0]["decision"] == "safety"
                assert [name for _, name, *_ in journal.actions()] == ["handoff_to_safety_agent"]
                assert model.requests.total == 2
        finally:
            journal.close()

    asyncio.run(exercise())


def test_alarming_wording_hands_off_without_waiting_for_model(tmp_path):
    async def exercise():
        rows, _ = load_batch()
        row = case_row(rows, "alarming")
        journal = Journal(tmp_path / "batch.db", "fixture")
        try:
            async with mcp_client().session("local") as session:
                tools = {item.name: item for item in await load_mcp_tools(session)}
                client, model = model_with_responses([])
                async with client:
                    await process_rows([row], journal, tools, model)
                result = journal.results()[row["ticket_id"]]
                assert result["outcome"] == "simulated_handoff"
                assert result["safety_reason"] == "uncertain_safety"
                assert [name for _, name, *_ in journal.actions()] == ["handoff_to_safety_agent"]
                assert model.requests.total == 0
        finally:
            journal.close()

    asyncio.run(exercise())


@pytest.mark.parametrize("scenario, category, evidence", [
    ("waiting", "nowhere_safe_to_wait", "I have been waiting at the door for two hours."),
    ("compare-options", "uncertain_safety", "We need to know what our options are today before we decide anything."),
    ("luggage", "uncertain_safety", "I am standing here with my luggage"),
    ("near-station", "uncertain_safety", "I need another place for tonight near the Central Station."),
    ("lockbox", "uncertain_safety", "The code for the lockbox doesn't work."),
])
def test_routine_evidence_does_not_override_rebooking(tmp_path, scenario, category, evidence):
    async def exercise():
        rows, _ = load_batch()
        row = case_row(rows, scenario)
        journal = Journal(tmp_path / "batch.db", "fixture")
        try:
            async with mcp_client().session("local") as session:
                tools = {item.name: item for item in await load_mcp_tools(session)}
                listing = (await Case(row, tools, journal).search())[0]["listing_id"]
                client, model = model_with_responses([
                    "unclear" if scenario == "compare-options" else "rebooking",
                    ("flag_safety", {"category": category, "evidence": evidence, "question": "Are you safe right now?"}),
                    ("search_open_listings", {}),
                    ("hold_booking", {"listing_id": listing}),
                    "finish",
                ])
                async with client:
                    await process_rows([row], journal, tools, model)
                result = journal.results()[row["ticket_id"]]
                assert result["outcome"] == "simulated_hold"
                assert any(event.get("reason") == "routine_safety_evidence" for event in result["model_diagnostics"])
                assert "safety_reason" not in result
                assert [name for _, name, *_ in journal.actions()] == ["hold_booking"]
        finally:
            journal.close()

    asyncio.run(exercise())


def test_accompanied_family_travel_gets_reviewed_before_handoff(tmp_path):
    async def exercise():
        rows, _ = load_batch()
        row = case_row(rows, "family-travel")
        journal = Journal(tmp_path / "batch.db", "fixture")
        try:
            async with mcp_client().session("local") as session:
                tools = {item.name: item for item in await load_mcp_tools(session)}
                client, model = model_with_responses(["safety", "refund", ("issue_refund", {}), "finish"])
                async with client:
                    await process_rows([row], journal, tools, model)
                result = journal.results()[row["ticket_id"]]
                assert result["outcome"] == "simulated_refund"
                assert result["model_diagnostics"][1]["phase"] == "safety_triage_review"
                assert result["model_diagnostics"][1]["decision"] == "refund"
                assert [name for _, name, *_ in journal.actions()] == ["issue_refund"]
        finally:
            journal.close()

    asyncio.run(exercise())


def test_corrected_safety_flag_can_cite_concrete_hazard(tmp_path):
    async def exercise():
        rows, _ = load_batch()
        row = case_row(rows, "waiting")
        hazard = "There is water spilling near a live socket."
        row = {**row, "guest_message": f"{row['guest_message']} {hazard}"}
        journal = Journal(tmp_path / "batch.db", "fixture")
        try:
            async with mcp_client().session("local") as session:
                tools = {item.name: item for item in await load_mcp_tools(session)}
                client, model = model_with_responses([
                    "rebooking",
                    ("flag_safety", {"category": "uncertain_safety", "evidence": "I have been waiting at the door for two hours."}),
                    ("flag_safety", {"category": "uncertain_safety", "evidence": hazard}),
                ])
                async with client:
                    await process_rows([row], journal, tools, model)
                result = journal.results()[row["ticket_id"]]
                assert result["outcome"] == "simulated_handoff"
                assert hazard in result["safety_reason"]
                assert [name for _, name, *_ in journal.actions()] == ["handoff_to_safety_agent"]
        finally:
            journal.close()

    asyncio.run(exercise())


def test_retry_keeps_recorded_safety_flag(tmp_path):
    from airbnb_ai_agent_team.guest_batch import result_for

    async def exercise():
        rows, _ = load_batch()
        row = case_row(rows, "cancelled-arrival")
        ticket = row["ticket_id"]
        reason = "Specialist safety flag: uncertain_safety (rationale needs review)"
        journal = Journal(tmp_path / "batch.db", "fixture")
        try:
            journal.save(ticket, result_for(
                "safety", "blocked", "Provider interrupted the turn",
                retryable=True, safety_reason=reason,
            ))
            async with mcp_client().session("local") as session:
                tools = {item.name: item for item in await load_mcp_tools(session)}
                client, model = model_with_responses([])
                async with client:
                    await process_rows([row], journal, tools, model)
                assert model.requests.total == 0
            result = journal.results()[ticket]
            assert result["outcome"] == "simulated_handoff"
            assert result["safety_reason"] == reason
            assert [name for _, name, *_ in journal.actions()] == ["handoff_to_safety_agent"]
        finally:
            journal.close()

    asyncio.run(exercise())
