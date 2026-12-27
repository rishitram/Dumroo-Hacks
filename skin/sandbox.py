"""Runs submitted code in a separate process.

Good enough for a demo, not for hostile code from the internet: it has a time
limit, a memory limit and no environment, but it still shares the machine.
"""
import json
import resource
import subprocess
import sys
from pathlib import Path

SCHEMA = (Path(__file__).parent / "targets" / "schema.sql").read_text()

RUNNER = """
import json, sqlite3, sys
job = json.load(sys.stdin)
scope = {}
exec(compile(job["source"], "submitted.py", "exec"), scope)
out = []
for args in job["calls"]:
    db = sqlite3.connect(":memory:")
    db.executescript(job["schema"])
    try:
        out.append({"rows": [list(r) for r in scope[job["function"]](db, *args)]})
    except Exception as e:
        out.append({"error": f"{type(e).__name__}: {e}"})
print(json.dumps(out))
"""


def _limits():
    resource.setrlimit(resource.RLIMIT_CPU, (3, 3))
    resource.setrlimit(resource.RLIMIT_AS, (512 * 1024 * 1024,) * 2)


def call(source: str, function: str, calls: list) -> list:
    """Call `function` once per argument list, each time on a fresh database."""
    job = {"source": source, "function": function, "calls": calls, "schema": SCHEMA}
    try:
        done = subprocess.run(
            [sys.executable, "-I", "-c", RUNNER],
            input=json.dumps(job), capture_output=True, text=True,
            timeout=5, env={}, preexec_fn=_limits,
        )
        return json.loads(done.stdout)
    except (subprocess.TimeoutExpired, json.JSONDecodeError):
        return [{"error": "crashed or timed out"} for _ in calls]
