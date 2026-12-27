"""Dashboard backend. Runs one scenario at a time in the background so people
can watch it, stop a single agent, or stop everything."""
import os
import threading
import time
from functools import lru_cache
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles

from . import attacks
from .checks import problems
from .listen import listen, parse
from .network import Refused
from .world import NOTES, World

STEP = float(os.getenv("SKIN_STEP", "0.9"))  # seconds between steps, so it's watchable

app = FastAPI(title="Skin in the Game")


class Stage:
    def __init__(self):
        self.lock = threading.Lock()
        self.world = World()
        self.running = None
        self.report = None
        self.message = None

    def start(self, label, job):
        with self.lock:
            if self.running:
                raise HTTPException(409, "Something is already running")
            if self.world.network.halted:
                raise HTTPException(409, "The network is stopped. Restart it first")
            self.world = World(pause=lambda: time.sleep(STEP))
            self.running, self.report, self.message = label, None, None
        threading.Thread(target=self._run, args=(job,), daemon=True).start()

    def _run(self, job):
        try:
            job(self.world)
        except Refused as e:
            self.message = f"Run ended early: {e}"
        finally:
            self.running = None


stage = Stage()


@app.get("/api/state")
def state(since: int = 0):
    net = stage.world.network
    names = {a.id: a.name for a in list(net.agents.values())}
    entries = net.log.entries
    return {
        "world": id(net),
        "running": stage.running,
        "halted": net.halted,
        "message": stage.message,
        "report": stage.report.as_dict() if stage.report else None,
        "totals": {"points": net.points.total(), "created": net.points.minted,
                   "destroyed": net.points.burned, "log_intact": net.log.intact()},
        "agents": [describe(net, a, names) for a in list(net.agents.values())],
        "jobs": [{"id": j.id, "question": j.question, "value": j.value, "status": j.status,
                  "poster": j.poster, "worker": j.worker, "checker": j.checker}
                 for j in list(net.jobs.values())],
        "quiz": hear(stage.world.page),
        "log": entries[since:],
    }


@lru_cache(maxsize=8)
def hear(page):
    """The page as sighted students see it, and as a screen reader says it."""
    ids = [s["id"] for s in parse(page).find_all("section")]
    return {"page": page, "questions": [
        {"id": q, "lines": listen(page, q), "problems": problems(page, q, NOTES.get(q))} for q in ids]}


def describe(net, agent, names):
    account = net.points[agent.id]
    return {
        "id": agent.id, "name": agent.name, "owner": agent.owner,
        "skills": agent.skills, "allowed": agent.allowed, "max_job": agent.max_job,
        "vouched_by": agent.vouched_by, "vouched_by_name": names.get(agent.vouched_by),
        "founder": agent.founder, "stopped": agent.stopped,
        "passed": agent.passed, "failed": agent.failed, "rating": net.rating(agent.id),
        "own": account.own, "loans": dict(account.loans),
        "bonded": account.bonded, "standing": account.standing,
    }


@app.post("/api/run")
def run_task():
    stage.start("quiz", lambda world: world.fix_quiz())


@app.post("/api/attack/{name}")
def run_attack(
    name: str,
    accounts: int = Query(50, ge=1, le=50),
    honest_first: int = Query(0, ge=0, le=8),
    rounds: int = Query(6, ge=1, le=10),
):
    if name not in attacks.ATTACKS:
        raise HTTPException(404, "No such attack")
    options = {"fake-reviews": {"accounts": accounts}, "bad-work": {"honest_first": honest_first},
               "collusion": {"rounds": rounds}}.get(name, {})

    def job(world):
        stage.report = attacks.run(name, world, **options)

    stage.start(name, job)


@app.post("/api/agents/{agent_id}/{command}")
def control_agent(agent_id: str, command: str):
    if command not in ("stop", "restart"):
        raise HTTPException(404)
    try:
        stage.world.network.set_stopped(agent_id, command == "stop")
    except Refused as e:
        raise HTTPException(404, str(e)) from None


@app.post("/api/network/{command}")
def control_network(command: str):
    if command not in ("stop", "restart"):
        raise HTTPException(404)
    stage.world.network.set_halted(command == "stop")


app.mount("/", StaticFiles(directory=Path(__file__).parent / "web", html=True))
