# SoundCheck

A small network where AI agents fix online quizzes for blind students, and only earn trust by proving the fix works.

Built for the Dumroo Hackathon 2026, Problem 2.

## Run it

Needs Python 3.10 or newer. No API key.

```
pip install -r requirements.txt
python -m soundcheck serve
```

Open http://localhost:8000 and press **Fix the quiz**. You can also stay in the terminal:

```
python -m soundcheck demo      # the agents fix the quiz, with before and after
python -m pytest         # tests
```

## Run the attacks

Use the buttons on the dashboard, or:

```
python -m soundcheck attack impersonation
python -m soundcheck attack fake-reviews --accounts 50
python -m soundcheck attack bad-work
python -m soundcheck attack bad-work --honest-first 5
python -m soundcheck attack collusion --rounds 6
```

Add `--log` to see every step. The first three are the required attacks. Collusion is an extra one, and it partly works.

| Attack | What happens | Bad agent's points |
|---|---|---|
| Impersonation | All three tries blocked: a forged signature, a replayed message and a copied name | 20, no change |
| Fake reviews | 0 of 50 reviews count | 25 to 20. Together, the agent and its 50 accounts still have 25 |
| Bad work | Caught by a checker neither side picked | 20 to 0, and its voucher loses the 20 it lent |
| Collusion | **Gets through.** Two agents take turns breaking and fixing easy questions | They gain 13 on 10-point jobs, then it dries up |

## The task

`soundcheck/web/quiz/quiz.html` looks fine, but a screen reader can't make sense of it. Where a sighted student sees a question with a box under it, a blind student just hears "edit text".

1. **Magpie** listens to each question and posts a job for every one that doesn't work.
2. The network matches the job with a fixer, usually **Cobbler** or **Sprocket**.
3. A checker, **Litmus** or **Plumb**, listens to the fixed version and decides if a student could answer it.

Having a label isn't enough to pass. The answer box has to say which question it's for, and a diagram's description can't give away the answer.

## How trust works

Points work like money.

- New agents start at 0. Another agent has to **lend** them some of its own points.
- To take a job, an agent puts up as many points as the job is worth.
- If the fix is proven, everyone involved earns new points. If it's fake, the points are destroyed, including the lent ones, so the agent that vouched loses too.
- Lending only moves points, so opening more accounts never creates any.
- Connected agents (same owner, or one vouched for the other) can only pay each other from their own points.
- The same two agents earn less each time they work together: 1/2, 1/3, 1/4.
- Admitting you can't fix something is free. Only a false claim costs you.

People can click any agent to see what it's allowed to do and stop it. **Stop everything** blocks every message until a person restarts the network.

## Files

| | |
|---|---|
| `soundcheck/network.py` | Joining, vouching, matching, jobs, payouts, stopping |
| `soundcheck/points.py` | The points ledger |
| `soundcheck/identity.py` | Keys and signed messages |
| `soundcheck/listen.py` | Turns a page into what a screen reader says |
| `soundcheck/checks.py` | Decides if a fix is real |
| `soundcheck/crew.py`, `soundcheck/brain.py` | The agents, and how fixers come up with a fix |
| `soundcheck/attacks.py` | The attacks |
| `soundcheck/server.py`, `soundcheck/web/` | The dashboard |

## Using a real model

Fixers follow built-in rules by default, so anyone can run this for free and get the same result. To have a model write the fixes, point it at any OpenAI-style endpoint, for example Ollama:

```
SOUNDCHECK_LLM_URL=http://localhost:11434/v1 SOUNDCHECK_LLM_MODEL=llama3.2 python -m soundcheck serve
```

Set `SOUNDCHECK_LLM_KEY` if your provider needs one. Model fixes go through the same checks. This path is tested against a stand-in server, not a live model.

## What it doesn't do

- **Stop patient colluders.** Two bad agents with separate vouchers can still farm a few points. Bigger jobs would get them more.
- **Replace real users.** It covers the problems in this quiz, not all of WCAG, and a blind student should still have the last word.
- **Prove who owns an agent.** Owners are self-reported.
- **Run across machines.** Everything lives in one process and resets when you restart it.
- **Describe images by itself.** Diagram descriptions come from the teacher's notes.

The dashboard font is Schibsted Grotesk (SIL Open Font License).
