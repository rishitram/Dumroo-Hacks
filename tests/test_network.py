import dataclasses
import json
import random
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from soundcheck import brain, checks
from soundcheck.attacks import Rogue, add_rogue, plant
from soundcheck.crew import Checker, Fixer
from soundcheck.identity import Identity
from soundcheck.listen import parse
from soundcheck.network import Refused
from soundcheck.points import NotEnoughPoints, Points
from soundcheck.world import NOTES, QUIZ, World


@pytest.fixture
def world():
    return World(seed=1)


# -- the real task

def test_quiz_works_with_a_screen_reader_after(world):
    questions = ["q1", "q2", "q3", "q4", "q5"]
    broken = [q for q in questions if checks.problems(QUIZ, q, NOTES.get(q))]
    assert broken == ["q1", "q2", "q3", "q4"]
    fixed = world.fix_quiz()
    assert not any(checks.problems(fixed, q, NOTES.get(q)) for q in questions)
    assert world.network.log.intact()


def test_three_different_agents_work_on_a_job(world):
    world.fix_quiz()
    job = world.network.jobs[1]
    assert len({job.poster, job.worker, job.checker}) == 3


# -- identity

def test_changed_message_is_rejected(world):
    msg = world.cobbler.identity.sign("vouch", {"newcomer": world.wren.id, "amount": 5})
    with pytest.raises(Refused, match="signature"):
        world.network.deliver(dataclasses.replace(msg, body={**msg.body, "amount": 50}))


def test_id_must_match_key(world):
    a, b = Identity(), Identity()
    body = dict(name="Twin", owner="x", public_key=b.public_key, skills=[], allowed=[])
    with pytest.raises(Refused, match="belong"):
        world.network.deliver(a.sign("join", body))


@pytest.mark.parametrize("extra", [{"founder": True}, {"passed": 99}, {"vouched_by": "ag_1"}])
def test_agent_cannot_write_its_own_record(world, extra):
    a = Identity()
    body = dict(name="Boss", owner="x", public_key=a.public_key, skills=[], allowed=[], **extra)
    with pytest.raises(Refused, match="can't include"):
        world.network.deliver(a.sign("join", body))


def test_owner_limits_are_enforced(world):
    with pytest.raises(Refused, match="doesn't allow"):
        world.litmus.send("post", question="q1", page=QUIZ, value=10)
    job = plant(world, world.magpie, 20)
    with pytest.raises(Refused, match="caps"):
        world.wren.send("take", job=job)


# -- points

def test_vouching_never_creates_points(world):
    total = world.network.points.total()
    rogue = add_rogue(world)
    assert world.network.points.total() == total
    with pytest.raises(Refused):  # borrowed points can't be lent on
        rogue.send("vouch", newcomer=world.add(Rogue(world.network, "x", "x")).id, amount=5)


@pytest.mark.parametrize("amount", [float("nan"), 7.5, -5, "10", True, None])
def test_only_whole_points_can_be_lent(world, amount):
    rogue = world.add(Rogue(world.network, "Mimic", "x"))
    total = world.network.points.total()
    with pytest.raises(Refused):
        world.sprocket.send("vouch", newcomer=rogue.id, amount=amount)
    assert world.network.points.total() == total


@pytest.mark.parametrize("action, body", [
    ("take", {}), ("take", {"job": []}), ("vouch", {"newcomer": {}, "amount": 5}),
    ("review", {"about": None, "job": 1, "stars": 5}), ("dance", {}),
])
def test_malformed_messages_are_refused(world, action, body):
    with pytest.raises(Refused):
        world.sprocket.send(action, **body)


def test_points_always_add_up():
    rng = random.Random(7)
    points, names = Points(), list("abcdef")
    for n in names[:3]:
        points.mint(n, 50)
    for _ in range(3000):
        a, b = rng.sample(names, 2)
        amount = rng.randint(1, 30)
        try:
            rng.choice([
                lambda: points.lend(a, b, amount),
                lambda: points.transfer(a, b, amount),
                lambda: points.burn(a, amount),
                lambda: points.mint(a, amount),
                lambda: points.repay(a),
            ])()
        except NotEnoughPoints:
            pass
        assert points.total() == points.minted - points.burned
        assert all(x.own >= 0 and min(x.loans.values(), default=0) >= 0
                   for x in points.accounts.values())


