const $ = (s, el = document) => el.querySelector(s);
const flow = $("#flow"), landing = $("#landing");
const KEYS = ["hb", "mcv", "mch", "rdw", "ferritin", "tsh"];
const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
let lang = "en", meta = null;
const MORE = {}; // languages loaded from lang/*.json
const known = l => Object.hasOwn(LANGS, l) ? l : null;
try { lang = known(localStorage.getItem("lang")) || known((navigator.language || "").slice(0, 2)) || "en"; } catch {}
let S = fresh(); // everything the visitor enters lives here, in this tab only

function fresh() { return { step: "home", q: 0, typed: false, male: false, age: "", rows: {}, old: null, sample: "", quiz: {}, result: null, unit: {}, lb: false }; }
const pick = (p, l = lang) => l === "hi" ? p[1] : MORE[l]?.[p[0]] ?? p[0];
const T = (k, v = {}) => pick(TEXT[k]).replace(/\{(\w+)\}/g, (_, n) => v[n]);
const esc = s => String(s).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const num = v => { const n = parseFloat(String(v).replace(",", ".")); return Number.isFinite(n) ? n : null; };

// ---- units. S.rows always holds the standard unit (the first one); only what she sees and types is converted.
const CONV = {
  hb: { "g/dL": 1, "g/L": 10, "mmol/L": .6206 }, mcv: { fL: 1 }, mch: { pg: 1, fmol: .06206 }, rdw: { "%": 1 },
  ferritin: { "ng/mL": 1, "µg/L": 1, "pmol/L": 2.247 }, tsh: { "µIU/mL": 1, "mIU/L": 1 },
};
const UNIT = Object.fromEntries(KEYS.map(k => [k, Object.keys(CONV[k])[0]]));
const unitOf = k => S.unit[k] || UNIT[k];
const round = (v, d) => +v.toFixed(d);
function shown(k, v, u = unitOf(k)) { const f = CONV[k][u]; return v == null || f === 1 ? v : round(v * f, f < 1 ? 2 : 1); }
function standard(k, v, u = unitOf(k)) { const f = CONV[k][u]; return v == null || f === 1 ? v : round(v / f, 2); }
const fits = (k, v) => { const [a, b] = meta?.limits[k] || [0, 9999]; return v >= a && v <= b; };
// "12.4 g/dL", and "(124 g/L)" after it when her report uses another unit
const also = k => CONV[k][unitOf(k)] === 1 ? "" : ` (${shown(k, S.rows[k].value)} ${unitOf(k)})`;

// ---- range bar: the lab's range fills the middle 60%, the dot is her value
function spot(v, low, high) { return Math.max(3, Math.min(97, 20 + 60 * (v - low) / (high - low))); }
function bar(key, row, place) {
  const [low, high] = row.low != null && row.high != null ? [row.low, row.high] : row.low == null && row.high == null && meta?.usual[key] || [];
  if (low == null) return "";
  return `<span class="bar ${place || ""}" style="--at:${spot(row.value, low, high)}%"><i></i><b></b></span>`;
}

// ---- landing
const EXAMPLE = { hb: [12.4, 12, 15], mcv: [82, 80, 100], mch: [27.2, 27, 32], rdw: [14.3, 11.5, 14.5] };

function paintLanding() {
  $("#slip").innerHTML = Object.entries(EXAMPLE).map(([k, [value, low, high]]) =>
    `<div class="slip-row"><span>${pick(NAMES[k])}</span><strong>${value.toFixed(1)} <small>${UNIT[k]}</small></strong>${bar(k, { value, low, high })}</div>`).join("");
  $("#decides").innerHTML = DECIDES.map(([a, b]) => `<div><dt>${pick(a)}</dt><dd>${pick(b)}</dd></div>`).join("");
  const a = accuracy();
  $("#accuracy").hidden = !a;
  if (a) {
    $("#accBig").textContent = T("accBig", a);
    $("#accMore").textContent = T("accMore", a);
    $("#dots").innerHTML = Array.from({ length: 100 }, (_, i) => `<i class="${i < a.c ? "on" : ""}" style="--i:${i}"></i>`).join("");
  }
}
function accuracy() {
  const m = meta?.accuracy?.normal_hb;
  if (!m) return null;
  const c = Math.round(100 * m.caught / m.low_iron);
  return { c, m: 100 - c, f: Math.round(100 * m.false_alarms / (m.women - m.low_iron)), n: m.women.toLocaleString("en-IN"), a: m.auc.toFixed(2) };
}

