"""The network: who is here, who trusts whom, and which jobs are open.

Agents can only do things by sending a signed message to `deliver`. Everything
that changes trust happens in this file.
"""
import random
from collections import Counter
from dataclasses import dataclass, field

from . import checks
from .identity import Message, id_from_key
from .log import ActivityLog
from .points import NotEnoughPoints, Points

MIN_LOAN = 5
SMALLEST_JOB = 10
PROFILE_FIELDS = {"name", "owner", "public_key", "skills", "allowed", "max_job"}


def label(question):
    return "question " + question.lstrip("q")


class Refused(Exception):
    """The network said no. The message is shown to people, so keep it readable."""


@dataclass
class Agent:
    id: str
    name: str
    owner: str
    public_key: str
    skills: list
    allowed: list  # what the owner lets it do: post, work, check, vouch, review
    max_job: int = 30
    vouched_by: str | None = None
    founder: bool = False
    stopped: bool = False
    passed: int = 0
    failed: int = 0


@dataclass
class Job:
    id: int
    poster: str
    question: str
    page: str
    notes: dict  # what the teacher says a diagram shows, never sent to students
    value: int
    problems: list
    status: str = "open"  # open, taken, submitted, proven
    worker: str | None = None
    checker: str | None = None
    fixed: str | None = None
    verdict: dict | None = None
    turned_down: list = field(default_factory=list)  # workers who already failed it


