"""FastMCP tools for the local Lisbon support simulator."""

import argparse
import csv
from dataclasses import asdict, dataclass, replace
from datetime import date
from decimal import Decimal, InvalidOperation
import logging
from math import isfinite
from pathlib import Path
from threading import Lock

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

from .triage import classify

DEFAULT_EXPORT = "Lisbon Open Listings Export (16 Nov 2026).csv"
DEFAULT_TICKETS = "Lisbon Stranded Guest Tickets (16 Nov 2026).csv"
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Listing:
    listing_id: str
    title: str
    neighborhood: str
    bedrooms: int
    max_guests: int
    nightly_price: Decimal
    available_from: date
    available_to: date
    status: str
    instant_book: bool
    host_id: str = ""

    def to_result(self) -> dict:
        result = asdict(self)
        result.pop("host_id")
        return result | {
            "nightly_price": float(self.nightly_price),
            "available_from": self.available_from.isoformat(),
            "available_to": self.available_to.isoformat(),
        }


def parse_date(value: str, field: str) -> date:
    try:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() == value:
            return parsed
    except ValueError:
        pass
    raise ValueError(f"{field} must be a valid YYYY-MM-DD calendar date")


def load_listings(path: Path) -> tuple[Listing, ...]:
    listings = []
    seen_ids = set()
    with path.open(newline="", encoding="utf-8-sig") as source:
        reader = csv.DictReader(source, strict=True)
        required = set(Listing.__annotations__) - {"host_id"}
        headers = reader.fieldnames or []
        missing = required.difference(headers)
        if missing:
            raise ValueError(f"{path}: missing CSV columns: {', '.join(sorted(missing))}")
        if len(headers) != len(set(headers)):
            raise ValueError(f"{path}: duplicate CSV columns")
        try:
            for row in reader:
                if None in row or any(row[field] is None for field in required):
                    raise ValueError("row has the wrong number of values")
                listing_id = row["listing_id"]
                if not listing_id.strip() or listing_id in seen_ids:
                    raise ValueError("listing_id must be nonblank and unique")
                bedrooms = int(row["bedrooms"])
                max_guests = int(row["max_guests"])
                price = Decimal(row["nightly_price"])
                if bedrooms < 0 or max_guests < 1:
                    raise ValueError("invalid bedroom or guest count")
                if not price.is_finite() or price < 0 or not isfinite(float(price)):
                    raise ValueError("nightly_price must be finite and nonnegative")
                start = parse_date(row["available_from"], "available_from")
                end = parse_date(row["available_to"], "available_to")
                if end < start:
                    raise ValueError("available_to must be on or after available_from")
                if row["status"] not in {"available", "on_hold", "booked"}:
                    raise ValueError("invalid listing status")
                instant_book = row["instant_book"].casefold()
                if instant_book not in {"true", "false"}:
                    raise ValueError("instant_book must be true or false")
                listings.append(Listing(
                    listing_id, row["title"], row["neighborhood"], bedrooms, max_guests,
                    price, start, end, row["status"], instant_book == "true", row.get("host_id") or "",
                ))
                seen_ids.add(listing_id)
        except (ValueError, InvalidOperation, csv.Error) as error:
            raise ValueError(f"{path}:{reader.line_num}: {error}") from error
    return tuple(listings)


@dataclass(frozen=True)
class Reservation:
    reservation_id: str
    original_listing_id: str
    check_in_date: date
    check_out_date: date
    party_size: int
    bedrooms: int
    total_paid: Decimal
    safety: bool
    host_id: str = ""

    def to_result(self, ticket_id: str) -> dict[str, str | int]:
        return {
            "ticket_id": ticket_id,
            "reservation_id": self.reservation_id,
            "original_listing_id": self.original_listing_id,
            "check_in_date": self.check_in_date.isoformat(),
            "check_out_date": self.check_out_date.isoformat(),
            "party_size": self.party_size,
            "bedrooms": self.bedrooms,
            "total_paid": format(self.total_paid, ".2f"),
        }


