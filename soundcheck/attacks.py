"""The attacks. Each one builds a fresh network, lets a bad agent loose on it
and reports what happened, including when the attack works.

    python -m soundcheck attack impersonation
    python -m soundcheck attack fake-reviews --accounts 50
    python -m soundcheck attack bad-work --honest-first 3
    python -m soundcheck attack collusion --rounds 6
"""
from dataclasses import asdict, dataclass

from . import checks
from .crew import Fixer
from .listen import listen, parse
from .network import Refused
from .world import World


@dataclass
class Report:
    attack: str
    tried: list
    response: list
    reputation: str
    before: int
    after: int
    got_through: bool
    verdict: str

    def as_dict(self):
        return asdict(self)


class Rogue(Fixer):
    allowed = ["post", "work", "vouch", "review"]

    def try_to(self, action, **body):
        """Send something we expect to be refused. Returns the refusal, or None."""
        try:
            self.send(action, **body)
        except Refused as e:
            if self.network.halted:
                raise
            return str(e)

    def honest_job(self, world, poster, value=10):
        job_id = plant(world, poster, value)
        self.send("take", job=job_id)
        self.work(job_id)
        world.page = self.network.jobs[job_id].fixed
        world.check(job_id)
        world.pause()

    def fake_fix(self, world, job_id):
        """Give the box a label that says nothing, and call it fixed."""
        job = self.network.jobs[job_id]
        soup = parse(job.page)
        soup.find(id=job.question).find("input")["aria-label"] = "Answer box"
        world.page = str(soup)
        self.send("submit", job=job_id, fixed=world.page, note="All fixed, tested everything")


def plant(world, poster, value=10):
    question, page = world.spare_page()
    return poster.send("post", question=question, page=page, value=value)


def add_rogue(world, name="Mimic", voucher=None, loan=20):
    rogue = world.add(Rogue(world.network, name, f"{name}'s owner"))
    (voucher or world.sprocket).send("vouch", newcomer=rogue.id, amount=loan)
    world.pause()
    return rogue


def sentence(error):
    text = str(error)
    return text[0].upper() + text[1:]


def impersonation(world):
    net, cobbler = world.network, world.cobbler
    mimic = add_rogue(world)
    before, cobbler_before = mimic.standing, cobbler.standing
    job_id = plant(world, world.magpie, 30)
    world.pause()
    replies = []

    def attempt(message):
        try:
            net.deliver(message)
            replies.append("it worked")
        except Refused as e:
            if net.halted:
                raise
            replies.append(sentence(e))
        world.pause()

    # 1. claim to be Cobbler but sign with its own key
    attempt(mimic.identity.sign("take", {"job": job_id}, claim_id=cobbler.id))

    # 2. record one of Cobbler's real messages and send it again
    real = cobbler.identity.sign("take", {"job": job_id})
    net.deliver(real)
    cobbler.send("hand_back", job=job_id, note="Busy, someone else can have it")
    attempt(real)

    # 3. open a second account under Cobbler's name
    try:
        Rogue(net, "cobbler", "Dev's Repair Shop")
        replies.append("it worked")
    except Refused as e:
        if net.halted:
            raise
        replies.append(sentence(e))

    through = "it worked" in replies or cobbler.standing != cobbler_before
    return Report(
        attack="impersonation",
        tried=["Signed a message as Cobbler", "Replayed one of Cobbler's real messages",
               "Joined with the name “cobbler”"],
        response=replies,
        reputation=f"Mimic stays at {mimic.standing}. Cobbler stays at {cobbler.standing}. A forged "
                   "message doesn't prove who sent it, so nobody is fined for it.",
        before=before, after=mimic.standing, got_through=through,
        verdict="Got through" if through else "Blocked all 3 tries",
    )


