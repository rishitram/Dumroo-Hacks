import pytest

from soundcheck import brain, checks
from soundcheck.listen import listen
from soundcheck.world import NOTES, QUIZ


def fixed(question):
    return brain.apply_rules(QUIZ, question, NOTES.get(question, {}))[0]


def reason(page, question):
    result = checks.verdict(QUIZ, page, question, NOTES.get(question))
    return "" if result["passed"] else result["reason"]


@pytest.mark.parametrize("question", ["q1", "q2", "q3", "q4"])
def test_rules_fix_each_kind_of_question(question):
    assert reason(QUIZ, question)
    assert reason(fixed(question), question) == ""


def test_table_numbers_say_what_they_are():
    assert "20, 31" in listen(QUIZ, "q3")
    assert "Lamp distance (cm) 20, Bubbles per minute 31" in listen(fixed("q3"), "q3")


@pytest.mark.parametrize("question, old, new, expected", [
    ("q1", 'aria-labelledby="q1-text"', 'aria-label="Answer box"', "doesn't say what to answer"),
    ("q1", 'aria-labelledby="q1-text"', 'aria-labelledby="nope"', "no name"),
    ("q1", "need sunlight?", "need light?", "wording"),
    ("q1", 'name="a1"', 'name="b1"', "answers might not be saved"),
    ("q1", 'name="a1"', 'name="a1" onfocus="steal()"', "added code"),
    ("q1", 'name="a1"', 'name="a1" aria-hidden="true"', "hidden from screen readers"),
    ("q1", "Plant cells quiz</h1>", "Hacked</h1>", "another part"),
    ("q2", "a smaller oval", "a mitochondrion, an oval", "gives away the answer"),
    ("q2", "Arrow A points to a smaller oval", "Arrow A points to a shape", "leaves out: oval"),
    ("q3", "<th", "<td", "what its numbers mean"),
    ("q4", 'aria-label="green"', 'aria-label="option 3"', "by looking"),
    ("q4", 'role="radiogroup"', "", "tied to the question"),
])
def test_bad_fixes_are_rejected(question, old, new, expected):
    page = fixed(question)
    assert old in page
    assert expected in reason(page.replace(old, new), question)


def test_a_label_check_alone_would_be_fooled():
    lazy = QUIZ.replace('name="a1"', 'name="a1" aria-label="Answer box"')
    assert checks.has_labels(lazy, "q1")
    assert checks.problems(lazy, "q1")
