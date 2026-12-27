"""The trust ledger.

Points work like money. They are created when a job is proven, destroyed when
an agent is caught, and otherwise only move around. Vouching for someone moves
your points to them, which is why making fake accounts never adds any up.
"""
from collections import defaultdict
from dataclasses import dataclass, field


class NotEnoughPoints(Exception):
    pass


@dataclass
class Account:
    own: int = 0
    bonded: int = 0  # locked while a job is in progress
    loans: dict = field(default_factory=lambda: defaultdict(int))  # voucher id -> points

    @property
    def standing(self):
        return self.own + sum(self.loans.values())

    @property
    def free(self):
        return self.standing - self.bonded


class Points:
    def __init__(self):
        self.accounts = defaultdict(Account)
        self.minted = 0
        self.burned = 0

    def __getitem__(self, agent) -> Account:
        return self.accounts[agent]

    def total(self):
        return sum(a.standing for a in self.accounts.values())

    def mint(self, agent, amount):
        self.accounts[agent].own += amount
        self.minted += amount

    def lend(self, voucher, newcomer, amount):
        acct = self.accounts[voucher]
        # borrowed points can't be lent on, only ones you earned
        if amount <= 0 or amount > min(acct.own, acct.free):
            raise NotEnoughPoints(f"can lend at most {max(0, min(acct.own, acct.free))}")
        acct.own -= amount
        self.accounts[newcomer].loans[voucher] += amount

    def repay(self, newcomer):
        """Return every loan to the agent that made it."""
        repaid = dict(self.accounts[newcomer].loans)
        for voucher, amount in repaid.items():
            self.accounts[voucher].own += amount
        self.accounts[newcomer].loans.clear()
        return repaid

    def transfer(self, payer, payee, amount):
        acct = self.accounts[payer]
        if amount > min(acct.own, acct.free):
            raise NotEnoughPoints(f"needs {amount} points of its own")
        acct.own -= amount
        self.accounts[payee].own += amount

    def lock(self, agent, amount):
        acct = self.accounts[agent]
        if amount > acct.free:
            raise NotEnoughPoints(f"needs {amount} free points, has {acct.free}")
        acct.bonded += amount

    def unlock(self, agent, amount):
        self.accounts[agent].bonded -= amount

    def burn(self, agent, amount):
        """Destroy a bond. Earned points go first, then the borrowed ones.

        Returns what each voucher lost, so the log can name them.
        """
        acct = self.accounts[agent]
        left = amount
        from_own = min(acct.own, left)
        acct.own -= from_own
        left -= from_own
        lost_by = {}
        for voucher in list(acct.loans):
            hit = min(acct.loans[voucher], left)
            if hit:
                acct.loans[voucher] -= hit
                lost_by[voucher] = hit
                left -= hit
            if not acct.loans[voucher]:
                del acct.loans[voucher]
        self.burned += amount - left
        return lost_by
