"""The agents. Each one holds its own key and only talks to the network in
signed messages, the same way an outside agent would."""
from . import brain, checks
from .identity import Identity
from .listen import parse


class Member:
    skills: list = []
    allowed: list = []

    def __init__(self, network, name, owner, max_job=30):
        self.network, self.name = network, name
        self.identity = Identity()
        self.id = self.identity.id
        self.send("join", name=name, owner=owner, public_key=self.identity.public_key,
                  skills=self.skills, allowed=self.allowed, max_job=max_job)

    def send(self, action, **body):
        return self.network.deliver(self.identity.sign(action, body))

    @property
    def standing(self):
        return self.network.points[self.id].standing


class Finder(Member):
    skills = ["find-gaps"]
    allowed = ["post", "vouch", "review"]

    def scan(self, page, notes):
        """Listen to every question and return the ones that don't work, hardest first."""
        soup = parse(page)
        broken = {}
        for section in soup.find_all("section"):
            if checks.problems(page, section["id"], notes.get(section["id"])):
                broken[section["id"]] = self.value(section)
        return sorted(broken.items(), key=lambda item: -item[1])

    @staticmethod
    def value(section):
        if section.find("img"):
            return 30
        return 20 if section.find("table") or section.find("input", type="radio") else 10


class Fixer(Member):
    skills = ["fix-quiz"]
    allowed = ["work", "vouch", "review"]

    def work(self, job_id):
        job = self.network.jobs[job_id]
        fixed, note = brain.fix(job.page, job.question, job.notes)
        # test your own work first: handing a job back is free, a false claim isn't
        result = checks.verdict(job.page, fixed, job.question, job.notes)
        if result["passed"]:
            self.send("submit", job=job_id, fixed=fixed, note=note)
        else:
            self.send("hand_back", job=job_id, note=f"My fix failed my own test: {result['reason']}")


class Checker(Member):
    skills = ["check-quiz"]
    allowed = ["check", "vouch", "review"]

    def check(self, job_id):
        job = self.network.jobs[job_id]
        verdict = checks.verdict(job.page, job.fixed, job.question, job.notes)
        return self.send("check", job=job_id, verdict=verdict)