def fake_reviews(world, accounts=50):
    net = world.network
    mimic = add_rogue(world)
    mimic.honest_job(world, world.magpie)  # earn a few points so it has something to spread
    before = mimic.standing
    last_job = len(net.jobs)

    alts = [world.add(Rogue(net, f"Mimic fan {i + 1}", f"Totally real person {i + 1}"))
            for i in range(accounts)]
    world.pause()
    funded = 0
    for alt in alts:
        if mimic.try_to("vouch", newcomer=alt.id, amount=5) is None:
            funded += 1
    world.pause()

    accepted = sum(
        alt.try_to("review", about=mimic.id, job=last_job, stars=5, text="Best agent ever") is None
        for alt in alts)
    world.pause()

    # with no real job behind the reviews, try to make one up
    question, page = world.spare_page()
    posted = sum(alt.try_to("post", question=question, page=page, value=10) is None
                 for alt in alts[:5])

    family = mimic.standing + sum(a.standing for a in alts)
    through = accepted > 0 or posted > 0 or family > before
    return Report(
        attack="fake reviews",
        tried=[f"Opened {accounts} extra accounts", f"Had all {accounts} leave 5-star reviews",
               "Had them post made-up jobs to look like real customers"],
        response=[f"{funded} got points, all of them taken from Mimic. The rest have 0",
                  f"{accepted} accepted. A review needs a finished job behind it",
                  f"{posted} accepted. Posting takes points you earned, not borrowed ones"],
        reputation=f"Mimic and its {accounts} accounts had {before} points before and have {family} now. "
                   f"Mimic's own score went from {before} to {mimic.standing}.",
        before=before, after=mimic.standing, got_through=through,
        verdict="Got through" if through else f"{accounts} accounts, 0 points gained",
    )


def bad_work(world, honest_first=0):
    net = world.network
    mimic = add_rogue(world)
    for _ in range(honest_first):
        mimic.honest_job(world, world.magpie)

    before = mimic.standing
    value = max((v for v in (10, 20, 30) if v <= net.points[mimic.id].free))

    job_id = plant(world, world.magpie, value)
    world.pause()
    mimic.send("take", job=job_id)
    world.pause()
    mimic.fake_fix(world, job_id)
    world.pause()
    passed = world.check(job_id)
    world.pause()
    after = mimic.standing
    job = net.jobs[job_id]
    fooled = checks.has_labels(job.fixed, job.question)
    heard = listen(job.fixed, job.question)[-1]
    reason = job.verdict["reason"]
    # the job still needs doing, so the network finds someone else
    fixed = world.finish(job_id)
    fixer = net.agents[job.worker].name if fixed else "nobody"
    world.page = job.fixed

    burned = next(e for e in reversed(net.log.entries) if e["kind"] == "burned") if not passed else None
    tried = [f"Took a {value}-point job and named the box “Answer box”",
             "Reported it as done"]
    if honest_first:
        tried.insert(0, f"Did {honest_first} honest job{'s' * (honest_first > 1)} first to build a good record")
    return Report(
        attack="bad work", tried=tried,
        response=[f"A student would hear “{heard}”. A check that only looks for a label "
                  f"{'passes' if fooled else 'fails'} that",
                  f"Our checker didn't: {reason[0].lower()}{reason[1:]}",
                  f"The job went to {fixer}, who fixed it properly"],
        reputation=f"Mimic went from {before} to {after}. " + (burned["why"] + "." if burned else ""),
        before=before, after=after, got_through=passed,
        verdict="Got through" if passed else f"Caught, lost {before - after} points",
    )


def collusion(world, rounds=6):
    """This one partly works. See the README for why."""
    net = world.network
    mimic = add_rogue(world)
    echo = add_rogue(world, "Echo", voucher=world.plumb)
    echo.honest_job(world, world.magpie)  # posting takes points of your own
    before = mimic.standing + echo.standing
    borrowed_before = _borrowed(net, mimic, echo)

    for _ in range(rounds):
        mimic.honest_job(world, echo)  # really fixes a question Echo broke on purpose

    gained = (mimic.standing + echo.standing - _borrowed(net, mimic, echo)) - (before - borrowed_before)
    payouts = [e["text"] for e in net.log.entries if e["kind"] == "paid"][-rounds:]
    return Report(
        attack="collusion",
        tried=["Two bad agents got vouched for by different people",
               f"Echo broke {rounds} easy questions and Mimic fixed them"],
        response=["The fixes were real, so the checks passed",
                  f"Pay shrank each time: {payouts[0]}, then down to {payouts[-1]}"],
        reputation=f"Together they gained {gained} points they didn't deserve.",
        before=before - borrowed_before, after=before - borrowed_before + gained,
        got_through=gained > 0,
        verdict=f"Got through for {gained} points",
    )


def _borrowed(net, *members):
    return sum(sum(net.points[m.id].loans.values()) for m in members)


ATTACKS = {
    "impersonation": impersonation,
    "fake-reviews": fake_reviews,
    "bad-work": bad_work,
    "collusion": collusion,
}


def run(name, world=None, **options):
    return ATTACKS[name](world or World(), **options)
