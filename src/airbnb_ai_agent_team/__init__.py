import argparse
import csv
from dataclasses import asdict
import json
from pathlib import Path
import sys

from .triage import classify


def main(argv: list[str] | None = None) -> None:
    # Preserve the no-argument Python entry point used by the starter.
    if not argv:
        print("Hello from airbnb-ai-agent-team!")
        return

    parser = argparse.ArgumentParser(description="Classify Lisbon incident tickets locally.")
    parser.add_argument("csv_path", type=Path)
    args = parser.parse_args(argv)
    try:
        with args.csv_path.open(newline="", encoding="utf-8-sig") as source:
            reader = csv.DictReader(source, strict=True)
            required = {"ticket_id", "guest_message", "guest_requested"}
            missing = required.difference(reader.fieldnames or [])
            if missing:
                raise ValueError(f"missing CSV columns: {', '.join(sorted(missing))}")
            results = []
            for row in reader:
                ticket_id = (row["ticket_id"] or "").strip()
                if not ticket_id:
                    raise ValueError(f"line {reader.line_num}: ticket_id is required")
                uncertainty = (row.get("safety_uncertain") or "").strip().casefold()
                if uncertainty not in ("", "true", "false"):
                    raise ValueError(f"line {reader.line_num}: safety_uncertain must be true or false")
                decision = classify(
                    row["guest_message"] or "",
                    row["guest_requested"] or "",
                    safety_uncertain=uncertainty == "true",
                )
                results.append({"ticket_id": ticket_id, **asdict(decision)})
    except (OSError, ValueError, csv.Error) as error:
        parser.error(str(error))

    for result in results:
        print(json.dumps(result))


def cli() -> None:
    main(sys.argv[1:])