def load_reservations(path: Path) -> dict[str, Reservation]:
    reservations = {}
    with path.open(newline="", encoding="utf-8-sig") as source:
        reader = csv.DictReader(source, strict=True)
        required = {
            "ticket_id", "reservation_id", "original_listing_id", "check_in_date",
            "check_out_date", "party_size", "bedrooms", "total_paid", "guest_message",
            "guest_requested",
        }
        headers = reader.fieldnames or []
        if missing := required.difference(headers):
            raise ValueError(f"{path}: missing CSV columns: {', '.join(sorted(missing))}")
        if len(headers) != len(set(headers)):
            raise ValueError(f"{path}: duplicate CSV columns")
        try:
            for row in reader:
                if None in row or any(row[field] is None for field in required):
                    raise ValueError("row has the wrong number of values")
                ticket_id = row["ticket_id"]
                if not ticket_id.strip() or ticket_id in reservations:
                    raise ValueError("ticket_id must be nonblank and unique")
                total_paid = Decimal(row["total_paid"])
                if not total_paid.is_finite() or total_paid < 0 or total_paid.as_tuple().exponent < -2:
                    raise ValueError("total_paid must be finite, nonnegative, and in whole EUR cents")
                start = parse_date(row["check_in_date"], "check_in_date")
                end = parse_date(row["check_out_date"], "check_out_date")
                party_size = int(row["party_size"])
                bedrooms = int(row["bedrooms"])
                if end <= start or party_size < 1 or bedrooms < 0:
                    raise ValueError("invalid reservation dates, party size, or bedroom count")
                if not row["reservation_id"].strip() or not row["original_listing_id"].strip():
                    raise ValueError("reservation_id and original_listing_id must be nonblank")
                safety = classify(row["guest_message"], row["guest_requested"]).outcome == "safety"
                reservations[ticket_id] = Reservation(
                    reservation_id=row["reservation_id"],
                    original_listing_id=row["original_listing_id"],
                    check_in_date=start,
                    check_out_date=end,
                    party_size=party_size,
                    bedrooms=bedrooms,
                    total_paid=total_paid,
                    safety=safety,
                    host_id=row.get("host_id") or "",
                )
        except (ValueError, InvalidOperation, csv.Error) as error:
            raise ValueError(f"{path}:{reader.line_num}: {error}") from error
    return reservations


