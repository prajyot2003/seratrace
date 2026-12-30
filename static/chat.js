// The chat window. Messages live in this tab only. A file is read by our own server; only its numbers join the question.
const chatBox = $("#chat"), log = $("#log"), question = $("#question");
let C = { talk: [], add: null }, waiting = 0; // add: { label, age, values, quiz } sent along with each question
const quizNow = () => S.result?.quiz || {};

$("#chatOpen").onclick = () => { chatBox.showModal(); if (!log.children.length) startChat(); paintChat(); question.focus(); };
$("#chatClose").onclick = () => chatBox.close();
$("#chatNew").onclick = () => { C = { talk: [], add: null }; startChat(); question.focus(); };
chatBox.addEventListener("click", e => { if (e.target === chatBox) chatBox.close(); }); // the dimmed area outside
addEventListener("langchange", () => { if (log.children.length === 1) startChat(); paintChat(); });

function startChat() { waiting++; log.replaceChildren(); bubble("bot", T("chatHi")); paintChat(); }
function bubble(who, text) {
  const el = Object.assign(document.createElement("div"), { className: "msg-" + who, textContent: text, lang });
  log.append(el);
  log.scrollTop = log.scrollHeight;
  return el;
}
function paintChat() {
  const chip = (text, act) => { const b = Object.assign(document.createElement("button"), { type: "button", className: "chip", textContent: text }); b.onclick = act; return b; };
  $("#with").replaceChildren(...C.add ? [Object.assign(chip(`${C.add.mine ? T("mine") : C.add.label} ×`, () => { C.add = null; paintChat(); }), { ariaLabel: T("remove", { n: C.add.mine ? T("mine") : C.add.label }) })]
    : S.result ? [chip(`+ ${T("useMine")}`, () => { addMine(); paintChat(); })] : []);
  const ideas = C.talk.length ? [] : S.result ? ["s_mine", "s_ask", "s_ferritin"] : ["s_ferritin", "s_normal", "s_food"];
  $("#chips").replaceChildren(...ideas.map(k => chip(T(k), () => { if (k === "s_mine" || k === "s_ask") addMine(); say(T(k)); })));
}
function addMine() { if (!C.add && S.result) C.add = { mine: true, age: S.age, values: S.rows, quiz: quizNow() }; }

$("#ask").onsubmit = e => { e.preventDefault(); say(question.value.trim()); };
question.onkeydown = e => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); say(question.value.trim()); } };
question.oninput = () => { question.style.height = "auto"; question.style.height = question.scrollHeight + "px"; };

function busyBubble(text) { const el = bubble("bot", text); el.classList.add("wait"); chatBox.classList.add("busy"); return el; }
function settle(el) { el.remove(); chatBox.classList.remove("busy"); }

async function say(text) {
  if (!text || chatBox.classList.contains("busy")) return;
  const mine = ++waiting, talk = C.talk;
  question.value = ""; question.oninput();
  bubble("me", text);
  talk.push({ role: "user", content: text });
  paintChat();
  const dots = busyBubble(T("thinking")), a = C.add;
  try {
    const d = await post("api/chat", JSON.stringify({ lang, messages: talk.slice(-7), report: a && { age: a.age || null, values: a.values, quiz: a.quiz } }), { "Content-Type": "application/json" });
    settle(dots);
    if (mine !== waiting) return;
    if (d.notice) {
      const n = bubble("bot", d.notice);
      n.classList.add("notice");
      n.append(Object.assign(document.createElement("a"), { className: "btn alarm", href: "tel:112", textContent: T("call") }));
    }
    if (d.reply) bubble("bot", d.reply);
    talk.push({ role: "assistant", content: d.reply || d.notice });
  } catch (e) {
    settle(dots);
    if (mine !== waiting) return;
    talk.pop();
    question.value ||= text; // keep her words so she can try again
    bubble("bot", T(TEXT["c_" + e] ? "c_" + e : "e_net"));
  }
  log.scrollTop = log.scrollHeight;
}

$("#chatFile").onchange = e => { const f = e.target.files[0]; e.target.value = ""; if (f) chatFile(f); };
async function chatFile(file) {
  if (chatBox.classList.contains("busy")) return;
  const mine = ++waiting, me = bubble("me", file.name);
  if (file.type.startsWith("image/")) {
    const img = Object.assign(new Image(), { src: URL.createObjectURL(file), alt: "" });
    img.onload = () => { URL.revokeObjectURL(img.src); log.scrollTop = log.scrollHeight; };
    me.prepend(img);
  }
  const dots = busyBubble(T("reading"));
  try {
    const d = await readFile(file);
    settle(dots);
    if (mine !== waiting) return;
    C.add = { label: file.name, age: d.age >= 18 ? d.age : null, values: d.values, quiz: {} };
    const el = bubble("bot", T("fileRead")), list = document.createElement("ul");
    for (const k of KEYS.filter(k => d.values[k])) list.append(Object.assign(document.createElement("li"), { textContent: `${pick(NAMES[k])}: ${d.values[k].value} ${UNIT[k]}` }));
    const full = Object.assign(document.createElement("button"), { type: "button", className: "link", textContent: T("fileCheck") });
    full.onclick = () => { chatBox.close(); S = fresh(); fill(d); go("confirm"); };
    el.append(list, full);
    paintChat();
  } catch (e) {
    settle(dots);
    if (mine === waiting) bubble("bot", T(e === "empty" ? "c_empty" : TEXT["e_" + e] ? "e_" + e : "e_net"));
  }
  log.scrollTop = log.scrollHeight;
}
