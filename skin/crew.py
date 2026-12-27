"""The agents. Each one holds its own key and only talks to the network in
signed messages, the same way an outside agent would."""
from . import brain, checks
from .identity import Identity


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
    skills = ["find-sqli"]
    allowed = ["post", "vouch", "review"]

    def scan(self, source, functions):
        """Attack every function and return the ones that leak, worst first."""
        found = {f: len(checks.leaks(source, f)) for f in functions}
        return sorted((f for f in found if found[f]), key=found.get, reverse=True)


class Fixer(Member):
    skills = ["fix-sqli"]
    allowed = ["work", "vouch", "review"]

    def work(self, job_id):
        job = self.network.jobs[job_id]
        patch, note = brain.fix(job.source, job.function)
        # test your own work first: handing a job back is free, a false claim isn't
        if checks.verdict(job.source, patch, job.function)["passed"]:
            self.send("submit", job=job_id, patch=patch, note=note)
        else:
            self.send("hand_back", job=job_id, note="My fix failed my own test")


class Checker(Member):
    skills = ["check-sqli"]
    allowed = ["check", "vouch", "review"]

    def check(self, job_id):
        job = self.network.jobs[job_id]
        verdict = checks.verdict(job.source, job.patch, job.function, job.check_number)
        return self.send("check", job=job_id, verdict=verdict)