// Scroll story: progress 0 to 1 while the panel is pinned. CSS does the rest.
const story = $("#story");
function scrub() {
  if (landing.hidden) return;
  const r = story.getBoundingClientRect(), span = r.height - innerHeight;
  const p = calm ? 1 : Math.max(0, Math.min(1, -r.top / span));
  story.style.setProperty("--p", p.toFixed(3));
  story.dataset.beat = p < .34 ? 1 : p < .7 ? 2 : 3;
}
addEventListener("scroll", () => requestAnimationFrame(scrub), { passive: true });
addEventListener("resize", scrub);
const seen = new IntersectionObserver(es => es.forEach(e => e.isIntersecting && e.target.classList.add("seen")), { threshold: .25 });
document.querySelectorAll(".block").forEach(b => seen.observe(b));

// ---- adding a report: button, camera, drag, paste or example
const drop = $("#drop");
let job = 0; // goes up on every new file or cancel, so a late answer is ignored
function fail(code) {
  const el = $("#error");
  el.dataset.code = code;
  el.textContent = T(TEXT["e_" + code] ? "e_" + code : "e_net");
  el.hidden = false;
}
document.querySelectorAll("[data-file]").forEach(i => i.addEventListener("change", () => {
  const f = i.files[0];
  i.value = "";
  if (f) readReport(f);
}));
const chatting = () => $("#chat").open;
let drags = 0;
const hasFile = e => [...e.dataTransfer?.types || []].includes("Files");
addEventListener("dragenter", e => { if (hasFile(e) && ++drags) { document.body.classList.add("dragging"); } });
addEventListener("dragleave", e => { if (hasFile(e) && --drags <= 0) { drags = 0; document.body.classList.remove("dragging"); } });
addEventListener("dragover", e => { if (hasFile(e)) e.preventDefault(); });
addEventListener("drop", e => {
  if (!hasFile(e)) return;
  e.preventDefault(); // never let the browser leave the page to open the file
  drags = 0;
  document.body.classList.remove("dragging");
  take(e.dataTransfer.files[0]);
});
addEventListener("paste", e => { const f = e.clipboardData?.files[0]; if (f) { e.preventDefault(); take(f); } });
function take(f) {
  if (!f) return;
  if (chatting()) chatFile(f); else if (S.step === "home") readReport(f);
}
document.querySelectorAll("[data-sample]").forEach(b => b.addEventListener("click", async () => {
  const mine = ++job;
  try {
    const r = await fetch(`samples/${b.dataset.sample}.pdf`);
    if (!r.ok) throw 0;
    const blob = await r.blob();
    if (mine === job) readReport(new File([blob], b.textContent, { type: "application/pdf" }), b.dataset.sample);
  } catch { fail("net"); }
}));
$("#cancel").addEventListener("click", () => { job++; idle(); });
$("#typeIn").addEventListener("click", () => { job++; idle(); S = fresh(); S.typed = true; go("confirm"); });

