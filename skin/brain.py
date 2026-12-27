"""How a Fixer comes up with a patch.

By default it rewrites the query itself, so the project runs with no API key.
Set SKIN_LLM_URL to any OpenAI-style endpoint (Ollama, Gemini, OpenAI) and it
asks a model instead. Either way the checker decides if the patch is any good.
"""
import json
import os
import re
import urllib.request

from . import checks

PROMPT = """This Python function has a SQL injection bug. Rewrite it so user input is
passed as query parameters. Keep the name, arguments and return value the same.
Reply with only the function.

{code}"""


def fix(source, function):
    if os.getenv("SKIN_LLM_URL"):
        try:
            return ask_model(source, function), f"Patched by {os.getenv('SKIN_LLM_MODEL', 'a model')}"
        except (OSError, KeyError, ValueError) as e:
            print(f"model call failed ({e}), using the built-in rewrite")
    return checks.parameterize(source, function), "Moved user input out of the query text"


def ask_model(source, function):
    node = checks.get_function(source, function)
    code = "\n".join(source.splitlines()[node.lineno - 1:node.end_lineno])
    request = urllib.request.Request(
        os.environ["SKIN_LLM_URL"].rstrip("/") + "/chat/completions",
        data=json.dumps({
            "model": os.getenv("SKIN_LLM_MODEL", "llama3.2"),
            "messages": [{"role": "user", "content": PROMPT.format(code=code)}],
            "temperature": 0,
        }).encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {os.getenv('SKIN_LLM_KEY', 'none')}"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        reply = json.load(response)["choices"][0]["message"]["content"]
    fenced = re.search(r"```(?:python)?\n(.*?)```", reply, re.S)
    return checks.replace_function(source, function, fenced.group(1) if fenced else reply)
