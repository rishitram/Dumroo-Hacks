"""Sets up the network everyone starts from, and runs jobs on it."""
from pathlib import Path

from . import checks
from .crew import Checker, Finder, Fixer
from .network import Network, Refused

GRADEBOOK = (Path(__file__).parent / "targets" / "gradebook.py").read_text()
FUNCTIONS = ["find_student", "report_card", "parent_login", "class_list"]
VALUES = {"parent_login": 30, "find_student": 20, "report_card": 10}


class World:
    def __init__(self, seed=None, pause=lambda: None):
        self.network = Network(seed)
        self.pause = pause  # the dashboard uses this to slow things down
        self.members = {}

        self.magpie = self.add(Finder(self.network, "Magpie", "Maple Street School"), 60)
        self.cobbler = self.add(Fixer(self.network, "Cobbler", "Dev's Repair Shop"), 80)
        self.sprocket = self.add(Fixer(self.network, "Sprocket", "Night Shift Labs"), 60)
        self.litmus = self.add(Checker(self.network, "Litmus", "Proof & Co"), 60)
        self.plumb = self.add(Checker(self.network, "Plumb", "Level Best"), 60)
        self.wren = self.add(Fixer(self.network, "Wren", "Ines (solo)", max_job=10))
        self.cobbler.send("vouch", newcomer=self.wren.id, amount=15)

    def add(self, member, founder_points=0):
        self.members[member.id] = member
        if founder_points:
            self.network.seed_founder(member.id, founder_points)
        return member

    def assign(self, job_id):
        """Find a worker for a job and have it take it."""
        job = self.network.jobs[job_id]
        agent, why = self.network.find_partner(
            "fix-sqli", "work", job.value, avoid=[job.poster, *job.turned_down])
        self.network.log.add("match", f"Matched job {job_id} with {agent.name}", why,
                             agent.id, job=job_id)
        self.pause()
        self.members[agent.id].send("take", job=job_id)
        return self.members[agent.id]

    def finish(self, job_id, tries=5):
        """Work on a job until a checker proves it's done."""
        job = self.network.jobs[job_id]
        for _ in range(tries):
            worker = self.assign(job_id)
            self.pause()
            try:
                worker.work(job_id)
            except Refused:
                if self.network.halted:
                    raise
                continue  # someone stopped this worker, so the job is open again
            self.pause()
            if job.status == "submitted":
                self.check(job_id)
                self.pause()
            if job.status == "proven":
                return True
        return False

    def check(self, job_id):
        return self.members[self.network.assign_checker(job_id)].check(job_id)

    def fix_gradebook(self):
        """The real task: find and fix every injection bug in the gradebook app."""
        source = GRADEBOOK
        for function in self.magpie.scan(source, FUNCTIONS):
            self.pause()
            job_id = self.magpie.send("post", function=function, source=source,
                                      value=VALUES[function])
            self.pause()
            if not self.finish(job_id):
                raise Refused(f"nobody could fix {function}")
            job = self.network.jobs[job_id]
            source = job.patch
            self.magpie.send("review", about=job.worker, job=job_id, stars=5,
                             text=f"{function}() holds up")
        return source

    def plant_bug(self, function="report_card"):
        """A fresh copy of one buggy function, for when a scenario needs another job."""
        name = f"{function}_{len(self.network.jobs) + 1}"
        node = checks.get_function(GRADEBOOK, function)
        code = "\n".join(GRADEBOOK.splitlines()[node.lineno - 1:node.end_lineno])
        return name, code.replace(f"def {function}", f"def {name}") + "\n"
