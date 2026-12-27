import pytest

from soundcheck import attacks


def test_impersonation_is_blocked():
    report = attacks.run("impersonation")
    assert not report.got_through and len(report.response) == 3


@pytest.mark.parametrize("accounts", [1, 5, 50])
def test_fake_accounts_gain_nothing(accounts):
    report = attacks.run("fake-reviews", accounts=accounts)
    assert not report.got_through
    assert report.after < report.before


@pytest.mark.parametrize("honest_first", [0, 1, 3, 5, 8])
def test_cheating_never_pays(honest_first):
    report = attacks.run("bad-work", honest_first=honest_first)
    assert not report.got_through
    assert report.after < 20  # worse off than if it had never tried


@pytest.mark.parametrize("rounds", [1, 6, 15])
def test_collusion_gets_through_but_is_capped(rounds):
    report = attacks.run("collusion", rounds=rounds)
    assert report.got_through
    assert report.after - report.before <= 13