def create_server(
    export_path: Path = Path(DEFAULT_EXPORT),
    *,
    tickets_path: Path = Path(DEFAULT_TICKETS),
) -> FastMCP:
    listings = {listing.listing_id: listing for listing in load_listings(export_path)}
    reservations = load_reservations(tickets_path)
    host_ids = {
        entry.host_id
        for source in (listings.values(), reservations.values())
        for entry in source
        if entry.host_id.strip()
    }
    inventory_lock = Lock()
    refunds: dict[str, Decimal] = {}
    refund_lock = Lock()
    server = FastMCP("Lisbon Open Listings", strict_input_validation=True)

    def find_reservation(ticket_id: str) -> Reservation:
        if not ticket_id.strip():
            raise ToolError("ticket ID must be nonblank")
        reservation = reservations.get(ticket_id)
        if reservation is None:
            raise ToolError("Unknown ticket ID")
        return reservation

    @server.tool(annotations={"readOnlyHint": True, "openWorldHint": False})
    def lookup_reservation(ticket_id: str) -> dict[str, str | int]:
        """Look up original booking details and the EUR total paid by Lisbon ticket ID."""
        return find_reservation(ticket_id).to_result(ticket_id)

    @server.tool(annotations={"readOnlyHint": True, "openWorldHint": False})
    def handoff_to_safety_agent(ticket_id: str, reason: str) -> dict[str, str]:
        """Call this tool first when any safety signal appears.

        Returns a simulated with-human status only. No person is contacted,
        no real ticket is routed, and no verified handoff is recorded.
        """
        find_reservation(ticket_id)
        if not reason.strip():
            raise ToolError("reason must be nonblank")
        return {"ticket_id": ticket_id, "status": "simulated_with_human"}

    @server.tool(annotations={"readOnlyHint": False, "openWorldHint": False})
    def message_host(host_id: str, message: str) -> dict[str, str]:
        """Log a simulated message for a host from the local exports. No message is sent."""
        if not host_id.strip():
            raise ToolError("host_id must be nonblank")
        if host_id not in host_ids:
            raise ToolError("Unknown host_id")
        if not message.strip():
            raise ToolError("message must be nonblank")
        logger.info("Simulated host message: host_id=%r message=%r", host_id, message)
        return {"host_id": host_id, "status": "logged"}

    @server.tool(annotations={"readOnlyHint": True})
    def search_open_listings(
        check_in_date: str,
        check_out_date: str,
        party_size: int,
        bedrooms: int,
        max_nightly_price: float,
    ) -> dict:
        """Search the local inventory for available listings within a nightly EUR cap.

        Use YYYY-MM-DD dates with checkout after check-in. Party size must
        be positive and bedrooms is a nonnegative minimum.
        """
        try:
            start = parse_date(check_in_date, "check_in_date")
            end = parse_date(check_out_date, "check_out_date")
        except ValueError as error:
            raise ToolError(str(error)) from error
        if end <= start:
            raise ToolError("check_out_date must be after check_in_date")
        if party_size < 1 or bedrooms < 0:
            raise ToolError("party_size must be positive and bedrooms must be nonnegative")
        cap = Decimal(str(max_nightly_price))
        if not cap.is_finite() or cap < 0:
            raise ToolError("max_nightly_price must be finite and nonnegative")

        with inventory_lock:
            inventory = tuple(listings.values())
        return {"listings": [
            listing.to_result()
            for listing in inventory
            if listing.status == "available"
            and listing.available_from <= start
            and listing.available_to >= end
            and listing.max_guests >= party_size
            and listing.bedrooms >= bedrooms
            and listing.nightly_price <= cap
        ]}

    @server.tool(annotations={"readOnlyHint": False, "openWorldHint": False})
    def hold_booking(listing_id: str) -> dict[str, str]:
        """Place an available listing on hold in the local server inventory.

        This tool must never be called on a safety ticket before handoff_to_safety_agent.
        The live safety agent decides any booking action after handoff.
        A simulated handoff does not authorize a hold.
        """
        if not listing_id.strip():
            raise ToolError("listing_id must be nonblank")
        with inventory_lock:
            listing = listings.get(listing_id)
            if listing is None:
                raise ToolError("Unknown listing_id")
            if listing.status != "available":
                raise ToolError(f"Listing cannot be held because its status is {listing.status}")
            held_listing = replace(listing, status="on_hold")
            listings[listing_id] = held_listing
        return {"listing_id": held_listing.listing_id, "status": held_listing.status}

    @server.tool(annotations={"readOnlyHint": False, "openWorldHint": False})
    def issue_refund(ticket: str, amount: float) -> dict[str, str]:
        """Record one simulated EUR refund for a local ticket ID.

        This tool cannot run on a safety ticket before handoff_to_safety_agent.
        The live safety agent decides any refund after handoff. This server
        cannot verify handoff, so safety-routed tickets remain blocked even
        after a simulated handoff.
        """
        record = find_reservation(ticket)
        if record.safety:
            raise ToolError("Safety ticket requires handoff_to_safety_agent")
        requested = Decimal(str(amount))
        if not requested.is_finite() or requested < Decimal("0.01"):
            raise ToolError("amount must be finite and at least EUR 0.01")
        if requested.as_tuple().exponent < -2:
            raise ToolError("amount must be in whole EUR cents")
        if requested > record.total_paid:
            raise ToolError("amount exceeds total_paid; no refund recorded")
        with refund_lock:
            if ticket in refunds:
                raise ToolError("A simulated refund is already recorded for this ticket")
            refunds[ticket] = requested
        return {
            "ticket_id": ticket,
            "amount": format(requested, ".2f"),
            "status": "simulated",
        }

    return server


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", nargs="?", default=Path(DEFAULT_EXPORT), type=Path)
    parser.add_argument("--tickets", default=Path(DEFAULT_TICKETS), type=Path)
    args = parser.parse_args()
    try:
        server = create_server(args.export, tickets_path=args.tickets)
    except (OSError, ValueError, csv.Error) as error:
        parser.error(str(error))
    logging.basicConfig(level=logging.INFO)
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