function stage(n, v) { const el = $("#stage"); el.dataset.n = n; el.textContent = T("stage" + n, v); }
function idle() {
  const img = $("#peek img");
  if (img) URL.revokeObjectURL(img.src);
  $("#peek").replaceChildren();
  $("#busy").hidden = true;
  drop.classList.remove("reading", "done");
}
async function shrink(file) { // phone photos are often over the upload limit
  if (!file.type.startsWith("image/")) return file;
  try {
    const img = await createImageBitmap(file, { imageOrientation: "from-image" });
    const k = Math.min(1, 2000 / Math.max(img.width, img.height));
    const c = Object.assign(document.createElement("canvas"), { width: img.width * k, height: img.height * k });
    c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
    return await new Promise(ok => c.toBlob(b => ok(b || file), "image/jpeg", .88));
  } catch { return file; }
}
const LIMIT = 4 * 1024 * 1024; // the server takes no more than this
async function post(path, body, headers) {
  const r = await fetch(path, { method: "POST", body, headers });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw r.status === 413 ? "big" : typeof d.detail === "string" ? d.detail : "net";
  return d;
}
function send(blob) {
  const body = new FormData();
  body.append("file", blob, "report");
  return post("api/report", body);
}
async function readFile(file, sending = () => {}) {
  if (file.size > LIMIT && await file.slice(0, 1024).text().then(t => t.includes("%PDF"))) return sending(), readBigPdf(file);
  const small = await shrink(file);
  sending();
  return send(small);
}
// Real lab PDFs are often 5 to 10 MB of logos. Read those here and send only the text.
async function readBigPdf(file) {
  if (file.size > 40 * 1024 * 1024) throw "big";
  const lib = await import("./pdfjs/pdf.min.mjs");
  lib.GlobalWorkerOptions.workerSrc = "pdfjs/pdf.worker.min.mjs";
  let doc;
  try { doc = await lib.getDocument({ data: await file.arrayBuffer(), isEvalSupported: false }).promise; }
  catch (e) { throw e?.name === "PasswordException" ? "locked" : "broken"; }
  let text = "";
  for (let p = 1; p <= Math.min(doc.numPages, 25); p++) {
    const rows = [];
    for (const i of (await (await doc.getPage(p)).getTextContent()).items) {
      if (!i.str?.trim()) continue;
      const y = i.transform[5], row = rows.find(r => Math.abs(r.y - y) < 3);
      row ? row.w.push([i.transform[4], i.str]) : rows.push({ y, w: [[i.transform[4], i.str]] });
    }
    text += rows.sort((a, b) => b.y - a.y).map(r => r.w.sort((a, b) => a[0] - b[0]).map(w => w[1]).join(" ")).join("\n") + "\n";
  }
  if (text.trim().length > 40) return post("api/text", JSON.stringify({ text: text.slice(0, 300000) }), { "Content-Type": "application/json" });
  for (let p = 1; p <= Math.min(doc.numPages, 3); p++) { // a scan: send its pages as photos
    const page = await doc.getPage(p), v = page.getViewport({ scale: 1 }), viewport = page.getViewport({ scale: 1800 / Math.max(v.width, v.height) });
    const c = Object.assign(document.createElement("canvas"), { width: viewport.width, height: viewport.height });
    await page.render({ canvas: c, viewport }).promise;
    try { return await send(await new Promise(ok => c.toBlob(ok, "image/jpeg", .88))); } catch (e) { if (e !== "empty") throw e; }
  }
  throw "empty";
}
async function readReport(file, sample = "") {
  const mine = ++job;
  idle();
  $("#error").hidden = true;
  drop.classList.add("reading");
  $("#busy").hidden = false;
  $("#peekName").textContent = file.name;
  if (file.type.startsWith("image/")) $("#peek").append(Object.assign(new Image(), { src: URL.createObjectURL(file), alt: "" }));
  stage(1);
  try {
    const d = await readFile(file, () => { if (mine === job) stage(2); });
    if (mine !== job) return;
    stage(3, { n: Object.keys(d.values).length });
    drop.classList.add("done");
    await new Promise(ok => setTimeout(ok, 700)); // long enough to see that it worked
    if (mine !== job) return;
    S = fresh();
    fill(d);
    S.sample = sample;
    go("confirm");
  } catch (e) { if (mine === job) fail(typeof e === "string" ? e : "net"); } finally { if (mine === job) idle(); }
}
function fill(d) {
  Object.assign(S, { age: d.age ?? "", male: d.male, rows: d.values });
  for (const k in d.values) if (d.values[k].unit in CONV[k]) S.unit[k] = d.values[k].unit; // show the numbers as her report prints them
}

// ---- moving between steps. The phone's back button works too.
function go(step, q = 0) {
  history.pushState({ step, q }, "");
  show(step, q);
}
function show(step, q = 0) {
  hush();
  const paint = () => {
    S.step = step; S.q = q;
    render();
    scrollTo(0, 0);
  };
  if (document.startViewTransition && !calm) document.startViewTransition(paint); else paint();
}
addEventListener("popstate", e => {
  const s = e.state;
  if (!s || s.step === "home" || !S.age && !S.typed) show("home"); else show(s.step, s.q);
});
history.replaceState({ step: "home" }, "");
$("#home").addEventListener("click", e => { e.preventDefault(); if (S.step !== "home") go("home"); else scrollTo({ top: 0, behavior: "smooth" }); });

function render() {
  document.documentElement.lang = lang;
  document.querySelectorAll("[data-t]").forEach(el => { el.textContent = T(el.dataset.t); });
  document.querySelectorAll("[data-label]").forEach(el => { const l = T(el.dataset.label); el.setAttribute("aria-label", l); if (el.matches("textarea")) el.placeholder = l; });
  $("#lang").value = lang;
  if (!$("#error").hidden) fail($("#error").dataset.code);
  const home = S.step === "home";
  landing.hidden = !home;
  flow.hidden = home;
  document.body.dataset.step = S.step;
  if (home) { paintLanding(); scrub(); return; }
  ({ confirm: viewConfirm, quiz: viewQuiz, results: viewResults })[S.step]();
  $("h1", flow)?.focus({ preventScroll: true });
}
$("#lang").innerHTML = Object.entries(LANGS).map(([k, n]) => `<option value="${k}" lang="${k}">${n}</option>`).join("");
$("#lang").addEventListener("change", e => setLang(e.target.value));
async function setLang(l) {
  if (l !== "en" && l !== "hi" && !MORE[l]) {
    try { const r = await fetch(`lang/${l}.json`); if (!r.ok) throw 0; MORE[l] = await r.json(); }
    catch { l = MORE[lang] || lang === "hi" ? lang : "en"; }
  }
  if (S.step === "confirm" && $("#numbers")) keepInputs();
  hush();
  lang = l;
  try { localStorage.setItem("lang", lang); } catch {}
  render();
  dispatchEvent(new Event("langchange"));
}

