"""Durable results and action receipts for one local simulated batch."""

import json
from pathlib import Path
import sqlite3


class Journal:
    def __init__(self, path, signature, *, read_only=False):
        target = Path(path).resolve().as_uri() + "?mode=ro" if read_only else path
        self.db = sqlite3.connect(target, uri=read_only)
        try:
            has_signature = self.db.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'batch'"
            ).fetchone()
            if has_signature or read_only:
                row = self.db.execute("SELECT signature FROM batch").fetchone() if has_signature else None
                if row is None or row[0] != signature:
                    raise ValueError("Batch inputs, mode, or workflow changed; use a different output directory")
            if read_only:
                return
            self.db.executescript("""
                CREATE TABLE IF NOT EXISTS batch (signature TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS run_model (id TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS results (
                    ticket TEXT PRIMARY KEY, result TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS actions (
                    id INTEGER PRIMARY KEY, ticket TEXT NOT NULL, tool TEXT NOT NULL,
                    args TEXT NOT NULL, response TEXT, uplift TEXT NOT NULL
                );
            """)
            with self.db:
                self.db.execute("BEGIN IMMEDIATE")
                row = self.db.execute("SELECT signature FROM batch").fetchone()
                if row is None:
                    self.db.execute("INSERT INTO batch VALUES (?)", (signature,))
                elif row[0] != signature:
                    raise ValueError("Batch inputs, mode, or workflow changed; use a different output directory")
        except BaseException:
            self.db.close()
            raise

    def model(self):
        row = self.db.execute("SELECT id FROM run_model").fetchone()
        return None if row is None else row[0]

    def bind_model(self, model_id):
        with self.db:
            current = self.model()
            if current is None:
                self.db.execute("INSERT INTO run_model VALUES (?)", (model_id,))
            elif current != model_id:
                raise ValueError("Model changed; start a separate pilot and batch")

    def close(self):
        self.db.close()

    def start_action(self, ticket, tool, args, uplift):
        with self.db:
            cursor = self.db.execute(
                "INSERT INTO actions(ticket, tool, args, uplift) VALUES (?, ?, ?, ?)",
                (ticket, tool, json.dumps(args), str(uplift)),
            )
        return cursor.lastrowid

    def confirm_action(self, action_id, response):
        with self.db:
            self.db.execute("UPDATE actions SET response = ? WHERE id = ?", (json.dumps(response), action_id))

    def actions(self):
        rows = self.db.execute("SELECT ticket, tool, args, response, uplift FROM actions ORDER BY id")
        return [
            (ticket, tool, json.loads(args), json.loads(response) if response is not None else None, uplift)
            for ticket, tool, args, response, uplift in rows
        ]

    def save(self, ticket, result):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO results VALUES (?, ?)", (ticket, json.dumps(result)))

    def results(self):
        return {
            ticket: json.loads(result)
            for ticket, result in self.db.execute("SELECT ticket, result FROM results")
        }
