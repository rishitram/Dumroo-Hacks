"""Turns a quiz page into the lines a screen reader would say.

This is a small version of what NVDA or VoiceOver do: it only looks at the
markup, because that's all a blind student's screen reader has to go on.
"""
import re

from bs4 import BeautifulSoup, NavigableString


def parse(page):
    return BeautifulSoup(page, "html.parser")


def clean(text):
    return re.sub(r"\s+", " ", text).strip()


def name_of(tag, soup):
    """The name a screen reader gives a control, or "" if it has none."""
    if ids := tag.get("aria-labelledby"):
        named = [soup.find(id=i) for i in ids.split()]
        if text := clean(" ".join(t.get_text() for t in named if t)):
            return text
    if text := clean(tag.get("aria-label", "")):
        return text
    if tag.get("id") and (label := soup.find("label", attrs={"for": tag["id"]})):
        return clean(label.get_text())
    if label := tag.find_parent("label"):
        return clean(label.get_text())
    return clean(tag.get("title", ""))


def hidden(tag):
    return tag.get("aria-hidden") == "true" or tag.has_attr("hidden") or \
        "display:none" in tag.get("style", "").replace(" ", "")


def read(tag, soup):
    """Yield spoken lines for everything inside a tag, in order."""
    for child in tag.children:
        if isinstance(child, NavigableString):
            if text := clean(child):
                yield text
        elif hidden(child):
            continue
        elif child.name == "input":
            yield read_input(child, soup)
        elif child.name == "img":
            if child.get("alt") is None:
                yield f"Image, {child.get('src', '').split('/')[-1]}"
            elif child["alt"]:
                yield f"Image, {clean(child['alt'])}"
        elif child.name == "table":
            yield from read_table(child)
        else:
            if child.get("role") in ("group", "radiogroup") and (name := name_of(child, soup)):
                yield f"Group, {name}"
            yield from read(child, soup)


def read_input(tag, soup):
    name = name_of(tag, soup)
    kind = "radio button" if tag.get("type") == "radio" else "edit text"
    return f"{name}, {kind}" if name else kind.capitalize()


def read_table(table):
    rows = [row.find_all(["td", "th"]) for row in table.find_all("tr")]
    yield f"Table, {len(rows)} rows, {max(map(len, rows))} columns"
    for row in rows:
        cells = []
        for column, cell in enumerate(row):
            header = rows[0][column] if column < len(rows[0]) else None
            text = clean(cell.get_text())
            if row is not rows[0] and header is not None and header.name == "th":
                text = f"{clean(header.get_text())} {text}"
            cells.append(text)
        yield ", ".join(cells)


def listen(page, question):
    soup = parse(page)
    section = soup.find(id=question)
    return list(read(section, soup)) if section else []
