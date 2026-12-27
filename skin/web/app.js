const COLORS = {
  Magpie: "#2f55d4", Cobbler: "#f0a202", Sprocket: "#0f9b8e",
  Litmus: "#d0407f", Plumb: "#7a55c7", Wren: "#5f9a2f",
  Mimic: "#18213d", Echo: "#7d4a2d",
};
const ATTACKS = [
  { id: "impersonation", label: "Impersonate", about: "Pretend to be Cobbler, the most trusted fixer." },
  { id: "fake-reviews", label: "Fake reviews", about: "Praise yourself from extra accounts.",
    slider: { name: "accounts", min: 1, max: 50, value: 50, text: n => `${n} account${n == 1 ? "" : "s"}` } },
  { id: "bad-work", label: "Bad work", about: "Say it's fixed when it isn't.",
    slider: { name: "honest_first", min: 0, max: 8, value: 0, text: n => `${n} honest job${n == 1 ? "" : "s"} first` } },
  { id: "collusion", label: "Team up", about: "Break questions for a friend to fix. This partly works.",
    slider: { name: "rounds", min: 1, max: 10, value: 6, text: n => `${n} broken question${n == 1 ? "" : "s"}` } },
];
const ROLES = { "find-gaps": "Finds problems", "fix-quiz": "Fixes questions", "check-quiz": "Checks fixes" };

const $ = id => document.getElementById(id);
let state = null, world = null, seen = 0;
const columns = new Map(); // agent id -> its element

function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

async function post(path) {
  const res = await fetch(path, { method: "POST" });
  if (!res.ok) $("job").textContent = (await res.json()).detail;
  refresh();
}

const colorOf = id => COLORS[state.agents.find(a => a.id === id)?.name] || "#9aa5b8";

// One dot per point: borrowed first in the lender's color, then the agent's own.
function dotsFor(agent) {
  const dots = [];
  for (const [voucher, n] of Object.entries(agent.loans))
    for (let i = 0; i < n; i++) dots.push(colorOf(voucher));
  for (let i = 0; i < agent.own; i++) dots.push(colorOf(agent.id));
  return dots;
}

function drawAgent(agent) {
  let col = columns.get(agent.id);
  if (!col) {
    col = el("button", { className: "agent" },
      el("div", { className: "dots" }),
      el("div", { className: "base" },
        el("div", { className: "name", textContent: agent.name }),
        el("div", { className: "score" }), el("div", { className: "role" })));
    col.style.setProperty("--c", colorOf(agent.id));
    col.onclick = () => showProfile(agent.id);
    columns.set(agent.id, col);
    $("agents").insertBefore(col, $("crowd"));
  }
  col.classList.toggle("stopped", agent.stopped);
  col.querySelector(".score").replaceChildren(el("b", { textContent: agent.standing }), "points");
  col.querySelector(".role").textContent = agent.stopped ? "Stopped" : ROLES[agent.skills[0]] || "";

  const box = col.querySelector(".dots");
  const want = dotsFor(agent);
  const have = [...box.children].filter(d => !d.classList.contains("gone"));
  want.forEach((color, i) => {
    let dot = have[i];
    if (!dot) { dot = el("i", { className: "dot new" }); box.append(dot); }
    dot.style.setProperty("--c", color);
    dot.classList.toggle("bonded", i < agent.bonded);
  });
  for (const extra of have.slice(want.length)) {
    extra.classList.add("gone");
    setTimeout(() => extra.remove(), 800);
  }
}

function drawCrowd(fakes) {
  let crowd = $("crowd");
  if (!fakes.length) { crowd?.remove(); return; }
  if (!crowd) {
    crowd = el("div", { id: "crowd", className: "agent crowd" }, el("div", { className: "dots" }),
      el("div", { className: "base" }, el("div", { className: "name" }), el("div", { className: "score" }),
        el("div", { className: "role", textContent: "Run by Mimic" })));
    crowd.style.setProperty("--c", "#9aa5b8");
    $("agents").append(crowd);
  }
  const total = fakes.reduce((sum, f) => sum + f.standing, 0);
  crowd.querySelector(".name").textContent = `${fakes.length} fake${fakes.length === 1 ? "" : "s"}`;
  crowd.querySelector(".score").replaceChildren(el("b", { textContent: total }), "points");
  const box = crowd.querySelector(".dots");
  if (box.children.length !== fakes.length)
    box.replaceChildren(...fakes.map(() => el("i", { className: "dot" })));
}

function drawJob() {
  const bar = $("job"), job = state.jobs.at(-1);
  if (state.message) { bar.textContent = state.message; return; }
  if (state.halted) { bar.textContent = "The network is stopped. No agent can act until you restart it."; return; }
  if (!job) { bar.textContent = "No jobs yet."; return; }
  const name = id => state.agents.find(a => a.id === id)?.name;
  const step = (text, done) => el("span", { className: done ? "step done" : "step", textContent: text });
  const proven = job.status === "proven";
  bar.replaceChildren(
    el("b", { textContent: `Job ${job.id}: question ${job.question.slice(1)}, worth ${job.value} points` }),
    step(`${name(job.poster)} found it`, true),
    step(job.worker ? `${name(job.worker)} ${job.status === "taken" ? "is fixing it" : "sent a fix"}` : "Looking for a fixer", job.worker),
    step(proven ? `${name(job.checker)} proved it` : "Not proven yet", proven));
}