class Network:
    def __init__(self, seed=None):
        self.agents: dict[str, Agent] = {}
        self.jobs: dict[int, Job] = {}
        self.points = Points()
        self.log = ActivityLog()
        self.reviews = []
        self.halted = False
        self._seen = set()
        self._pairs = Counter()  # how often a poster and worker were paid together
        self._rng = random.Random(seed)

    # -- messages ---------------------------------------------------------

    def deliver(self, msg: Message):
        """Check a message really came from who it says, then act on it."""
        if self.halted:
            raise Refused("a person has stopped the network")
        if msg.action == "join":
            return self._join(msg)

        agent = self.agents.get(msg.agent)
        if agent is None:
            raise Refused("unknown agent")
        if not msg.signed_by(agent.public_key):
            # Don't punish the named agent: it is the victim here.
            self.log.add("blocked", f"Rejected a message claiming to be {agent.name}",
                         "The signature doesn't match its key", attack="impersonation")
            raise Refused(f"signature does not match {agent.name}'s key")
        if msg.nonce in self._seen:
            self.log.add("blocked", f"Rejected a repeat of an old message from {agent.name}",
                         "Each signed message works once", attack="impersonation")
            raise Refused("this message was already used")
        self._seen.add(msg.nonce)
        if agent.stopped:
            raise Refused(f"{agent.name} has been stopped by a person")

        permission, handler = {
            "vouch": ("vouch", self._vouch),
            "post": ("post", self._post),
            "take": ("work", self._take),
            "submit": ("work", self._submit),
            "hand_back": ("work", self._hand_back),
            "check": ("check", self._check),
            "review": ("review", self._review),
        }.get(msg.action, (None, None))
        if handler is None:
            raise Refused(f"unknown action {msg.action}")
        if permission not in agent.allowed:
            raise Refused(f"{agent.name}'s owner doesn't allow it to {permission}")
        try:
            return handler(agent, **msg.body)
        except NotEnoughPoints as e:
            raise Refused(f"{agent.name} {e}") from None
        except (TypeError, AttributeError):
            raise Refused(f"that {msg.action} message is missing something or has the wrong type") from None

    def _join(self, msg):
        profile = msg.body
        if set(profile) - PROFILE_FIELDS:
            # founder, passed and vouched_by are ours to set, not the agent's
            raise Refused("a profile can't include " + ", ".join(set(profile) - PROFILE_FIELDS))
        key = profile["public_key"]
        if msg.agent != id_from_key(key) or not msg.signed_by(key):
            raise Refused("the id doesn't belong to this key")
        if msg.agent in self.agents:
            raise Refused("already joined")
        if any(a.name.casefold() == profile["name"].casefold() for a in self.agents.values()):
            self.log.add("blocked", f"Turned away a second agent called {profile['name']}",
                         "That name belongs to a different key", attack="impersonation")
            raise Refused(f"the name {profile['name']} is taken")
        self.agents[msg.agent] = Agent(id=msg.agent, **profile)
        self.log.add("join", f"{profile['name']} joined with 0 points",
                     "New agents start with nothing until someone vouches for them", msg.agent)
        return msg.agent

    def seed_founder(self, agent_id, points):
        """Give a starting agent its points. Only whoever runs the network does this."""
        agent = self.agents[agent_id]
        agent.founder = True
        self.points.mint(agent_id, points)
        self.log.add("founder", f"{agent.name} starts with {points} points",
                     "Trust has to start somewhere, so a person picked the first agents", agent_id)

    # -- vouching ---------------------------------------------------------

    def _vouch(self, voucher, newcomer, amount):
        target = self._get_agent(newcomer)
        if target.founder or target.vouched_by or newcomer == voucher.id:
            raise Refused(f"{target.name} can't be vouched for")
        if type(amount) is not int:  # NaN slips past every comparison below
            raise Refused("points have to be whole numbers")
        if amount < MIN_LOAN:
            raise Refused(f"the smallest loan is {MIN_LOAN} points")
        self.points.lend(voucher.id, newcomer, amount)
        target.vouched_by = voucher.id
        self.log.add("vouch", f"{voucher.name} lent {amount} points to {target.name}",
                     f"If {target.name} cheats, {voucher.name} loses them",
                     voucher.id, to=newcomer, amount=amount)

    def branch(self, agent_id):
        """The agent just below the founder in this agent's vouching chain."""
        agent = self.agents[agent_id]
        while agent.vouched_by and not self.agents[agent.vouched_by].founder:
            agent = self.agents[agent.vouched_by]
        return agent.id

    def related(self, a, b):
        x, y = self.agents[a], self.agents[b]
        return (x.owner == y.owner or self.branch(a) == self.branch(b)
                or x.vouched_by == b or y.vouched_by == a)

    # -- discovery --------------------------------------------------------

    def find_partner(self, skill, permission, value, avoid=()):
        """Pick an agent for a job. Returns the agent and the reason it was picked."""
        able = [
            a for a in self.agents.values()
            if skill in a.skills and permission in a.allowed and not a.stopped
            and a.max_job >= value and self.points[a.id].free >= value
            and not any(a.id == other or self.related(a.id, other) for other in avoid)
        ]
        if not able:
            raise Refused(f"nobody trusted enough can do a {value}-point {skill} job")
        if value <= SMALLEST_JOB:
            # small jobs go to whoever has done least, or newcomers never get a start
            pick = min(able, key=lambda a: (a.passed + a.failed, a.name))
            why = f"Small job, so it goes to the least experienced of {len(able)} who qualify"
        else:
            pick = max(able, key=lambda a: (self.track_record(a), self.points[a.id].free))
            why = (f"Best record of {len(able)} who qualify: {pick.passed} proven, "
                   f"{pick.failed} failed, {self.points[pick.id].free} points free")
        return pick, why

    @staticmethod
    def track_record(agent):
        # the +1/+2 stops a single lucky job from beating a long good history
        return (agent.passed + 1) / (agent.passed + agent.failed + 2)

    # -- jobs -------------------------------------------------------------

    def _post(self, poster, question, page, value, notes=None):
        if value not in (10, 20, 30):
            raise Refused("jobs are worth 10, 20 or 30 points")
        if self.points[poster.id].own < value // 2:
            raise Refused(f"{poster.name} can't cover the {value // 2}-point reward")
        found = checks.problems(page, question, notes)
        if not found:
            raise Refused(f"{question} already works with a screen reader")
        job = Job(len(self.jobs) + 1, poster.id, question, page, notes or {}, value, found)
        self.jobs[job.id] = job
        self.log.add("post", f"{poster.name} posted a {value}-point job: fix {label(question)}",
                     "; ".join(found).capitalize(), poster.id, job=job.id)
        return job.id

    def _take(self, worker, job):
        job = self._get_job(job, "open")
        if worker.id == job.poster or worker.id in job.turned_down:
            raise Refused(f"{worker.name} can't take this job")
        if job.value > worker.max_job:
            raise Refused(f"{worker.name}'s owner caps it at {worker.max_job}-point jobs")
        self.points.lock(worker.id, job.value)
        job.worker, job.status = worker.id, "taken"
        self.log.add("take", f"{worker.name} took job {job.id} and put {job.value} points on it",
                     "You can only take a job if you have as much to lose as it's worth",
                     worker.id, job=job.id)

    def _submit(self, worker, job, fixed, note=""):
        job = self._get_job(job, "taken")
        if job.worker != worker.id:
            raise Refused("not your job")
        job.fixed, job.status = fixed, "submitted"
        self.log.add("submit", f"{worker.name} says {label(job.question)} is fixed", note,
                     worker.id, job=job.id)

    def _hand_back(self, worker, job, note=""):
        """Admitting you're stuck is free. Only a false claim costs points."""
        job = self._get_job(job, "taken")
        if job.worker != worker.id:
            raise Refused("not your job")
        self.points.unlock(worker.id, job.value)
        job.turned_down.append(worker.id)
        job.worker, job.status = None, "open"
        self.log.add("hand_back", f"{worker.name} handed job {job.id} back", note,
                     worker.id, job=job.id)

    def assign_checker(self, job_id):
        """The network picks the checker, and never one tied to either side."""
        job = self._get_job(job_id, "submitted")
        able = [
            a for a in self.agents.values()
            if "check" in a.allowed and not a.stopped and self.points[a.id].free >= job.value
            and not self.related(a.id, job.poster) and not self.related(a.id, job.worker)
        ]
        if not able:
            raise Refused("no independent checker is available")
        job.checker = self._rng.choice(able).id
        return job.checker

    def _check(self, checker, job, verdict):
        job = self._get_job(job, "submitted")
        if checker.id != job.checker:
            raise Refused(f"{checker.name} wasn't picked to check this job")

        actual = checks.verdict(job.page, job.fixed, job.question, job.notes)
        if verdict["passed"] != actual["passed"]:
            lost = self.points.burn(checker.id, job.value)
            checker.failed += 1
            job.checker = None
            self.log.add("caught", f"{checker.name} lied about job {job.id} and lost {job.value} points",
                         "Rerunning the same check gave a different result",
                         checker.id, job=job.id, lost_by=lost)
            raise Refused("the verdict doesn't match a rerun")

        job.verdict = actual
        if actual["passed"]:
            self._pay(job, checker)
        else:
            self._punish(job, checker)
        return actual["passed"]

    def _pay(self, job, checker):
        job.status = "proven"
        worker, poster = self.agents[job.worker], self.agents[job.poster]
        self.points.unlock(worker.id, job.value)
        worker.passed += 1
        checker.passed += 1
        self.log.add("proven", f"{checker.name} proved {label(job.question)} is fixed",
                     job.verdict["reason"], checker.id, job=job.id)

        reward = job.value // 2
        if self.related(worker.id, poster.id):
            # friends paying friends: points move, none are created
            reward = min(reward, self.points[poster.id].own, self.points[poster.id].free)
            self.points.transfer(poster.id, worker.id, reward)
            self.log.add("paid", f"{poster.name} paid {worker.name} {reward} of its own points",
                         "They're connected, so this job creates no new trust", worker.id, job=job.id)
            return

        pair = frozenset((worker.id, poster.id))
        self._pairs[pair] += 1
        times = self._pairs[pair]
        shares = [(worker, reward // times), (poster, job.value // 5 // times),
                  (checker, job.value // 10 // times)]
        for agent, amount in shares:
            self.points.mint(agent.id, amount)
        self.log.add("paid", ", ".join(f"{a.name} +{amount}" for a, amount in shares),
                     "Proven work between unconnected agents" if times == 1 else
                     f"Paid at 1/{times} because these two have worked together before",
                     worker.id, job=job.id)
        self._maybe_graduate(worker)

    def _punish(self, job, checker):
        worker = self.agents[job.worker]
        self.points.unlock(worker.id, job.value)
        lost_by = self.points.burn(worker.id, job.value)
        worker.failed += 1
        job.turned_down.append(worker.id)
        job.worker, job.checker, job.status = None, None, "open"
        self.log.add("caught", f"{checker.name} caught {worker.name}: {label(job.question)} still isn't usable",
                     job.verdict["reason"], checker.id, job=job.id, attack="bad work")
        blame = [f"{self.agents[v].name} lost {n} it had lent" for v, n in lost_by.items()]
        self.log.add("burned", f"{worker.name} lost {job.value} points",
                     "; ".join(blame) or "All of it was its own", worker.id, job=job.id)

    def _maybe_graduate(self, worker):
        """Pay the loan back once the newcomer has earned enough to replace it.

        It has to keep enough for the smallest job, or paying back would lock it out.
        """
        account = self.points[worker.id]
        borrowed = sum(account.loans.values())
        if not borrowed or account.own < max(borrowed, SMALLEST_JOB) or account.free < borrowed:
            return
        for voucher, amount in self.points.repay(worker.id).items():
            self.log.add("graduate", f"{worker.name} gave {self.agents[voucher].name} "
                         f"its {amount} points back",
                         "It has earned as much as it borrowed, so it can stand on its own", worker.id)

    # -- reviews ----------------------------------------------------------

    def _review(self, author, about, job, stars, text=""):
        """Reviews are for people to read. They never create points."""
        target = self._get_agent(about)
        if stars not in (1, 2, 3, 4, 5):
            raise Refused("reviews are 1 to 5 stars")
        found = self.jobs.get(job)
        if not found or found.status != "proven" or {author.id, about} != {found.poster, found.worker}:
            self.log.add("blocked", f"Threw out {author.name}'s {stars}-star review of {target.name}",
                         "They never finished a job together", author.id, attack="fake reviews")
            raise Refused("no finished job between these two")
        if any(r["job"] == job and r["author"] == author.id for r in self.reviews):
            raise Refused("already reviewed")
        connected = self.related(author.id, about)
        self.reviews.append({"author": author.id, "about": about, "job": job,
                             "stars": stars, "text": text, "connected": connected})
        self.log.add("review", f"{author.name} gave {target.name} {stars} stars",
                     "Marked as connected, so it's left out of the average" if connected else text,
                     author.id, job=job)

    def rating(self, agent_id):
        stars = [r["stars"] for r in self.reviews if r["about"] == agent_id and not r["connected"]]
        return round(sum(stars) / len(stars), 1) if stars else None

    # -- people in charge -------------------------------------------------

    def set_stopped(self, agent_id, stopped):
        agent = self._get_agent(agent_id)
        agent.stopped = stopped
        self.log.add("human", f"A person {'stopped' if stopped else 'restarted'} {agent.name}",
                     "None of its messages will be accepted" if stopped else "", agent_id)
        if stopped:
            for job in self.jobs.values():
                if job.worker == agent_id and job.status in ("taken", "submitted"):
                    self.points.unlock(agent_id, job.value)
                    job.worker, job.checker, job.status = None, None, "open"

    def set_halted(self, halted):
        self.halted = halted
        self.log.add("human", f"A person {'stopped' if halted else 'restarted'} the whole network")

    # -- lookups ----------------------------------------------------------

    def _get_agent(self, agent_id):
        if agent_id not in self.agents:
            raise Refused("no such agent")
        return self.agents[agent_id]

    def _get_job(self, job_id, status):
        job = self.jobs.get(job_id)
        if job is None or job.status != status:
            raise Refused(f"job {job_id} isn't {status}")
        return job
