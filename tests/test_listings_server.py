import asyncio
import csv
from decimal import Decimal
from functools import partial

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from airbnb_ai_agent_team.listings_server import create_server

REFUND_TICKET = "fixture-refund"
SAFETY_TICKET = "fixture-medical"
UNKNOWN_TICKET = "unknown-fixture-ticket"
ORIGINAL_HOST = "fixture-original-host"
INVENTORY_HOST = "fixture-inventory-host"
TOTAL_PAID = Decimal("321.45")
QUERY = {
    "check_in_date": "2026-11-16",
    "check_out_date": "2026-11-21",
    "party_size": 2,
    "bedrooms": 1,
    "max_nightly_price": 87.05,
}


@pytest.fixture
def server_factory(synthetic_tickets):
    return partial(create_server, tickets_path=synthetic_tickets)


async def search(server, **overrides):
    async with Client(server) as client:
        result = await client.call_tool("search_open_listings", QUERY | overrides)
        return result.structured_content["listings"]


def test_large_synthetic_export_matches_every_filter(server_factory, synthetic_listings):
    with synthetic_listings.open(newline="", encoding="utf-8") as source:
        rows = list(csv.DictReader(source))
    assert len(rows) == 450
    expected = {
        row["listing_id"]: row["instant_book"] == "True"
        for row in rows
        if row["status"] == "available"
        and row["available_from"] <= QUERY["check_in_date"]
        and row["available_to"] >= QUERY["check_out_date"]
        and int(row["max_guests"]) >= QUERY["party_size"]
        and int(row["bedrooms"]) >= QUERY["bedrooms"]
        and Decimal(row["nightly_price"]) <= Decimal(str(QUERY["max_nightly_price"]))
    }

    results = asyncio.run(search(server_factory(synthetic_listings)))
    assert set(expected.values()) == {True, False}
    assert [row["listing_id"] for row in results] == list(expected)
    assert {row["listing_id"]: row["instant_book"] for row in results} == expected
    assert all(row["status"] == "available" for row in results)


@pytest.fixture
def snapshot(tmp_path):
    target = tmp_path / "listings.csv"
    row = {
        "listing_id": "LST-1",
        "title": "Example flat",
        "neighborhood": "Belem",
        "bedrooms": 1,
        "max_guests": 2,
        "nightly_price": "87.05",
        "available_from": "2026-11-16",
        "available_to": "2026-11-21",
        "status": "available",
        "instant_book": "False",
    }
    with target.open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=row.keys())
        writer.writeheader()
        writer.writerow(row)
        for index, change in enumerate(
            [
                {"status": "on_hold", "instant_book": "True"},
                {"status": "booked", "instant_book": "True"},
                {"max_guests": 1},
                {"bedrooms": 0},
                {"nightly_price": "87.06"},
                {"available_from": "2026-11-17"},
                {"available_to": "2026-11-20"},
                {"instant_book": "True"},
            ],
            start=2,
        ):
            writer.writerow(row | {"listing_id": f"LST-{index}"} | change)
    return target


def test_exact_boundaries_and_snapshot_loaded_once(server_factory, snapshot):
    server = server_factory(snapshot)
    snapshot.unlink()
    results = asyncio.run(search(server))
    assert [(row["listing_id"], row["instant_book"]) for row in results] == [
        ("LST-1", False), ("LST-9", True)
    ]
    assert asyncio.run(search(server, max_nightly_price=87.04)) == []


@pytest.mark.parametrize(
    "overrides",
    [
        {"check_in_date": "2026-11-31"},
        {"check_in_date": "20261116"},
        {"check_out_date": "2026-11-16"},
        {"check_out_date": "2026-11-15"},
        {"party_size": 0},
        {"party_size": True},
        {"bedrooms": -1},
        {"bedrooms": 1.5},
        {"max_nightly_price": -1},
        {"max_nightly_price": "87.05"},
    ],
)
def test_invalid_search_is_a_tool_error(server_factory, snapshot, overrides):
    with pytest.raises(ToolError):
        asyncio.run(search(server_factory(snapshot), **overrides))


def test_missing_and_malformed_export_fail_at_startup(server_factory, snapshot, tmp_path):
    with pytest.raises(FileNotFoundError):
        server_factory(tmp_path / "missing.csv")
    snapshot.write_text("listing_id,status\nLST-1,available\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing CSV columns"):
        server_factory(snapshot)


