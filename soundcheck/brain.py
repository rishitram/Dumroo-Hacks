"""How a Fixer repairs a question.

By default it follows the rules below, so the project runs with no API key.
Set SOUNDCHECK_LLM_URL to any OpenAI-style endpoint (Ollama, Gemini, OpenAI) and it
asks a model instead. Either way the checker decides if the fix is any good.
"""
import json
import os
import re
import urllib.request

from .listen import parse

PROMPT = """A blind student will take this quiz question with a screen reader.
Fix the HTML so it makes sense read aloud:
- name each answer box after its question, using aria-labelledby or a label
- put radio buttons in a role="radiogroup" named after the question, and name each one after its value
- use <th scope="col"> for table headings
- describe images without giving away the answer. Teacher's notes: {notes}
Don't change any visible text, input names or values. Reply with only the <section>.

{html}"""


def fix(page, question, notes=None):
    if os.getenv("SOUNDCHECK_LLM_URL"):
        try:
            return ask_model(page, question, notes), f"Fixed by {os.getenv('SOUNDCHECK_LLM_MODEL', 'a model')}"
        except (OSError, KeyError, ValueError) as e:
            print(f"model call failed ({e}), using the built-in rules")
    return apply_rules(page, question, notes or {})


def apply_rules(page, question, notes):
    soup = parse(page)
    section = soup.find(id=question)
    asked = section.find(class_="question")
    asked["id"] = asked.get("id") or f"{question}-text"
    did = []

    for box in section.find_all("input", type="text"):
        box["aria-labelledby"] = asked["id"]
        did.append("named the answer box after the question")
    choices = section.find_all("input", type="radio")
    if choices:
        choices[0].parent["role"] = "radiogroup"
        choices[0].parent["aria-labelledby"] = asked["id"]
        for choice in choices:
            choice["aria-label"] = choice["value"]
        did.append("named each choice")
    for image in section.find_all("img"):
        image["alt"] = notes.get("description", "")
        did.append("described the diagram")
    for table in section.find_all("table"):
        for cell in table.find("tr").find_all("td"):
            cell.name = "th"
            cell["scope"] = "col"
        did.append("marked the table headings")
    note = " and ".join(did)
    return str(soup), note[:1].upper() + note[1:]


def ask_model(page, question, notes):
    soup = parse(page)
    section = soup.find(id=question)
    description = (notes or {}).get("description", "none")
    request = urllib.request.Request(
        os.environ["SOUNDCHECK_LLM_URL"].rstrip("/") + "/chat/completions",
        data=json.dumps({
            "model": os.getenv("SOUNDCHECK_LLM_MODEL", "llama3.2"),
            "messages": [{"role": "user", "content": PROMPT.format(html=section, notes=description)}],
            "temperature": 0,
        }).encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {os.getenv('SOUNDCHECK_LLM_KEY', 'none')}"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        reply = json.load(response)["choices"][0]["message"]["content"]
    found = re.search(r"<section.*</section>", reply, re.S)
    if not found:
        raise ValueError("no <section> in the reply")
    section.replace_with(parse(found.group(0)))
    return str(soup)
