"""Sets up the network everyone starts from, and runs jobs on it."""
import json
from pathlib import Path

from .crew import Checker, Finder, Fixer
from .network import Network, Refused

HERE = Path(__file__).parent
QUIZ = (HERE / "web" / "quiz" / "quiz.html").read_text()
NOTES = json.loads((HERE / "quiz_notes.json").read_text())

# one broken question each, for when an attack needs a job to work on
SPARE_QUESTIONS = [
    "What gas do plants take in?",
    "Which part of a plant takes in water?",
    "What makes leaves green?",
    "What do bees carry between flowers?",
    "Where in the leaf is food made?",
]


class World:
    def __init__(self, seed=None, pause=lambda: None):
        self.network = Network(seed)
        self.pause = pause  # the dashboard uses this to slow things down
        self.members = {}
        self.page = QUIZ  # what the dashboard shows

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
            "fix-quiz", "work", job.value, avoid=[job.poster, *job.turned_down])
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

    def fix_quiz(self):
        """The real task: make every question work for a student who can't see it."""
        for question, value in self.magpie.scan(self.page, NOTES):
            self.pause()
            job_id = self.magpie.send("post", question=question, page=self.page, value=value,
                                      notes=NOTES.get(question))
            self.pause()
            if not self.finish(job_id):
                raise Refused(f"nobody could fix {question}")
            job = self.network.jobs[job_id]
            self.page = job.fixed
            self.magpie.send("review", about=job.worker, job=job_id, stars=5,
                             text="Makes sense when I listen to it")
        return self.page

    def spare_page(self):
        """A one-question page with an answer box nobody named."""
        n = len(self.network.jobs) + 1
        text = SPARE_QUESTIONS[n % len(SPARE_QUESTIONS)]
        section = (f'<section id="q{n}">\n<p class="question">{n}. {text}</p>\n'
                   f'<input type="text" name="a{n}">\n</section>')
        self.page = QUIZ[:QUIZ.index("<section")] + section + QUIZ[QUIZ.index("\n</form>"):]
        return f"q{n}", self.page