// ---- step 1: confirm the numbers
function viewConfirm() {
  const field = (k, part, val, label) =>
    `<input inputmode="decimal" autocomplete="off" data-k="${k}" data-part="${part}" value="${esc(shown(k, val) ?? "")}" aria-label="${esc(label)}">`;
  flow.innerHTML = `<section class="sheet confirm">
    <h1 tabindex="-1">${T(S.typed ? "typeTitle" : "confirmTitle")}</h1>
    <p class="lead">${T("confirmLead")} ${T("unitTip")}</p>
    ${S.male ? `<p class="callout warn">${T("male")}</p>` : ""}
    <div class="older">${S.old ? `<p>${T("olderOn")} <button type="button" class="link" id="oldOff">${T("olderOff")}</button></p>`
      : `<label class="link">${T("olderAsk")}<input type="file" id="oldFile" accept="application/pdf,image/jpeg,image/png,image/webp"></label>
         ${S.sample === "hidden-low-iron" ? `<button type="button" class="link" id="oldSample">${T("olderSample")}</button>` : ""}`}<p class="msg" id="m-old" role="alert"></p></div>
    <form id="numbers" novalidate>
      <div class="row age"><label for="age"><strong>${T("age")}</strong></label>
        <span class="val"><input id="age" inputmode="numeric" autocomplete="off" value="${esc(S.age)}"><small>${T("years")}</small></span><p class="msg" id="m-age" role="alert"></p></div>
      ${KEYS.map(k => { const r = S.rows[k] || {}, n = pick(NAMES[k]); return `<div class="row${r.value == null ? " empty" : ""}" id="r-${k}">
        <div><strong>${n}</strong><small>${pick(HINTS[k])}</small></div>
        <span class="val">${field(k, "value", r.value, T("valueOf", { n }))}${unitPicker(k, n)}</span>
        <span class="rng"><small>${T("labRange")}</small>${field(k, "low", r.low, T("lowOf", { n }))}<small>–</small>${field(k, "high", r.high, T("highOf", { n }))}${S.old ? `<span class="was"><small>${T("older")}</small>${field(k, "old", S.old[k]?.value, T("olderOf", { n }))}</span>` : ""}</span>
        <p class="msg" id="m-${k}" role="alert"></p></div>`; }).join("")}
      <p class="msg" id="m-all" role="alert"></p>
      <div class="acts"><button class="btn" type="submit">${T("confirmGo")}<kbd>↵</kbd></button><button class="btn ghost" type="button" id="back">${T("back")}</button></div>
    </form></section>`;
  flow.querySelectorAll("[data-unit]").forEach(s => { s.onchange = () => setUnit(s.dataset.unit, s.value); });
  const addOld = async get => {
    keepInputs();
    const box = $(".older"), step = S;
    if (box.classList.contains("busy")) return;
    box.classList.add("busy");
    $("#m-old").textContent = T("reading");
    try {
      const d = await readFile(await get());
      if (S !== step || S.step !== "confirm") return; // she moved on while it was reading
      keepInputs();
      S.old = d.values;
      render();
    } catch (e) { if ($("#m-old")) { $("#m-old").textContent = T(TEXT["e_" + e] ? "e_" + e : "e_net"); box.classList.remove("busy"); } }
  };
  if (S.old) $("#oldOff").onclick = () => { keepInputs(); S.old = null; render(); };
  else $("#oldFile").onchange = e => { const f = e.target.files[0]; if (f) addOld(() => f); };
  if ($("#oldSample")) $("#oldSample").onclick = () => addOld(() => fetch("samples/hidden-low-iron-older.pdf").then(r => { if (!r.ok) throw "net"; return r.blob(); }));
  $("#back").onclick = () => history.back();
  $("#numbers").oninput = e => { if (e.target.matches("select")) return; const row = e.target.closest(".row"); $(".msg", row).textContent = ""; if (e.target.dataset.part === "value") row.classList.toggle("empty", !e.target.value); };
  $("#numbers").onsubmit = e => { e.preventDefault(); if (checkInputs()) meta && S.rows.hb?.value < meta.hb_urgent ? finish() : go("quiz", 0); };
}
function unitPicker(k, n) {
  const list = Object.keys(CONV[k]);
  return list.length === 1 ? `<small>${list[0]}</small>`
    : `<select class="unit" data-unit="${k}" aria-label="${esc(T("unitOf", { n }))}">${list.map(u => `<option${u === unitOf(k) ? " selected" : ""}>${u}</option>`).join("")}</select>`;
}
const cell = (k, part) => $(`[data-k=${k}][data-part=${part}]`, flow);
function setUnit(k, to) {
  const from = unitOf(k), typed = p => num(cell(k, p)?.value ?? "");
  // If the number only makes sense in the new unit, she typed it as printed: keep it. Otherwise convert it.
  const keep = v => v != null && !fits(k, standard(k, v, from)) && fits(k, standard(k, v, to));
  for (const p of ["value", "low", "high", "old"]) { // each box on its own: a new number may sit beside a range that is already right
    const v = typed(p);
    if (v != null && !keep(v)) cell(k, p).value = shown(k, standard(k, v, from), to);
  }
  S.unit[k] = to;
  $(`[data-unit=${k}]`).value = to;
  $("#m-" + k).textContent = "";
}
function keepInputs() {
  S.age = $("#age").value;
  S.rows = {};
  if (S.old) S.old = {};
  flow.querySelectorAll("[data-k]").forEach(i => {
    if (!i.value.trim()) return;
    const v = standard(i.dataset.k, num(i.value));
    if (i.dataset.part === "old") S.old[i.dataset.k] = { value: v };
    else (S.rows[i.dataset.k] ??= {})[i.dataset.part] = v;
  });
}
function checkInputs() {
  keepInputs();
  flow.querySelectorAll(".msg").forEach(m => { m.textContent = ""; });
  let first = null;
  const bad = (id, text, input) => { $("#m-" + id).textContent = text; first ??= input; };
  const age = num(S.age);
  if (!age || age > 110) bad("age", T("needAge"), $("#age"));
  else if (age < 18) bad("age", T("adult"), $("#age"));
  S.age = age ? Math.floor(age) : "";
  for (const k of KEYS) {
    const r = S.rows[k], input = cell(k, "value"), u = unitOf(k), [a, b] = meta?.limits[k] || [0, 9999], was = S.old?.[k];
    const odd = T("odd", { a: shown(k, a), b: shown(k, b), u });
    if (was && !fits(k, was.value ?? NaN)) bad(k, odd, cell(k, "old"));
    if (!r) continue;
    if (r.value == null) { if (input.value.trim()) bad(k, odd, input); else delete S.rows[k]; continue; }
    if (!fits(k, r.value)) {
      bad(k, odd, input);
      const better = Object.keys(CONV[k]).find(x => CONV[k][x] !== CONV[k][u] && fits(k, standard(k, num(input.value), x)));
      if (better) {
        const fix = Object.assign(document.createElement("button"), { type: "button", className: "link", textContent: T("unitFix", { u: better }) });
        fix.onclick = () => { setUnit(k, better); input.focus(); };
        $("#m-" + k).replaceChildren(fix);
      }
    } else if (r.low != null && r.high != null && r.low >= r.high) bad(k, T("rangeBad"), cell(k, "low"));
    else if (r.high != null && !fits(k, r.high)) bad(k, odd, cell(k, "high")); // a range left in another unit
  }
  if (!first && !Object.keys(S.rows).length) bad("all", T("needOne"), $("[data-k=hb]"));
  first?.focus();
  return !first;
}

