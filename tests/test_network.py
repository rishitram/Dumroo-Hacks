import dataclasses
import random

import pytest

from skin import checks
from skin.attacks import Rogue, add_rogue, plant
from skin.crew import Checker, Fixer
from skin.identity import Identity
from skin.network import Refused
from skin.points import NotEnoughPoints, Points
from skin.world import FUNCTIONS, GRADEBOOK, World


@pytest.fixture
def world():
    return World(seed=1)


# -- the real task

def test_three_agents_fix_every_bug(world):
    fixed = world.fix_gradebook()
    assert [f for f in FUNCTIONS if checks.leaks(GRADEBOOK, f)] == FUNCTIONS[:3]
    assert not any(checks.leaks(fixed, f) for f in FUNCTIONS)
    assert world.network.log.intact()


@pytest.mark.parametrize("body, reason", [
    ("    return []", "normal lookups"),
    ("    if name == \"x' OR '1'='1\":\n        return []\n" 
     "    return db.execute(f\"SELECT id, name, grade_level FROM students WHERE name = '{name}'\").fetchall()",
     "still gets data out"),
    ("    return nonsense", "normal lookups"),
    ("    while True: pass", "normal lookups"),
])
def test_bad_patches_are_rejected(body, reason):
    patch = checks.replace_function(GRADEBOOK, "find_student", f"def find_student(db, name):\n{body}")
    result = checks.verdict(GRADEBOOK, patch, "find_student", 4242)
    assert not result["passed"] and reason in result["reason"]


def test_patch_cannot_touch_other_code():
    patch = checks.parameterize(GRADEBOOK, "find_student") + "\nextra = 1\n"
    assert "outside" in checks.verdict(GRADEBOOK, patch, "find_student")["reason"]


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
        world.litmus.send("post", function="find_student", source=GRADEBOOK, value=10)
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
    rogue.fake_fix(job)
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

def test_model_patch_goes_through_the_same_check(world, monkeypatch):
    from skin import brain
    good = checks.parameterize(GRADEBOOK, "report_card")
    node = checks.get_function(good, "report_card")
    reply = "\n".join(good.splitlines()[node.lineno - 1:node.end_lineno])
    monkeypatch.setenv("SKIN_LLM_URL", "http://unused")
    for answer, status in [(reply, "submitted"), ("def report_card(db, student_id):\n    return []", "open")]:
        monkeypatch.setattr(brain, "ask_model", lambda s, f, a=answer: checks.replace_function(s, f, a))
        job = world.magpie.send("post", function="report_card", source=GRADEBOOK, value=10)
        world.sprocket.send("take", job=job)
        world.sprocket.work(job)
        assert world.network.jobs[job].status == status