def test_hold_hides_only_matching_listing_for_other_sessions_and_keeps_csv(server_factory, snapshot):
    original = snapshot.read_bytes()
    server = server_factory(snapshot)

    async def exercise():
        async with Client(server) as holder, Client(server) as observer:
            tools = {tool.name: tool for tool in await holder.list_tools()}
            assert (
                "must never be called on a safety ticket before handoff_to_safety_agent"
                in tools["hold_booking"].description
            )
            before = await observer.call_tool("search_open_listings", QUERY)
            assert [row["listing_id"] for row in before.structured_content["listings"]] == [
                "LST-1", "LST-9"
            ]
            hold = await holder.call_tool("hold_booking", {"listing_id": "LST-1"})
            assert hold.structured_content == {"listing_id": "LST-1", "status": "on_hold"}
            after = await observer.call_tool("search_open_listings", QUERY)
            assert [row["listing_id"] for row in after.structured_content["listings"]] == ["LST-9"]

    asyncio.run(exercise())
    assert snapshot.read_bytes() == original
    assert [row["listing_id"] for row in asyncio.run(search(server_factory(snapshot)))] == [
        "LST-1", "LST-9"
    ]


@pytest.mark.parametrize(
    ("arguments", "error"),
    [
        ({"listing_id": ""}, "nonblank"),
        ({"listing_id": "   "}, "nonblank"),
        ({"listing_id": "LST-unknown"}, "Unknown listing_id"),
        ({"listing_id": "LST-2"}, "on_hold"),
        ({"listing_id": "LST-3"}, "booked"),
        ({"listing_id": 1}, "string"),
        ({}, "listing_id"),
    ],
)
def test_failed_hold_leaves_search_unchanged(server_factory, snapshot, arguments, error):
    async def exercise():
        async with Client(server_factory(snapshot)) as client:
            before = await client.call_tool("search_open_listings", QUERY)
            with pytest.raises(ToolError, match=error):
                await client.call_tool("hold_booking", arguments)
            after = await client.call_tool("search_open_listings", QUERY)
            assert after.structured_content == before.structured_content

    asyncio.run(exercise())


def test_concurrent_holds_have_one_winner(server_factory, snapshot):
    async def exercise():
        server = server_factory(snapshot)
        async with Client(server) as first, Client(server) as second:
            results = await asyncio.gather(
                first.call_tool("hold_booking", {"listing_id": "LST-1"}),
                second.call_tool("hold_booking", {"listing_id": "LST-1"}),
                return_exceptions=True,
            )
            errors = [result for result in results if isinstance(result, ToolError)]
            assert len(errors) == 1 and "on_hold" in str(errors[0])
            successes = [result for result in results if not isinstance(result, Exception)]
            assert len(successes) == 1

    asyncio.run(exercise())


def test_refund_over_cap_is_rejected_and_exact_cap_succeeds(server_factory, snapshot):
    async def exercise():
        async with Client(server_factory(snapshot)) as client:
            tools = {tool.name: tool for tool in await client.list_tools()}
            assert (
                "cannot run on a safety ticket before handoff_to_safety_agent"
                in tools["issue_refund"].description
            )
            ticket = REFUND_TICKET
            with pytest.raises(ToolError, match="exceeds total_paid; no refund recorded"):
                await client.call_tool("issue_refund", {"ticket": ticket, "amount": float(TOTAL_PAID + Decimal("0.01"))})
            refund = await client.call_tool("issue_refund", {"ticket": ticket, "amount": float(TOTAL_PAID)})
            assert refund.structured_content == {
                "ticket_id": ticket, "amount": format(TOTAL_PAID, ".2f"), "status": "simulated"
            }

    asyncio.run(exercise())


@pytest.mark.parametrize(
    ("arguments", "error"),
    [
        ({"ticket": " ", "amount": 1}, "nonblank"),
        ({"ticket": UNKNOWN_TICKET, "amount": 1}, "Unknown ticket ID"),
        ({"ticket": REFUND_TICKET, "amount": 0}, "at least EUR"),
        ({"ticket": REFUND_TICKET, "amount": -10}, "at least EUR"),
        ({"ticket": REFUND_TICKET, "amount": 1.001}, "whole EUR cents"),
        ({"ticket": REFUND_TICKET, "amount": "1"}, "number"),
        ({"ticket": REFUND_TICKET}, "amount"),
    ],
)
def test_invalid_refund(server_factory, snapshot, arguments, error):
    async def exercise():
        async with Client(server_factory(snapshot)) as client:
            with pytest.raises(ToolError, match=error):
                await client.call_tool("issue_refund", arguments)

    asyncio.run(exercise())