// ---- step 2: one question at a time
const QUIZ = [
  { k: "urgent", o: ["yes", "no"] },
  { k: "pregnant", o: ["yes", "no", "maybe"] },
  { k: "periods", o: ["yes", "stopped", "other"], own: true },
  { k: "heavy", o: ["yes", "no"], if: z => z.periods === "yes" },
  { k: "irregular", o: ["yes", "no"], if: z => z.periods === "yes" },
  { k: "hair", o: ["yes", "no"], if: z => z.periods === "yes" && z.irregular === "yes" },
  { k: "tired", o: ["yes", "no"] },
  { k: "protein", o: ["often", "daily", "rarely"], own: true },
  { k: "weight", if: z => z.periods === "stopped" },
];
const asked = () => QUIZ.filter(q => !q.if || q.if(S.quiz));
function viewQuiz() {
  const list = asked(), i = Math.min(S.q, list.length - 1), q = list[i];
  const hint = TEXT["h_" + q.k] ? `<p class="lead">${T("h_" + q.k)}</p>` : "";
  flow.innerHTML = `<section class="sheet quiz">
    <div class="prog"><button type="button" id="back" aria-label="${T("back")}">←</button>
      <div class="rail" role="progressbar" aria-label="${T("progress")}" aria-valuemin="0" aria-valuemax="${list.length}" aria-valuenow="${i}"><i style="--w:${100 * (i + .35) / list.length}%"></i></div></div>
    <div class="q"><h1 tabindex="-1" id="qh">${T("q_" + q.k)}</h1>${hint}</div>
    ${q.o ? `<div class="opts" role="group" aria-labelledby="qh">${q.o.map((o, n) =>
      `<button type="button" class="opt" data-o="${o}" aria-pressed="${S.quiz[q.k] === o}"><kbd>${n + 1}</kbd>${T(q.own ? `${q.k}_${o}` : o)}</button>`).join("")}</div>`
    : `<form id="wf" class="opts" novalidate><span class="val big"><input id="weight" inputmode="decimal" autocomplete="off" aria-labelledby="qh" value="${esc(S.quiz.weight == null ? "" : S.lb ? round(S.quiz.weight / KG, 1) : S.quiz.weight)}"><select class="unit" id="wu" aria-label="${esc(T("unitOf", { n: T("q_weight") }))}"><option>kg</option><option${S.lb ? " selected" : ""}>lb</option></select></span>
       <p class="msg" role="alert"></p><button class="btn">${T("next")}</button></form>`}
  </section>`;
  $("#back").onclick = () => history.back();
  flow.querySelectorAll(".opt").forEach(b => { b.onclick = () => answer(q.k, b.dataset.o, b); });
  if (q.o) return;
  $("#wu").onchange = e => {
    const v = num($("#weight").value);
    S.lb = e.target.value === "lb";
    if (v) $("#weight").value = round(S.lb ? v / KG : v * KG, 1);
  };
  $("#wf").onsubmit = e => {
    e.preventDefault();
    const v = num($("#weight").value), w = v && S.lb ? round(v * KG, 1) : v;
    if (!w || w < 25 || w > 250) {
      $(".msg", flow).textContent = T("weightBad", S.lb ? { a: 56, b: 551, u: "lb" } : { a: 25, b: 250, u: "kg" });
      return $("#weight").focus();
    }
    answer(q.k, w);
  };
}
const KG = .45359; // one pound
let busy = false;
function answer(k, v, button) {
  if (busy) return;
  busy = true;
  S.quiz[k] = v;
  const at = S.q;
  if (button) {
    flow.querySelectorAll(".opt").forEach(b => b.setAttribute("aria-pressed", b === button));
    button.classList.add("hit");
  }
  setTimeout(() => {
    busy = false;
    const stop = k === "urgent" && v === "yes" || k === "pregnant" && v !== "no";
    const last = asked().findIndex(q => q.k === k) + 1 >= asked().length;
    stop || last ? finish() : go("quiz", at + 1);
  }, button && !calm ? 260 : 0);
}
addEventListener("keydown", e => {
  if (S.step !== "quiz" || e.metaKey || e.ctrlKey || e.altKey || chatting() || e.target.matches("input, select")) return;
  const b = flow.querySelectorAll(".opt")[+e.key - 1];
  if (b) b.click();
});