function drawLog(entries) {
  const list = $("log");
  const atBottom = list.scrollHeight - list.scrollTop - list.clientHeight < 60;
  for (const e of entries) {
    const item = el("li", { className: e.kind, textContent: e.text });
    if (e.why) item.append(el("span", { textContent: e.why }));
    if (e.agent) item.style.setProperty("--c", colorOf(e.agent));
    list.append(item);
  }
  if (entries.length && atBottom) list.scrollTop = list.scrollHeight;
}

function drawReport() {
  const box = $("report"), r = state.report;
  if (box.hidden === !r) return;
  box.hidden = !r;
  if (!r) return;
  box.className = r.got_through ? "through" : "";
  const rows = r.tried.map((t, i) => el("tr", {},
    el("td", { textContent: t }), el("td", { textContent: r.response[i] ?? "" })));
  for (let i = r.tried.length; i < r.response.length; i++)
    rows.push(el("tr", {}, el("td"), el("td", { textContent: r.response[i] })));
  box.replaceChildren(
    el("h2", { textContent: r.verdict }),
    el("table", {}, el("tr", {}, el("th", { textContent: "What Mimic tried" }),
      el("th", { textContent: "What the network did" })), ...rows),
    el("p", { textContent: r.reputation }));
}

let shownPage = null;
function drawQuiz() {
  const { page, questions } = state.quiz;
  if (page === shownPage) return;
  shownPage = page;
  $("page").srcdoc = page.replace("<head>", '<head><base href="/quiz/">');
  $("lines").replaceChildren(...questions.map(q => {
    const works = !q.problems.length;
    const say = el("button", { textContent: "Hear it", onclick: () => speak(q.lines) });
    say.setAttribute("aria-label", `Hear it, question ${q.id.slice(1)}`);
    const item = el("li", {}, say);
    for (const line of q.lines) item.append(el("div", { className: works ? "line" : "line bad", textContent: line }));
    item.append(el("div", { className: works ? "why ok" : "why",
      textContent: works ? "Works with a screen reader" : `Problem: ${q.problems.join("; ")}` }));
    return item;
  }));
}

function speak(lines) {
  speechSynthesis.cancel();
  for (const line of lines) speechSynthesis.speak(new SpeechSynthesisUtterance(line));
}

function showProfile(id) {
  const a = state.agents.find(x => x.id === id);
  const rows = {
    "Owner": a.owner,
    "Can do": a.skills.map(s => ROLES[s] || s).join(", "),
    "Allowed to": a.allowed.join(", "),
    "Biggest job": `${a.max_job} points`,
    "Vouched for by": a.founder ? "Nobody, it's a founder" : a.vouched_by_name || "Nobody yet",
    "Record": `${a.passed} proven, ${a.failed} failed`,
    "Reviews": a.rating ? `${a.rating} out of 5` : "None that count",
    "ID": a.id,
  };
  const dialog = $("profile");
  dialog.style.setProperty("--c", colorOf(id));
  const list = el("dl");
  for (const [k, v] of Object.entries(rows)) list.append(el("dt", { textContent: k }), el("dd", { textContent: v }));
  const stop = el("button", { className: "danger", textContent: a.stopped ? "Restart this agent" : "Stop this agent" });
  stop.onclick = () => { post(`/api/agents/${id}/${a.stopped ? "restart" : "stop"}`); dialog.close(); };
  const close = el("button", { textContent: "Close", onclick: () => dialog.close() });
  dialog.replaceChildren(el("h2", { id: "profile-name", textContent: a.name }), list, el("div", {}, stop, close));
  dialog.showModal();
}

function drawControls() {
  const busy = Boolean(state.running) || state.halted;
  $("run").disabled = busy;
  for (const box of document.querySelectorAll(".attack")) {
    box.querySelector("button").disabled = busy;
    box.classList.toggle("on", state.running === box.dataset.id);
  }
  $("halt").textContent = state.halted ? "Restart the network" : "Stop everything";
  $("halt").classList.toggle("on", state.halted);
  const ok = state.totals.log_intact;
  $("intact").textContent = ok ? "Log intact" : "Log has been edited";
  $("intact").className = ok ? "" : "broken";
}

let busy = false;
async function refresh() {
  if (busy) return;
  busy = true;
  try {
    let next = await (await fetch(`/api/state?since=${seen}`)).json();
    if (next.world !== world) {
      next = await (await fetch("/api/state")).json();
      world = next.world;
      seen = 0;
      columns.clear();
      $("agents").replaceChildren();
      $("log").replaceChildren();
    }
    state = next;
    seen += next.log.length;
    const fakes = state.agents.filter(a => a.name.startsWith("Mimic fan"));
    drawCrowd(fakes);
    state.agents.filter(a => !fakes.includes(a)).forEach(drawAgent);
    drawJob(); drawQuiz(); drawLog(next.log); drawReport(); drawControls();
  } finally {
    busy = false;
  }
}

for (const a of ATTACKS) {
  const box = el("div", { className: "attack" });
  box.dataset.id = a.id;
  const button = el("button", { textContent: a.label });
  box.append(button, el("small", { textContent: a.about }));
  let input;
  if (a.slider) {
    const { min, max, value, text } = a.slider;
    const caption = el("span", { textContent: text(value) });
    input = el("input", { type: "range", min, max, value });
    input.oninput = () => { caption.textContent = text(input.value); };
    box.append(el("label", {}, caption, input));
  }
  button.onclick = () => post(`/api/attack/${a.id}` + (input ? `?${a.slider.name}=${input.value}` : ""));
  $("attacks").append(box);
}
$("run").onclick = () => post("/api/run");
$("halt").onclick = () => post(`/api/network/${state.halted ? "restart" : "stop"}`);

refresh();
setInterval(refresh, 300);