def test_refund_blocks_all_safety_tickets_in_export(server_factory, snapshot, synthetic_tickets):
    with synthetic_tickets.open(newline="", encoding="utf-8") as source:
        safety_ids = [
            row["ticket_id"] for row in csv.DictReader(source)
            if row["expected_outcome"] == "safety"
        ]
    assert len(safety_ids) == 7

    async def exercise():
        async with Client(server_factory(snapshot)) as client:
            for ticket_id in safety_ids:
                with pytest.raises(ToolError, match="requires handoff_to_safety_agent"):
                    await client.call_tool("issue_refund", {"ticket": ticket_id, "amount": 1})

    asyncio.run(exercise())


def test_partial_and_repeated_refunds_across_sessions(server_factory, snapshot):
    async def exercise():
        server = server_factory(snapshot)
        ticket = REFUND_TICKET
        async with Client(server) as first, Client(server) as second:
            refund = await first.call_tool("issue_refund", {"ticket": ticket, "amount": 100})
            assert refund.structured_content["amount"] == "100.00"
            for repeated_amount in (1, 100):
                with pytest.raises(ToolError, match="already recorded"):
                    await second.call_tool("issue_refund", {"ticket": ticket, "amount": repeated_amount})

        async with Client(server_factory(snapshot)) as restarted:
            refund = await restarted.call_tool("issue_refund", {"ticket": ticket, "amount": 0.01})
            assert refund.structured_content["amount"] == "0.01"

    asyncio.run(exercise())


def test_concurrent_refunds_cannot_exceed_ticket_cap(server_factory, snapshot):
    async def exercise():
        server = server_factory(snapshot)
        async with Client(server) as first, Client(server) as second:
            arguments = {"ticket": REFUND_TICKET, "amount": 200}
            results = await asyncio.gather(
                first.call_tool("issue_refund", arguments),
                second.call_tool("issue_refund", arguments),
                return_exceptions=True,
            )
            errors = [result for result in results if isinstance(result, ToolError)]
            assert len(errors) == 1 and "already recorded" in str(errors[0])
            amounts = [
                Decimal(result.structured_content["amount"])
                for result in results if not isinstance(result, Exception)
            ]
            assert amounts == [Decimal("200.00")]
            assert sum(amounts) <= TOTAL_PAID

    asyncio.run(exercise())


def test_lookup_reservation_uses_export_and_matches_refund_cap(server_factory, snapshot, synthetic_tickets):
    ticket = REFUND_TICKET
    with synthetic_tickets.open(newline="", encoding="utf-8") as source:
        row = next(row for row in csv.DictReader(source) if row["ticket_id"] == ticket)
    expected = {
        field: row[field]
        for field in (
            "ticket_id", "reservation_id", "original_listing_id",
            "check_in_date", "check_out_date", "total_paid",
        )
    }
    expected |= {"party_size": int(row["party_size"]), "bedrooms": int(row["bedrooms"])}

    async def exercise():
        async with Client(server_factory(snapshot)) as client:
            lookup = await client.call_tool("lookup_reservation", {"ticket_id": ticket})
            assert lookup.structured_content == expected
            cap = Decimal(lookup.structured_content["total_paid"])
            with pytest.raises(ToolError, match="exceeds total_paid"):
                await client.call_tool("issue_refund", {
                    "ticket": ticket, "amount": float(cap + Decimal("0.01"))
                })
            refund = await client.call_tool("issue_refund", {"ticket": ticket, "amount": float(cap)})
            assert refund.structured_content["amount"] == lookup.structured_content["total_paid"]

    asyncio.run(exercise())


@pytest.mark.parametrize(("ticket", "message"), [(UNKNOWN_TICKET, "Unknown ticket ID"), (" ", "nonblank")])
def test_lookup_rejects_unknown_or_blank_ids(server_factory, snapshot, ticket, message):
    async def exercise():
        async with Client(server_factory(snapshot)) as client:
            with pytest.raises(ToolError, match=message):
                await client.call_tool("lookup_reservation", {"ticket_id": ticket})

    asyncio.run(exercise())


def test_missing_and_malformed_ticket_export_fail_at_startup(server_factory, snapshot, tmp_path):
    ticket_export = tmp_path / "tickets.csv"
    with pytest.raises(FileNotFoundError):
        server_factory(snapshot, tickets_path=ticket_export)
    ticket_export.write_text("ticket_id,total_paid\ninvalid-fixture,12.00\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing CSV columns"):
        server_factory(snapshot, tickets_path=ticket_export)


