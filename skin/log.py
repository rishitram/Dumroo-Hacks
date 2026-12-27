"""Append-only activity log. Each entry carries the hash of the one before it."""
import hashlib
import json
import time


def _digest(entry):
    body = {k: v for k, v in entry.items() if k != "hash"}
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:16]


class ActivityLog:
    def __init__(self):
        self.entries = []

    def add(self, kind, text, why="", agent=None, **data):
        entry = {
            "n": len(self.entries) + 1,
            "at": round(time.time(), 2),
            "kind": kind,
            "agent": agent,
            "text": text,
            "why": why,
            "data": data,
            "prev": self.entries[-1]["hash"] if self.entries else "",
        }
        entry["hash"] = _digest(entry)
        self.entries.append(entry)
        return entry

    def intact(self):
        prev = ""
        for e in self.entries:
            if e["prev"] != prev or e["hash"] != _digest(e):
                return False
            prev = e["hash"]
        return True
