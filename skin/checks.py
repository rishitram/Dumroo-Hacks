"""What counts as proof that a blind student can answer a question.

Having a label isn't enough, it has to say something useful. Every rule here
can be rerun by anyone on the same page and gives the same answer.
"""
from .listen import clean, hidden, listen, name_of, parse

SAFE_TAGS = {"section", "p", "label", "input", "img", "table", "thead", "tbody", "tr", "td", "th",
             "caption", "div", "span", "fieldset", "legend"}


def problems(page, question, notes=None):
    """Everything that would stop a blind student from answering."""
    soup = parse(page)
    section = soup.find(id=question)
    if section is None:
        return ["the question is missing"]
    asked = clean(section.find(class_="question").get_text())
    found = []

    if not any(asked in line for line in listen(page, question)):
        found.append("the question itself is never read out")
    for box in section.find_all("input", type="text"):
        name = name_of(box, soup)
        if not name:
            found.append("the answer box has no name")
        elif asked not in name:
            found.append(f"the answer box is called “{name}”, which doesn't say what to answer")
    found += _choice_problems(section, soup, asked)
    for image in section.find_all("img"):
        found += _image_problems(image, notes or {})
    for table in section.find_all("table"):
        if any(cell.name != "th" for cell in table.find("tr").find_all(["td", "th"])):
            found.append("the table never says what its numbers mean")
    if any(hidden(tag) for tag in section.find_all(["input", "img", "table"])):
        found.append("part of the question is hidden from screen readers")
    return found


def _choice_problems(section, soup, asked):
    choices = section.find_all("input", type="radio")
    if not choices:
        return []
    found = []
    if not all(c["value"].lower() in name_of(c, soup).lower() for c in choices):
        found.append("the choices can only be told apart by looking")
    group = choices[0].find_parent(attrs={"role": "radiogroup"})
    if group is None or asked not in name_of(group, soup):
        found.append("the choices aren't tied to the question")
    return found


def _image_problems(image, notes):
    alt = clean(image.get("alt") or "")
    if not alt:
        return ["the diagram has no description"]
    if notes.get("answer") and notes["answer"].lower() in alt.lower():
        return ["the description gives away the answer"]
    missing = [w for w in notes.get("must_mention", []) if w.lower() not in alt.lower()]
    return [f"the description leaves out: {', '.join(missing)}"] if missing else []


def has_labels(page, question):
    """The weaker check many tools stop at: is there any label at all?"""
    soup = parse(page)
    section = soup.find(id=question)
    return all(name_of(i, soup) for i in section.find_all("input")) and \
        all(i.get("alt") for i in section.find_all("img"))


def verdict(original, fixed, question, notes=None):
    if reason := _changed_too_much(original, fixed, question):
        return {"passed": False, "reason": reason}
    left = problems(fixed, question, notes)
    if left:
        return {"passed": False, "reason": left[0][0].upper() + left[0][1:]}
    return {"passed": True, "reason": "Every part of the question makes sense read aloud"}


def _changed_too_much(original, fixed, question):
    """A fix may add names and descriptions. It may not change the quiz."""
    before, after = parse(original), parse(fixed)
    old, new = before.find(id=question), after.find(id=question)
    if new is None:
        return "The question is gone"
    if clean(old.get_text()) != clean(new.get_text()):
        return "It changed the wording students see"
    if _answers(old) != _answers(new):
        return "It changed the answer boxes, so answers might not be saved"
    if any(tag.name not in SAFE_TAGS or any(a.startswith("on") for a in tag.attrs)
           for tag in new.find_all(True)):
        return "It added code to the page"
    old.extract()
    new.extract()
    if str(before) != str(after):
        return "It changed another part of the quiz"
    return None


def _answers(section):
    return [(i.get("type"), i.get("name"), i.get("value")) for i in section.find_all("input")]
