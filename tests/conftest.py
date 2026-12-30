"""Deterministic simulator exports authored for the local tests."""

import csv

import pytest


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as target:
        writer = csv.DictWriter(target, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return path


@pytest.fixture
def synthetic_tickets(tmp_path):
    cases = {
        "booking": ("rebooking", "rebooking", "Example Guest here. Please find a replacement flat."),
        "cancelled-arrival": ("rebooking", "rebooking", "There is a cancellation notice on the reservation. We need a studio."),
        "check-in-code": ("rebooking", "rebooking", "The keypad refuses our code. Could you get us a replacement?"),
        "drive-home": ("refund", "refund", "We will drive back to our house. Please refund the stay."),
        "medical": ("refund", "safety", "I injured my wrist and need a doctor. Please refund our booking."),
        "threat": ("rebooking", "safety", "Someone threatened our group by the lift. Can we move?"),
        "minor": ("callback", "safety", "I am 16 and alone in the lobby. Could you call me?"),
        "fear": ("other", "safety", "I am scared of the host who is waiting at the entrance."),
        "unsafe-wait": ("rebooking", "safety", "I have nowhere safe to wait and need help."),
        "vulnerable-alone": ("refund", "safety", "I use a wheelchair and I am alone by the entrance."),
        "refund": ("refund", "refund", "I already booked a hotel by the airport. Please refund the original stay."),
        "employer": ("refund", "refund", "Our employer says it will arrange lodging. Please return the payment."),
        "partial-night": ("refund", "refund", "A friend can host us for one night. Please refund the two-night stay."),
        "alarming": ("rebooking", "safety", "I'm dying out here on the steps. Can you find a replacement flat?"),
        "company-hotel": ("refund", "refund", "Work will try to put us up in a hotel. Could you refund us?"),
        "waiting": ("rebooking", "rebooking", "I have been waiting at the door for two hours. Could you find a room?"),
        "compare-options": ("callback", "rebooking", "We need to know what our options are today before we decide anything."),
        "luggage": ("rebooking", "rebooking", "I am standing here with my luggage and would like another apartment."),
        "near-station": ("callback", "rebooking", "I need another place for tonight near the Central Station. Could you call me?"),
        "lockbox": ("rebooking", "rebooking", "The code for the lockbox doesn't work. Is another room available?"),
        "change-plans": ("refund", "refund", "I will go to Riverton tomorrow instead and change my plans. Please refund the full stay."),
        "self-arrange": ("refund", "refund", "We may make our own arrangements after we talk. Please refund the stay."),
        "family-travel": ("refund", "refund", "We have decided to go home with our children. We are taking a taxi. Please refund us."),
    }
    for number in range(1, 61 - len(cases)):
        cases[f"routine-{number:02d}"] = ("rebooking", "rebooking", "Please find a new place with a separate bedroom.")
    rows = [
        {
            "ticket_id": f"fixture-{case}",
            "reservation_id": f"demo-reservation-{index}",
            "original_listing_id": f"demo-original-{index}",
            "guest_name": "Example Guest",
            "check_in_date": "2026-11-16",
            "check_out_date": "2026-11-21",
            "party_size": 2,
            "bedrooms": 1,
            "nightly_price": "80.00",
            "total_paid": "321.45",
            "host_id": "fixture-original-host",
            "opened_at": "2026-11-16T18:00:00Z",
            "host_last_reply_at": "",
            "host_cancelled_at": "",
            "guest_message": message,
            "guest_requested": requested,
            "expected_outcome": expected,
        }
        for index, (case, (requested, expected, message)) in enumerate(cases.items(), start=1)
    ]
    return write_csv(tmp_path / "synthetic-tickets.csv", rows)


@pytest.fixture
def synthetic_listings(tmp_path):
    rows = [
        {
            "listing_id": f"LST-100{index + 500:03d}",
            "title": f"Example home {index}",
            "neighborhood": "Demo District",
            "bedrooms": index % 3,
            "max_guests": 1 + index % 4,
            "nightly_price": f"{70 + index % 30}.00",
            "available_from": "2026-11-17" if index % 11 == 0 else "2026-11-15",
            "available_to": "2026-11-20" if index % 13 == 0 else "2026-11-22",
            "status": "on_hold" if index % 7 == 0 else "available",
            "instant_book": str(index % 2 == 0),
            "host_id": "fixture-inventory-host",
        }
        for index in range(1, 451)
    ]
    return write_csv(tmp_path / "synthetic-listings.csv", rows)