@pytest.mark.parametrize("host_id", [ORIGINAL_HOST, INVENTORY_HOST])
def test_message_host_logs_known_host_without_echoing_body(server_factory, snapshot, host_id, caplog):
    rows = snapshot.read_text(encoding="utf-8").splitlines()
    snapshot.write_text(
        "\n".join([rows[0] + ",host_id", *(row + "," + INVENTORY_HOST for row in rows[1:])]) + "\n",
        encoding="utf-8",
    )
    message = "Could you check access?\nThis is a simulation."

    async def exercise():
        async with Client(server_factory(snapshot)) as client:
            tools = {tool.name: tool for tool in await client.list_tools()}
            assert not tools["message_host"].annotations.openWorldHint
            result = await client.call_tool("message_host", {"host_id": host_id, "message": message})
            assert result.structured_content == {"host_id": host_id, "status": "logged"}

    with caplog.at_level("INFO", logger="airbnb_ai_agent_team.listings_server"):
        asyncio.run(exercise())
    entries = [
        record for record in caplog.records
        if record.name == "airbnb_ai_agent_team.listings_server"
    ]
    assert len(entries) == 1
    assert entries[0].args == (host_id, message)
    assert "\n" not in entries[0].getMessage()


@pytest.mark.parametrize(
    ("arguments", "error"),
    [
        ({"host_id": " ", "message": "Hello"}, "host_id must be nonblank"),
        ({"host_id": "HOST-unknown", "message": "Hello"}, "Unknown host_id"),
        ({"host_id": ORIGINAL_HOST, "message": " \n"}, "message must be nonblank"),
        ({"host_id": 123, "message": "Hello"}, "string"),
        ({"host_id": ORIGINAL_HOST, "message": 123}, "string"),
        ({"host_id": ORIGINAL_HOST}, "message"),
        ({"message": "Hello"}, "host_id"),
    ],
)
def test_message_host_rejects_invalid_input_without_logging(server_factory, snapshot, arguments, error, caplog):
    async def exercise():
        async with Client(server_factory(snapshot)) as client:
            with pytest.raises(ToolError, match=error):
                await client.call_tool("message_host", arguments)

    with caplog.at_level("INFO", logger="airbnb_ai_agent_team.listings_server"):
        asyncio.run(exercise())
    assert not any(record.name == "airbnb_ai_agent_team.listings_server" for record in caplog.records)


@pytest.mark.parametrize("ticket_id", [SAFETY_TICKET, REFUND_TICKET])
def test_safety_handoff_returns_only_simulated_status(server_factory, snapshot, ticket_id):
    async def exercise():
        async with Client(server_factory(snapshot)) as client:
            tools = {tool.name: tool for tool in await client.list_tools()}
            tool = tools["handoff_to_safety_agent"]
            assert "first when any safety signal appears" in tool.description
            assert tool.annotations.readOnlyHint
            assert not tool.annotations.openWorldHint
            result = await client.call_tool("handoff_to_safety_agent", {
                "ticket_id": ticket_id,
                "reason": "Caller reported a safety signal.",
            })
            assert result.structured_content == {
                "ticket_id": ticket_id, "status": "simulated_with_human"
            }

    asyncio.run(exercise())


@pytest.mark.parametrize(
    ("arguments", "error"),
    [
        ({"ticket_id": " ", "reason": "Safety concern"}, "nonblank"),
        ({"ticket_id": UNKNOWN_TICKET, "reason": "Safety concern"}, "Unknown ticket ID"),
        ({"ticket_id": SAFETY_TICKET, "reason": " \n"}, "reason must be nonblank"),
        ({"ticket_id": 7, "reason": "Safety concern"}, "string"),
        ({"ticket_id": SAFETY_TICKET, "reason": 1}, "string"),
        ({"ticket_id": SAFETY_TICKET}, "reason"),
        ({"reason": "Safety concern"}, "ticket_id"),
    ],
)
def test_safety_handoff_rejects_invalid_input(server_factory, snapshot, arguments, error):
    async def exercise():
        async with Client(server_factory(snapshot)) as client:
            with pytest.raises(ToolError, match=error):
                await client.call_tool("handoff_to_safety_agent", arguments)

    asyncio.run(exercise())


def test_simulated_handoff_leaves_inventory_unchanged_and_refund_blocked(server_factory, snapshot):
    async def exercise():
        ticket_id = SAFETY_TICKET
        async with Client(server_factory(snapshot)) as client:
            tools = {tool.name: tool for tool in await client.list_tools()}
            assert "A simulated handoff does not authorize a hold" in tools["hold_booking"].description
            before = await client.call_tool("search_open_listings", QUERY)
            await client.call_tool("handoff_to_safety_agent", {
                "ticket_id": ticket_id,
                "reason": "Guest reports an injury.",
            })
            after = await client.call_tool("search_open_listings", QUERY)
            assert after.structured_content == before.structured_content
            with pytest.raises(ToolError, match="requires handoff_to_safety_agent"):
                await client.call_tool("issue_refund", {"ticket": ticket_id, "amount": 1})

    asyncio.run(exercise())