def test_connected_agents_cannot_create_points(world):
    rogue = add_rogue(world)
    alt = world.add(Rogue(world.network, "Alt", "Mimic's owner"))
    world.plumb.send("vouch", newcomer=alt.id, amount=10)
    alt.honest_job(world, world.magpie)
    family = rogue.standing + alt.standing
    rogue.honest_job(world, alt)
    assert rogue.standing + alt.standing == family


def test_newcomer_pays_back_loan_and_can_keep_working(world):
    account = world.network.points[world.wren.id]

    def small_job():
        job = plant(world, world.magpie, 10)
        world.wren.send("take", job=job)
        world.wren.work(job)
        world.check(job)

    small_job()
    assert account.loans  # one job isn't enough
    world.network.points.mint(world.wren.id, 10)
    small_job()
    assert not account.loans
    assert account.free >= 10


# -- checking

def test_checker_is_never_connected(world):
    job = plant(world, world.magpie, 10)
    world.wren.send("take", job=job)
    world.wren.work(job)
    friend = world.add(Checker(world.network, "Pal", "Ines (solo)"))
    world.sprocket.send("vouch", newcomer=friend.id, amount=30)
    assert friend.id not in {world.network.assign_checker(job) for _ in range(30)}


def test_lying_checker_is_caught(world):
    rogue = add_rogue(world)
    job = plant(world, world.magpie, 10)
    rogue.send("take", job=job)
    rogue.fake_fix(world, job)
    liar = world.members[world.network.assign_checker(job)]
    before = liar.standing
    with pytest.raises(Refused, match="rerun"):
        liar.send("check", job=job, verdict={"passed": True})
    assert liar.standing == before - 10
    assert world.check(job) is False


# -- people in charge

def test_stopped_agent_is_replaced_mid_job(world):
    job = plant(world, world.magpie, 30)
    worker = world.assign(job)
    world.network.set_stopped(worker.id, True)
    with pytest.raises(Refused, match="stopped"):
        worker.send("take", job=job)
    assert world.finish(job)
    assert world.network.jobs[job].worker != worker.id
    assert world.network.points[worker.id].bonded == 0


def test_halt_blocks_everything(world):
    world.network.set_halted(True)
    with pytest.raises(Refused, match="stopped the network"):
        plant(world, world.magpie)
    world.network.set_halted(False)
    plant(world, world.magpie)


def test_edited_log_is_noticed(world):
    world.network.log.entries[3]["text"] = "nothing to see here"
    assert not world.network.log.intact()


# -- using a real model

def test_model_answers_get_the_same_check(world, monkeypatch):
    """Runs against a stand-in server that speaks the OpenAI format."""
    good = str(parse(brain.apply_rules(QUIZ, "q1", {})[0]).find(id="q1"))
    lazy = str(parse(QUIZ).find(id="q1")).replace("<input", '<input aria-label="Answer"')
    replies = [f"Sure!\n```html\n{good}\n```", lazy, "I can't do that"]

    class FakeModel(BaseHTTPRequestHandler):
        def do_POST(self):
            assert self.path == "/v1/chat/completions"
            self.rfile.read(int(self.headers["Content-Length"]))
            body = json.dumps({"choices": [{"message": {"content": replies.pop(0)}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), FakeModel)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("SOUNDCHECK_LLM_URL", f"http://127.0.0.1:{server.server_port}/v1")

    # good answer is used, lazy one is handed back, nonsense falls back to the rules
    for status in ["submitted", "open", "submitted"]:
        job = world.magpie.send("post", question="q1", page=QUIZ, value=10)
        world.sprocket.send("take", job=job)
        world.sprocket.work(job)
        assert world.network.jobs[job].status == status
    server.shutdown()