// ---- step 3: results and doctor sheet
let finishing = false;
async function finish() {
  if (finishing) return;
  finishing = true;
  // Only send answers to questions that still apply, in case she went back and changed one.
  const quiz = Object.fromEntries(asked().filter(q => S.quiz[q.k] != null).map(q => [q.k, S.quiz[q.k]]));
  try {
    const d = await post("api/check", JSON.stringify({ age: S.age, values: S.rows, previous: S.old || {}, quiz }), { "Content-Type": "application/json" });
    S.result = { ...d, quiz };
    go("results");
  } catch {
    let m = $(".sheet > .net", flow);
    if (!m) { m = Object.assign(document.createElement("p"), { className: "msg net" }); m.setAttribute("role", "alert"); $(".sheet", flow).append(m); }
    m.textContent = T("e_net");
  } finally { finishing = false; }
}
const was = k => S.old?.[k] && S.rows[k] ? S.old[k].value : null;
// Bars grow from the middle: right points to low iron, left points away.
function drivers(list) {
  const top = Math.max(.4, ...list.map(d => Math.abs(d.push)));
  return `<details><summary>${T("looked")}</summary><p class="quiet">${T("lookedNote")}</p>
    <div class="drv"><div class="drv-h" aria-hidden="true"><span></span><span>← ${T("away")}</span><span>${T("toward")} →</span></div>
    ${list.map(d => { const w = Math.abs(d.push) / top * 50, small = Math.abs(d.push) < .05, say = T(small ? "little" : d.push > 0 ? "toward" : "away");
      return `<div class="drv-r"><span>${pick(DRIVERS[d.id])}</span><span class="drv-b" role="img" aria-label="${say}" title="${say}"><i class="${d.push > 0 ? "to" : "off"}" style="width:${Math.max(w, .8)}%"></i></span></div>`; }).join("")}</div></details>`;
}
// Reads the page aloud with a voice installed on her own device, so no health text is sent anywhere.
const voice = () => window.speechSynthesis?.getVoices().filter(v => v.localService && v.lang.toLowerCase().startsWith(lang)).sort((a, b) => /in$/i.test(b.lang) - /in$/i.test(a.lang))[0];
let turn = 0;
function hush() { turn++; window.speechSynthesis?.cancel(); const b = $("#listen"); if (b) b.textContent = T("listen"); }
function listen() {
  const b = $("#listen");
  if (speechSynthesis.speaking) return hush();
  hush();
  const mine = turn, parts = [$("h1", flow).textContent, ...S.result.findings.flatMap(f => [f.title[lang], f.why[lang], f.ask ? `${T("askDoctor")}. ${f.ask[lang]}` : ""])].filter(Boolean);
  b.textContent = T("stop");
  parts.forEach((p, i) => { // short pieces: Chrome cuts long ones off
    const u = Object.assign(new SpeechSynthesisUtterance(p), { voice: voice(), lang: lang + "-IN", rate: .95 });
    u.onerror = () => { if (mine === turn) hush(); };
    if (i === parts.length - 1) u.onend = () => { if (mine === turn) hush(); };
    speechSynthesis.speak(u);
  });
}
window.speechSynthesis?.addEventListener?.("voiceschanged", () => { const b = $("#listen"); if (b) b.hidden = !voice(); });
addEventListener("pagehide", () => window.speechSynthesis?.cancel());
function rangeText(k, r) {
  const u = meta?.usual[k];
  return r.low != null && r.high != null ? `${r.low} – ${r.high}` : r.high != null ? `< ${r.high}` : r.low != null ? `> ${r.low}` : u ? `${u[0]} – ${u[1]} <small>${T("usual")}</small>` : `<small>${T("noRange")}</small>`;
}
function viewResults() {
  if (!S.result) return show("home");
  const { findings: F, places, quiz } = S.result;
  const urgent = F.filter(f => f.level === "urgent"), ask = F.filter(f => f.level === "ask"), rest = F.filter(f => f.level === "clear" || f.level === "skipped");
  const title = urgent.length ? T("resUrgent") : ask.length === 1 ? T("resAsk1") : ask.length ? T("resAsk", { n: ask.length }) : T("resClear");
  const a = accuracy();
  const card = (f, i) => `<article class="note ${f.level}" style="--i:${i}">
      <h2>${esc(f.title[lang])}</h2>
      ${f.level === "urgent" ? `<p>${esc(f.why[lang])}</p><a class="btn alarm" href="tel:112">${T("call")}</a>` : ""}
      ${f.ask ? `<div class="askbox"><small>${T("askDoctor")}</small><p>“${esc(f.ask[lang])}”</p></div>` : ""}
      ${f.level === "urgent" ? "" : `<details${i === 0 ? " open" : ""}><summary>${T("whyT")}</summary><p>${esc(f.why[lang])}</p>${f.more ? `<p class="quiet">${esc(f.more[lang])}</p>` : ""}</details>`}
      ${f.drivers ? drivers(f.drivers) : ""}
      ${f.id === "iron" && a ? `<details><summary>${T("sure")}</summary><p>${T("accBig", a)} ${T("accMore", a)}</p><p class="quiet">${T("accNote")}</p></details>` : ""}
    </article>`;
  flow.innerHTML = `<section class="page">
    <h1 tabindex="-1">${title}</h1>
    <button class="btn ghost say" id="listen" ${voice() ? "" : "hidden"}>${T("listen")}</button>
    ${urgent.length ? "" : `<p class="lead">${T(ask.length ? "resLead" : "clearLead")}</p>`}
    ${[...urgent, ...ask].map(card).join("")}
    <h3>${T("yourValues")}</h3>
    <div class="props">${KEYS.filter(k => S.rows[k]).map(k => { const r = S.rows[k]; return `<div><span>${pick(NAMES[k])}</span><strong>${r.value} <small>${UNIT[k]}${also(k)}</small></strong><span class="r">${rangeText(k, r)}${was(k) != null ? ` · ${T("was", { v: was(k) })}` : ""}</span>${bar(k, r, places[k])}</div>`; }).join("")}</div>
    ${rest.length ? `<h3>${T("alsoLooked")}</h3>${rest.map(f => `<details class="line"><summary>${esc(f.title[lang])}</summary><p>${esc(f.why[lang])}</p>${f.id === "iron" && a && f.drivers ? `<p class="quiet">${T("accBig", a)}</p>` : ""}</details>${f.drivers ? drivers(f.drivers).replace("<details>", '<details class="line">') : ""}`).join("")}` : ""}
    <div class="sheet-head"><div><h3>${T("sheetT")}</h3><p class="quiet">${T("sheetLead")}</p></div>
      <div class="acts"><button class="btn" id="print">${T("print")}</button></div></div>
    ${doctorSheet(F, quiz)}
    <div class="sheet-head send-on"><div><h3>${T("sendT")}</h3><p class="quiet">${T("sendLead")}</p></div>
      <div class="acts"><a class="btn wa" id="wa" target="_blank" rel="noopener noreferrer" href="https://wa.me/?text=${encodeURIComponent(summary(F))}">${T("whatsapp")}</a>
        <button class="btn ghost" id="copy">${T("copy")}</button>${navigator.share ? `<button class="btn ghost" id="share">${T("share")}</button>` : ""}</div></div>
    <p class="under"><button class="link" id="again">${T("again")}</button></p>
  </section>`;
  $("#listen").onclick = listen;
  $("#print").onclick = () => print();
  $("#again").onclick = () => { S = fresh(); go("home"); };
  $("#copy").onclick = async e => { if (await copyText(summary(F))) e.target.textContent = T("copied"); };
  if ($("#share")) $("#share").onclick = () => navigator.share({ title: "SeraTrace", text: summary(F) }).catch(() => {});
}
// Short on purpose: WhatsApp opens from a link, and links have a length limit.
function summary(F) {
  const range = r => r.low != null && r.high != null ? ` (${T("sumRange", { r: `${r.low}–${r.high}` })})` : "";
  const urgent = F.filter(f => f.level === "urgent"), ask = F.filter(f => f.ask);
  return [`*${T("sumT")}*`, T("sumAge", { a: S.age }),
    ...KEYS.filter(k => S.rows[k]).map(k => `${pick(NAMES[k])}: ${S.rows[k].value} ${UNIT[k]}${range(S.rows[k])}`),
    ...urgent.map(f => `\n*${f.title[lang]}*`),
    ...ask.length ? [`\n*${T("sumAsk")}*`, ...ask.map((f, i) => `${i + 1}. ${f.ask[lang]}`)] : [],
    `\n${T("sumFoot")}`].join("\n");
}
async function copyText(text) {
  try { await navigator.clipboard.writeText(text); return true; } catch {}
  const box = Object.assign(document.createElement("textarea"), { value: text }); // no clipboard access on plain http, such as a phone on the same Wi-Fi
  document.body.append(box);
  box.select();
  const ok = document.execCommand("copy");
  box.remove();
  return ok;
}
function doctorSheet(F, quiz) {
  const L = lang === "en" ? "hi" : lang; // English for the doctor, and her language beside it
  const mine = (text, wrap = x => x) => `<span lang="${L}">${wrap(esc(text))}</span>`;
  const two = (k, v = {}) => { const put = x => x.replace("{w}", v.w); return [put(SHEET[k][0]), put(pick(SHEET[k], L))]; };
  const said = ["pregnant_yes", "pregnant_maybe", "periods_stopped", "heavy_yes", "irregular_yes", "hair_yes", "tired_yes", "protein_rarely", "urgent_yes"]
    .filter(x => { const [k, v] = x.split("_"); return quiz[k] === v; }).map(x => two(x));
  if (quiz.weight) said.push(two("weight", { w: quiz.weight }));
  const qs = F.filter(f => f.ask);
  return `<section class="doc" id="doc" lang="en" aria-label="${T("sheetT")}">
    <header><div><b>${two("forDoctor")[0]}</b><b lang="${L}">${two("forDoctor")[1]}</b></div><span>${new Date().toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric" })}</span></header>
    <p class="who"><span>Name / ${mine(two("name")[1])}</span><i></i><span>Age / ${mine(two("age")[1])} <b>${S.age}</b></span></p>
    <table><thead><tr><th>Test</th><th>Result</th>${S.old ? "<th>Older report</th>" : ""}<th>Lab’s range</th></tr></thead><tbody>
      ${KEYS.filter(k => S.rows[k]).map(k => { const r = S.rows[k], p = S.result.places[k]; return `<tr><td>${NAMES[k][0]}</td><td><b>${r.value}</b> ${UNIT[k]}${p === "below" ? " ↓" : p === "above" ? " ↑" : ""}${also(k)}</td>${S.old ? `<td>${was(k) ?? "–"}</td>` : ""}<td>${r.low != null && r.high != null ? `${r.low} – ${r.high}` : r.high != null ? `< ${r.high}` : r.low != null ? `> ${r.low}` : "not printed"}</td></tr>`; }).join("")}
    </tbody></table>
    ${said.length ? `<p class="said"><b>She reports:</b> ${said.map(([en, own]) => `${en} ${mine(own, x => `(${x})`)}`).join(", ")}</p>` : ""}
    ${qs.length ? `<ol>${qs.map(f => `<li><p>${esc(f.ask.en)}</p><p lang="${L}">${esc(f.ask[L])}</p></li>`).join("")}</ol>` : F.map(f => `<p class="said"><b>${esc(f.title.en)}</b> ${mine(f.title[L], x => `/ ${x}`)}</p>`).join("")}
    <footer>Made with SeraTrace from numbers she confirmed. Suggested questions, not a diagnosis. ${mine(two("foot")[1])}</footer>
  </section>`;
}

setLang(lang);
fetch("api/meta").then(r => r.json()).then(m => {
  meta = m;
  $("#chatOpen").hidden = $("#privChat").hidden = !m.chat; // no key on the server, no chat button
  if (S.step === "home") paintLanding();
}).catch(() => {});
