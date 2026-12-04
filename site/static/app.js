/* MAAPAK web app. Live mode talks to the local server (/api/...); the static site (GitHub Pages) reads the
   same data from JSON files written by `python -m factory site`. */
"use strict";
const STATIC = !!window.MAAPAK_STATIC;
const HOSTED = STATIC && !!window.MAAPAK_HOSTED;   /* the static copy served by the public app: uploads are read live */
const LIVE_URL = window.MAAPAK_LIVE || "";          /* address of the public app, linked from the GitHub Pages copy */
const MAX_MB = HOSTED ? 9 : 22;                      /* largest photo the server takes */
const BASE = STATIC ? (window.MAAPAK_BASE || "../") : "/files/";
const COLORS = ["#e6e6e6", "#888888", "#3b82f6", "#f59e0b", "#a78bfa"];
const READER_COLOR = "#faff69";
const S = { o: null, sel: null, upload: null, reviewName: "", review: null, built: null };

const $ = (q, el = document) => el.querySelector(q);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const md = (s) => esc(s).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>").replace(/`(.+?)`/g, "<code>$1</code>");
const img = (p) => (p.startsWith("data:") || p.startsWith("img/") || p.startsWith("factory/")) ? p : BASE + p;
/* the header of a tab (the hero is only on the first tab) */
const phead = (eyebrow, title, text, side = "") => `<header class="phead reveal"><div><div class="eyebrow">${eyebrow}</div><h1>${title}</h1><p>${text}</p></div>${side ? `<div class="phead-side">${side}</div>` : ""}</header>`;
const num = (v, d = 3) => {
  if (v === null || v === undefined || v === "") return "–";
  const x = Number(v);
  if (!isFinite(x)) return String(v);
  return String(Number(x.toFixed(d)));
};
const pct = (k, n) => (n ? Math.round((100 * k) / n) : 0);
const SHORT = { read_value: "1 needle", dual_scale: "2 scales", peak_hold: "Peak", offset_scale: "Offset", safety_panel: "Panel" };
const named = (text) => {   /* model IDs in findings -> the names shown everywhere else */
  let out = text;
  (S.o ? [...S.o.models, ...S.o.pilot_models] : []).forEach((m) => {
    const id = m.id.split("/").pop();
    out = out.split("`" + id + "`").join("**" + m.name + "**").split("`" + m.id + "`").join("**" + m.name + "**");
  });
  return out;
};

const START_CMD = 'docker run -d --rm --name maapak-app -p 127.0.0.1:8090:8090 -e OPENROUTER_API_KEY -v "${PWD}:/app" maapak app';
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
function banner(html) { const b = $("#banner"); if (!html) { b.hidden = true; return; } b.innerHTML = html; b.hidden = false; }
function serverDown() {
  banner(`<strong>The MAAPAK server is not answering.</strong> The page works only while the app runs. If you stopped it, start it again in the repository folder, then reload:<code>${esc(START_CMD)}</code>`);
}
async function req(url, opts = {}) {
  let r;
  try { r = await fetch(url, { cache: "no-store", ...opts }); }
  catch (e) {
    if (!STATIC) serverDown();
    throw new Error(HOSTED ? "The free server did not answer. It sleeps after 15 minutes without visitors and takes about a minute to wake: try again."
      : "Cannot reach the MAAPAK server (was it stopped?)");
  }
  const j = await r.json().catch(() => ({ error: `HTTP ${r.status}` }));
  if (!r.ok || j.error) throw new Error(j.error || `HTTP ${r.status}`);
  return j;
}
const getJSON = (url) => req(url);
const postJSON = (url, body) => req(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
async function healthy() {
  try { const r = await fetch("/api/health", { cache: "no-store" }); await r.text(); return r.ok; } catch (e) { return false; }
}
const D = window.MAAPAK_DATA || {};
const copy = (x) => JSON.parse(JSON.stringify(x));
const api = {
  overview: () => STATIC ? Promise.resolve(copy(D.overview)) : getJSON("/api/overview"),
  review: () => STATIC ? Promise.resolve(copy(D.review)) : getJSON("/api/review"),
  read: (body, task) => STATIC ? (task && D.reads[task.task_id] ? Promise.resolve(copy(D.reads[task.task_id]))
    : HOSTED ? postJSON("/api/read", body)
    : Promise.reject(new Error("This page has readings for the reported tasks only; run the local app for others.")))
    : postJSON("/api/read", body),
  build: (body) => postJSON("/api/build", body),
  ask: (body) => postJSON("/api/ask", body),
  saveReview: (body) => postJSON("/api/review", body),
};

/* ---------- shared bits ---------- */
function modelList() {
  const o = S.o;
  return [...o.models.map((m, i) => ({ id: m.id, name: m.name, color: COLORS[i % COLORS.length] })),
    { id: o.reader_key, name: "MAAPAK reader", color: READER_COLOR, reader: true }];
}
function lightbox(src) { const lb = $("#lb"); $("img", lb).src = src; lb.classList.add("on"); }
document.addEventListener("click", (e) => {
  const t = e.target;
  if (t.matches && t.matches("img[data-zoom]")) lightbox(t.getAttribute("data-zoom") || t.src);
});
$("#lb").addEventListener("click", () => $("#lb").classList.remove("on"));

function heroStats() {
  const o = S.o, f = o.final, el = $("#hero-stats");
  if (!f) { el.innerHTML = `<div class="stat" style="grid-column:1/-1"><div class="l">Run the evaluation to fill these numbers.</div></div>`; return; }
  const r = f.reader || { correct: 0, n: 0, wrong: 0 };
  const best = o.models.map((m) => f.per_model[m.id]).reduce((a, b) => (b && (!a || b.correct > a.correct) ? b : a), null);
  el.innerHTML = `
    <div class="stat"><div class="n"><span data-count="${r.correct}">0</span><small>/${r.n}</small></div><div class="l">MAAPAK reader, reported tasks</div><div class="s">runs locally · no AI model</div></div>
    <div class="stat"><div class="n white"><span data-count="${best ? best.correct : 0}">0</span><small>/${best ? best.n : 0}</small></div><div class="l">Best free vision model</div><div class="s">${esc(o.models.map((m) => m.name).join(" · "))}</div></div>
    <div class="stat"><div class="n"><span data-count="${r.wrong}">0</span></div><div class="l">Times MAAPAK was confidently wrong</div><div class="s">it says CHECK MANUALLY instead</div></div>`;
  el.classList.add("reveal");
}

/* ---------- tabs ---------- */
document.querySelectorAll(".tab").forEach((b) => b.addEventListener("click", () => show(b.dataset.tab)));
function show(tab) {
  document.body.dataset.tab = tab;
  document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("on", b.dataset.tab === tab));
  document.querySelectorAll(".page").forEach((p) => p.classList.toggle("on", p.id === `page-${tab}`));
  if (tab === "bench") renderBench();
  if (tab === "factory") renderFactory();
  if (tab === "review") renderReview();
  history.replaceState(null, "", `#${tab}`);
  if (S.started) window.scrollTo(0, 0);
}

/* ---------- Read a gauge ---------- */
function renderSamples() {
  const tasks = S.o.tasks;
  let h = tasks.map((t, i) => `<button class="sample" data-i="${i}" title="${esc(t.type_name)} · level ${t.level}">
      <img src="${img(t.image)}" alt="" loading="lazy"><span class="tag">${esc(SHORT[t.type] || t.type)} L${t.level}</span></button>`).join("");
  const upload = !STATIC || HOSTED;
  if (upload) h += `<button class="sample up" id="up-tile"><span><b>+</b>Upload a photo</span></button>`;
  $("#samples").innerHTML = h;
  document.querySelectorAll(".sample[data-i]").forEach((b) => b.addEventListener("click", () => pickTask(+b.dataset.i)));
  if (upload) $("#up-tile").addEventListener("click", () => $("#file").click());
  const local = "Building new tasks and asking a model work in the local app (README → Run in Docker).";
  $("#read-note").innerHTML = !STATIC
    ? "Photos of real gauges work too: straight on or tilted. MAAPAK answers only when the reading is certain."
    : HOSTED
      ? `Upload a photo of a gauge (${MAX_MB} MB at most) to read it live on this free server. It has a tenth of a CPU, so one dial takes about a minute and a panel of three about four minutes. The reported gauges show the readings made when this page was written. ${local}`
      : LIVE_URL
        ? `This page shows the reading made for each reported task. To read your own photo, <a href="${esc(LIVE_URL)}" target="_blank" rel="noopener">open the live app</a> (a free server: the first visit wakes it in about a minute). ${local}`
        : `This page shows the reading made for each reported task. Uploading your own photo, ${local.charAt(0).toLowerCase() + local.slice(1)}`;
}
function pickTask(i) {
  const t = S.o.tasks[i];
  S.sel = { kind: "task", task: t };
  try { localStorage.setItem("maapak-sample", String(i)); } catch (e) { /* private mode */ }
  document.querySelectorAll(".sample").forEach((b) => b.classList.toggle("on", b.dataset.i === String(i)));
  const p = $("#preview"); p.src = img(t.image); p.setAttribute("data-zoom", img(t.image));
  p.hidden = true;   /* the tile is selected and the reading shows the picture: the column stays short enough to stay in view */
  $("#question").value = t.question; $("#limit").value = "";
  $("#go-ask").hidden = true;
  $("#read-out").innerHTML = `<div class="empty">Press <strong>Read the dial</strong>.</div>`;
}
$("#file").addEventListener("change", (e) => {
  const f = e.target.files[0]; if (!f) return;
  e.target.value = "";   /* the same photo can be chosen again */
  if (f.size > MAX_MB * 1048576) {
    $("#read-out").innerHTML = `<div class="card result-in"><span class="pill bad">too large</span><p>This photo is ${(f.size / 1048576).toFixed(1)} MB; ${MAX_MB} MB at most here. Make it smaller and try again.</p></div>`;
    return;
  }
  const rd = new FileReader();
  rd.onload = () => {
    S.sel = { kind: "upload", dataURL: rd.result, name: f.name };
    document.querySelectorAll(".sample").forEach((b) => b.classList.toggle("on", b.id === "up-tile"));
    const p = $("#preview"); p.src = rd.result; p.hidden = false; p.setAttribute("data-zoom", rd.result);
    $("#question").value = "What does the needle read?"; $("#limit").value = "";
    $("#go-ask").hidden = !S.o.has_key;
    $("#read-out").innerHTML = `<div class="empty">Press <strong>Read the dial</strong>.</div>`;
  };
  rd.readAsDataURL(f);
});

function readingFor(res) {
  if (typeof res.answer !== "number") return null;
  return (res.readings || []).filter((r) => r.ok).sort((a, b) => Math.abs(a.value - res.answer) - Math.abs(b.value - res.answer))[0] || null;
}
function renderRead(res, sel) {
  const t = sel.kind === "task" ? sel.task : null;
  const answered = res.status === "ANSWERED";
  const rd = readingFor(res);
  const unit = t ? t.unit : "";
  let head;
  if (!answered) {
    head = `<div class="big" style="color:var(--warn);font-size:40px">CHECK MANUALLY</div><p class="muted">${esc(res.reason || "the reading is not certain enough")}</p>`;
  } else if (typeof res.answer === "number") {
    const dec = Math.min(3, (String(num(res.answer)).split(".")[1] || "").length);
    head = `<div class="big"><span data-count="${num(res.answer)}" data-dec="${dec}">0</span><small>${esc(unit)}${rd ? ` ± ${num(rd.pm)}` : ""}</small></div>`;
  } else {
    head = `<div class="big">${esc(res.answer)}<small>is above its maximum</small></div>`;
  }
  let verdict = "";
  if (res.verdict) {
    const cls = { SAFE: "ok", UNSAFE: "bad" }[res.verdict.state] || "warn";
    verdict = `<div class="row" style="margin-top:14px"><span class="pill ${cls}">${res.verdict.state}</span><span class="muted">limit ${num(res.verdict.limit)}${unit ? " " + esc(unit) : ""}${res.verdict.value !== null ? ` · reading ${num(res.verdict.value)} ± ${num(res.verdict.pm)}` : ""}</span></div>`;
  }
  let vs = "";
  if (t) {
    const within = answered && (t.tolerance ? Math.abs(Number(res.answer) - Number(t.answer)) <= Number(t.tolerance) + 1e-9 : String(res.answer).toUpperCase() === String(t.answer).toUpperCase());
    const rows = S.o.models.map((m) => {
      const a = t.answers[m.id];
      if (!a) return "";
      return `<tr><td>${esc(m.name)}</td><td class="num">${esc(a.answer || "–")}</td><td>${a.correct ? '<span class="yes">✓ right</span>' : `<span class="no">✗ wrong</span>${a.mode_name ? ` <span class="muted">· ${esc(a.mode_name)}</span>` : ""}`}</td></tr>`;
    }).join("");
    vs = `<div class="vs"><div class="label">Reference and the free vision models on this task</div><table>
      <tr><th>Who</th><th>Answer</th><th></th></tr>
      <tr><td><strong>Reference</strong> <span class="muted">(computed before drawing)</span></td><td class="num">${esc(num(t.answer))}${t.tolerance ? ` ± ${num(t.tolerance)} ${esc(t.unit)}` : ""}</td><td></td></tr>
      <tr><td><strong style="color:var(--y)">MAAPAK reader</strong></td><td class="num">${answered ? esc(typeof res.answer === "number" ? num(res.answer) : res.answer) : "CHECK MANUALLY"}</td><td>${answered ? (within ? '<span class="yes">✓ right</span>' : '<span class="no">✗ wrong</span>') : '<span class="hold">abstained</span>'}</td></tr>
      ${rows}</table></div>`;
  }
  const stages = (res.stages || []).map((s, i) => `<figure style="--d:${150 + i * 160}ms"><img src="${img(s.src)}" data-zoom="${img(s.src)}" alt="${esc(s.caption)}"><figcaption><b>${i + 1}</b>${esc(s.caption)}</figcaption></figure>`).join("");
  const reads = (res.readings || []).filter((r) => r.ok).map((r) => `<span class="chip">dial ${r.dial} · ${esc(r.pointer)} on ${esc(r.scale)} scale: ${num(r.value)} ± ${num(r.pm)}</span>`).join("");
  const plates = (res.plates || []).map((p) => `<span class="chip">dial ${p.dial} plate: ${esc(p.tag)} · max ${num(p.max)}</span>`).join("");
  $("#read-out").innerHTML = `<div class="card result-in">
    <div class="row" style="justify-content:space-between"><span class="pill ${answered ? "y" : "warn"}">${answered ? "MAAPAK reads" : "Not certain"}</span><span class="muted mono">${num(res.seconds, 1)} s ${!STATIC ? "on this machine" : sel.kind === "task" ? "when this page was written" : "on the free server"}</span></div>
    <div style="margin-top:16px">${head}</div>${verdict}
    <div style="margin-top:14px">${reads}${plates}</div>
    ${vs}
    <div class="label" style="margin-top:24px">How it read it</div>
    <div class="stages">${stages}</div>
    <div id="ask-out"></div></div>`;
}
$("#go-read").addEventListener("click", async () => {
  if (!S.sel) { $("#read-out").innerHTML = `<div class="empty">Pick a gauge first.</div>`; return; }
  const btn = $("#go-read"); btn.disabled = true;
  const stop = readingSteps();
  try {
    const body = { question: $("#question").value, limit: $("#limit").value };
    if (S.sel.kind === "task") body.path = S.sel.task.image; else body.image = S.sel.dataURL;
    const res = await api.read(body, S.sel.task);
    if (STATIC && S.sel.kind === "task" && body.limit !== "") {
      const v = typeof res.answer === "number" ? res.answer : null, rd = readingFor(res), L = Number(body.limit);
      res.verdict = v === null ? { limit: L, state: "CHECK MANUALLY", value: null, pm: null }
        : { limit: L, value: v, pm: rd ? rd.pm : 0, state: v - (rd ? rd.pm : 0) > L ? "UNSAFE" : (v + (rd ? rd.pm : 0) < L ? "SAFE" : "CHECK MANUALLY") };
    }
    await stop();
    renderRead(res, S.sel);
    motion($("#read-out"));
    $("#read-out").querySelectorAll("[data-count]").forEach(countUp);
  } catch (e) {
    await stop();
    $("#read-out").innerHTML = `<div class="card result-in"><span class="pill bad">error</span><p>${esc(e.message)}</p></div>`;
  } finally { btn.disabled = false; }
});
function readingSteps() {
  const names = ["Finding the dial", "Removing the camera tilt", "Reading the printed numbers", "Measuring the needle", "Answering the question"];
  $("#read-out").innerHTML = `<div class="card result-in"><div class="label">MAAPAK is reading the dial <span class="mono" id="read-clock"></span></div><ul class="steps">${names.map((n) => `<li>${n}</li>`).join("")}</ul></div>`;
  const lis = [...document.querySelectorAll("#read-out .steps li")];
  let i = 0;
  const show = () => lis.forEach((li, j) => { li.classList.toggle("done", j < i); li.classList.toggle("on", j === i); });
  show();
  const t0 = Date.now(), timer = setInterval(() => { i = Math.min(i + 1, lis.length - 1); show(); }, 420);
  const clock = setInterval(() => {   /* a long reading (the free server) shows that it is still going */
    const c = $("#read-clock"), s = Math.round((Date.now() - t0) / 1000);
    if (c && s >= 3) c.textContent = `· ${s} s`;
  }, 1000);
  return async () => {           /* let the steps finish so the result never flashes in */
    const left = 5 * 420 - (Date.now() - t0);
    if (left > 0 && !REDUCED) await sleep(Math.min(left, STATIC ? 1300 : 600));
    clearInterval(timer); clearInterval(clock); i = lis.length; show();
  };
}
$("#go-ask").addEventListener("click", async () => {
  const out = $("#ask-out") || $("#read-out");
  const model = (S.o.models[0] || { id: "nvidia/nemotron-3.5-super-vl:free" }).id;
  const box = document.createElement("div"); box.className = "vs";
  box.innerHTML = `<span class="spin"></span>Asking ${esc(model)} (free tier: often 30–120 s)…`;
  (out.id === "ask-out" ? out : $("#read-out")).appendChild(box);
  try {
    const r = await api.ask({ image: S.sel.dataURL, question: $("#question").value, model });
    box.innerHTML = r.ok
      ? `<div class="label">${esc(r.name)} answered</div><div class="big" style="color:var(--t1);font-size:40px">${esc(r.answer || "no answer")}</div><p class="muted">${num(r.seconds, 0)} s${r.cached ? " (cached)" : ""}. Its last words: <span class="mono">${esc(r.text.slice(-240))}</span></p>`
      : `<span class="pill bad">model unavailable</span><p class="muted">${esc(r.error)}</p>`;
  } catch (e) { box.innerHTML = `<span class="pill bad">error</span> ${esc(e.message)}`; }
});

/* ---------- AI vs MAAPAK ---------- */
function barChart(f) {
  const ms = modelList(), types = Object.keys(S.o.types).filter((t) => f.per_template[t]);
  const W = 640, H = 250, L = 34, B = 54, T = 10, gw = (W - L - 8) / types.length, bw = Math.min(22, (gw - 18) / ms.length);
  let g = "";
  for (let y = 0; y <= 100; y += 25) {
    const yy = T + (H - T - B) * (1 - y / 100);
    g += `<line x1="${L}" x2="${W - 8}" y1="${yy}" y2="${yy}" stroke="#2a2a2a"/><text x="${L - 6}" y="${yy + 4}" fill="#5a5a5a" font-size="10" text-anchor="end">${y}%</text>`;
  }
  types.forEach((t, i) => {
    const x0 = L + i * gw + (gw - bw * ms.length) / 2;
    ms.forEach((m, j) => {
      const v = (f.per_template[t] || {})[m.id] || [0, 0], p = v[1] ? v[0] / v[1] : 0, h = (H - T - B) * p;
      g += `<rect class="grow" style="--d:${i * 90 + j * 40}ms" x="${x0 + j * bw}" y="${T + (H - T - B) - h}" width="${bw - 3}" height="${Math.max(h, 1.5)}" fill="${m.color}" rx="2"><title>${esc(m.name)}: ${v[0]}/${v[1]}</title></rect>`;
    });
    const words = S.o.types[t].split(" ");
    const mid = Math.ceil(words.length / 2);
    g += `<text x="${L + i * gw + gw / 2}" y="${H - B + 18}" fill="#cccccc" font-size="11" text-anchor="middle">${esc(words.slice(0, mid).join(" "))}</text>
          <text x="${L + i * gw + gw / 2}" y="${H - B + 32}" fill="#cccccc" font-size="11" text-anchor="middle">${esc(words.slice(mid).join(" "))}</text>`;
  });
  return `<svg viewBox="0 0 ${W} ${H}" width="100%">${g}</svg>`;
}
function curveChart(f) {
  const ms = modelList().filter((m) => f.within_divisions && f.within_divisions[m.id]);
  const ks = ["0.5", "1", "2", "4"], W = 520, H = 250, L = 52, B = 44, T = 12, R = 24;
  const xs = (i) => L + (W - L - R) * (i / (ks.length - 1)), ys = (p) => T + (H - T - B) * (1 - p);
  let g = `<rect x="${xs(0) - 14}" y="${T}" width="28" height="${H - T - B}" fill="rgba(250,255,105,0.06)"/>`;
  for (let y = 0; y <= 100; y += 25) g += `<line x1="${L}" x2="${W - R}" y1="${ys(y / 100)}" y2="${ys(y / 100)}" stroke="#2a2a2a"/><text x="${L - 6}" y="${ys(y / 100) + 4}" fill="#5a5a5a" font-size="10" text-anchor="end">${y}%</text>`;
  ks.forEach((k, i) => { g += `<text x="${xs(i)}" y="${H - B + 18}" fill="#cccccc" font-size="11" text-anchor="middle">${k === "0.5" ? "½" : k} div.</text>`; });
  g += `<text x="${xs(0)}" y="${H - B + 32}" fill="#faff69" font-size="10" text-anchor="middle">tolerance</text>`;
  ms.forEach((m) => {
    const pts = ks.map((k, i) => { const v = f.within_divisions[m.id][k]; return [xs(i), ys(v[1] ? v[0] / v[1] : 0), v]; });
    g += `<polyline class="draw" points="${pts.map((p) => p[0] + "," + p[1]).join(" ")}" fill="none" stroke="${m.color}" stroke-width="${m.reader ? 3 : 2}"/>`;
    pts.forEach((p, k) => { g += `<circle class="pop" style="--d:${500 + k * 260}ms" cx="${p[0]}" cy="${p[1]}" r="4" fill="${m.color}"><title>${esc(m.name)}: ${p[2][0]}/${p[2][1]}</title></circle>`; });
  });
  return `<svg viewBox="0 0 ${W} ${H}" width="100%">${g}</svg>`;
}
function legend() { return `<div class="legend">${modelList().map((m) => `<span><i style="background:${m.color}"></i>${esc(m.name)}</span>`).join("")}</div>`; }
function failureBars(f) {
  const agg = {};
  S.o.models.forEach((m) => Object.entries((f.failure_modes || {})[m.id] || {}).forEach(([k, v]) => { if (k !== "api_error") agg[k] = (agg[k] || 0) + v; }));
  const rows = Object.entries(agg).sort((a, b) => b[1] - a[1]), max = Math.max(1, ...rows.map((r) => r[1]));
  const names = { nearest_number: "Gave the printed number nearest the needle", other: "Other misreading (no trap matched)", no_answer: "No final answer line", closest_safe_boiler: "Picked the boiler closest to its limit", most_deflected_needle: "Picked the needle turned furthest", other_scale: "Read the other scale", other_pointer: "Read the other pointer", counted_from_zero: "Counted from zero", dropped_minus_sign: "Dropped the minus sign", scale_midpoint: "Gave the middle of the scale", one_number_low: "One printed number too low", one_number_high: "One printed number too high" };
  return rows.map(([k, v]) => `<div style="margin:10px 0"><div class="row" style="justify-content:space-between"><span>${esc(names[k] || k)}</span><span class="mono">${v}</span></div>
    <div style="height:8px;background:#242424;border-radius:4px;margin-top:6px"><div class="fill" style="--d:${200}ms;width:${(100 * v) / max}%;height:100%;background:${k === "nearest_number" ? "var(--y)" : "#888888"};border-radius:4px"></div></div></div>`).join("");
}
function taskCard(t, models) {
  const rows = [...models.map((m) => [m.name, t.answers[m.id]]), ["MAAPAK reader", t.answers[S.o.reader_key]]].filter((r) => r[1]).map(([name, a]) => {
    const mark = a.state === "abstained" ? '<span class="hold">CHECK MANUALLY</span>' : (a.correct ? `<span class="yes">✓</span> ${esc(a.answer)}` : `<span class="no">✗</span> ${esc(a.answer || "–")}`);
    return `<div class="ans"><span class="who">${esc(name)}</span><span class="what">${mark}${!a.correct && a.mode_name && a.state !== "abstained" ? `<span class="why">${esc(a.mode_name)}</span>` : ""}</span></div>`;
  }).join("");
  return `<div class="tcard"><img src="${img(t.image)}" data-zoom="${img(t.image)}" alt="" loading="lazy"><div class="b">
    <div class="row" style="gap:6px"><span class="chip">${esc(t.type_name)}</span><span class="chip">level ${t.level}</span></div>
    <div class="q">${esc(t.question)}</div>
    <div class="ans"><span class="who">Reference</span><span class="what" style="color:var(--y)">${esc(num(t.answer))}${t.tolerance ? " ± " + num(t.tolerance) + " " + esc(t.unit) : ""}</span></div>${rows}</div></div>`;
}
function renderBench() {
  const o = S.o, f = o.final, el = $("#page-bench");
  if (!f) { el.innerHTML = `<div class="empty">No results yet: run the evaluation (README → Run in Docker).</div>`; return; }
  const stats = o.models.map((m, i) => {
    const p = f.per_model[m.id];
    return `<div class="stat"><div class="n white"><span data-count="${p.correct}">0</span><small>/${p.n}</small></div><div class="l"><i style="display:inline-block;width:9px;height:9px;border-radius:2px;background:${COLORS[i % COLORS.length]};margin-right:6px"></i>${esc(m.name)}</div><div class="s">95% CI ${Math.round(100 * p.ci95[0])}–${Math.round(100 * p.ci95[1])}% · ${p.n - p.correct - p.incomplete} wrong · free tier</div></div>`;
  }).join("");
  const r = f.reader;
  const rstat = r ? `<div class="stat"><div class="n"><span data-count="${r.correct}">0</span><small>/${r.n}</small></div><div class="l">MAAPAK reader</div><div class="s">${r.wrong} wrong · ${r.abstained} CHECK MANUALLY · runs locally</div></div>` : "";
  const pilot = o.pilot ? pilotCard(o.pilot) : "";
  el.innerHTML = `
    ${phead("AI vs MAAPAK · the 10 reported tasks", `${["No", "One", "Two", "Three", "Four", "Five"][o.models.length] || o.models.length} free vision model${o.models.length === 1 ? "" : "s"} against the MAAPAK reader`,
      `The same gauges and the same question for every model, temperature 0, scored against the answer computed before each picture was drawn. Run ${esc(f.date_utc || "")} UTC; every raw reply is in <code>results/final/raw</code>.`)}
    <div class="sgrid reveal">${rstat}${stats}</div>
    <div class="card reveal"><div class="label">What we found</div><ol class="findings">${o.findings.map((x, i) => `<li class="reveal" style="--d:${i * 80}ms">${md(named(x))}</li>`).join("")}</ol></div>
    <div class="charts">
      <div class="card reveal"><div class="label">Correct, by question type</div>${barChart(f)}${legend()}</div>
      <div class="card reveal" style="--d:120ms"><div class="label">How close the numeric answers got</div>${curveChart(f)}
        <p class="muted" style="font-size:12px;margin:8px 0 0">Share of numeric answers within ½, 1, 2 and 4 small divisions of the true reading. The tolerance is ½ division: the models get near the needle, then round.</p></div>
    </div>
    <div class="charts" style="grid-template-columns:1fr 1.2fr">
      <div class="card reveal"><div class="label">How the wrong answers went wrong</div>${failureBars(f)}
        <p class="muted" style="font-size:12px;margin:8px 0 0">Every task lists its traps (specific misreadings) when it is built, so a wrong answer can be named.</p></div>
      ${pilot}
    </div>
    <div class="row" style="justify-content:space-between;margin-top:32px"><h2>Every task, every answer</h2><span class="muted">click a picture to zoom</span></div>
    <div class="tgrid">${o.tasks.map((t, i) => `<div class="reveal" style="--d:${(i % 4) * 90}ms">${taskCard(t, o.models)}</div>`).join("")}</div>`;
  motion(el);
}
function pilotCard(p) {
  const ms = S.o.pilot_models, lv = Object.keys(p.per_level || {});
  const rows = ms.map((m) => {
    const pm = p.per_model[m.id];
    if (!pm) return "";
    if (pm.incomplete === pm.n) return `<tr><td>${esc(m.name)}</td><td colspan="${lv.length + 1}" class="muted">no reply: its free provider was rate limited</td></tr>`;
    return `<tr><td>${esc(m.name)}</td><td class="num">${pm.correct}/${pm.n}</td>${lv.map((l) => { const v = (p.per_level[l] || {})[m.id] || [0, 0]; return `<td class="num">${v[0]}/${v[1]}</td>`; }).join("")}</tr>`;
  }).join("");
  const r = p.reader;
  const rr = r ? `<tr><td style="color:var(--y)">MAAPAK reader</td><td class="num">${r.correct}/${r.n}</td>${lv.map((l) => { const v = (p.per_level[l] || {})[S.o.reader_key] || [0, 0]; return `<td class="num">${v[0]}/${v[1]}</td>`; }).join("")}</tr>` : "";
  return `<div class="card reveal" style="--d:120ms"><div class="label">Pilot (before the reported set was built)</div>
    <table><tr><th>Who</th><th>Correct</th>${lv.map((l) => `<th>Level ${l}</th>`).join("")}</tr>${rows}${rr}</table>
    <p class="muted" style="font-size:13px;margin:12px 0 0">Straight-on gauges were no easier for the model than steep, glary ones, so the camera is not the problem. It did solve the safety panel, so generator 1.1.0 puts the boiler over its limit only 1–3 small divisions above it, next to a safe boiler just under its own.</p></div>`;
}

/* ---------- Task factory ---------- */
const CAT = window.MAAPAK_FACTORY || null;   /* tasks built ahead for the online copies (maapak catalogue) */
const F = { template: "dual_scale", difficulty: 2, style: "", seed: CAT ? CAT.seeds[0] : 7 };
function seg(name, opts, cur, off) {
  return `<div class="seg" data-seg="${name}">${opts.map(([v, l]) => {
    const why = off ? off(v) : "";
    return `<button data-v="${v}" class="${String(v) === String(cur) ? "on" : ""}"${why ? ` disabled title="${esc(why)}"` : ""}>${esc(l)}</button>`;
  }).join("")}</div>`;
}
function renderFactory() {
  const el = $("#page-factory"), types = Object.entries(S.o.types);
  if (el.dataset.ready) return;
  el.dataset.ready = "1";
  const ahead = STATIC && !!CAT, canBuild = !STATIC || ahead;
  const lo = ahead ? CAT.seeds[0] : 1, hi = ahead ? CAT.seeds[CAT.seeds.length - 1] : 99999;
  const head = phead("Task factory", "Data first, then the picture, then 10 checks",
    "Pick a question type, a level and a seed. The answer is computed from the data before the picture is drawn, and a task is kept only if it passes all 10 checks; seeds that cannot give a fair task are skipped and listed.");
  const styleOff = ahead ? (v) => (v ? "a fixed dial style builds in the local app" : "") : null;
  const note = ahead
    ? `This online copy cannot run the factory, so it holds the ${Object.keys(CAT.tasks).length} tasks the factory built ahead for every question type × level × seed ${lo}–${hi} (generator ${esc(CAT.generator_version)}, ${esc(CAT.built_utc)} UTC), with the same 10 checks. Other seeds and fixed dial styles build live in the local app (README → Run in Docker).`
    : "The answer is computed from the data first; then the picture is drawn and the task must pass all 10 checks. Seeds that cannot give a fair task are skipped and listed.";
  const builder = canBuild ? `<div class="card stick">
      <div class="label">Question type</div>${seg("template", types, F.template)}
      <div class="label field">Level</div>${seg("difficulty", [[1, "1 · straight on"], [2, "2 · tilt + glare"], [3, "3 · steep + streaks"]], F.difficulty)}
      <div class="label field">Dial style</div>${seg("style", [["", "from the seed"], ["classic", "classic"], ["modern", "modern"], ["vintage", "vintage"], ["stix", "stix (held out)"]], F.style, styleOff)}
      <div class="label field">Seed${ahead ? ` <span class="dim" style="text-transform:none;letter-spacing:0">· ${lo} to ${hi} in this copy</span>` : ""}</div>
      <div class="row"><input id="seed" type="number" value="${F.seed}" min="${lo}" max="${hi}" style="width:140px"><button class="btn ghost" id="dice" title="random seed">Random</button></div>
      <div class="field"><button class="btn" id="go-build">${ahead ? "Show the task" : "Build the task"}</button></div>
      <p class="muted" style="font-size:12px;margin:12px 0 0">${note}</p>
    </div>` : `<div class="card stick"><div class="label">Tasks made by the factory</div><p class="muted" style="font-size:13px;margin:0">Building tasks runs in the local app (README → Run in Docker). Pick one of the tasks the factory made for the evaluation below.</p></div>`;
  const all = [...S.o.tasks, ...S.o.pilot_tasks];
  const gallery = `<div class="card reveal strip"><div class="row" style="justify-content:space-between;margin-bottom:12px">
      <div class="label" style="margin:0">Tasks the factory made for the evaluation</div><span class="muted" style="font-size:13px">the 10 reported tasks, then the 10 pilot tasks · click one to open it above</span></div>
      <div class="samples wide">${all.map((t, i) => `<button class="sample" data-g="${i}" title="${esc(S.o.types[t.type] || t.type)} · level ${t.level}${i < S.o.tasks.length ? " · reported" : " · pilot"}"><img src="${img(t.image)}" alt="" loading="lazy"><span class="tag">${esc(SHORT[t.type] || t.type)} L${t.level}</span></button>`).join("")}</div></div>`;
  el.innerHTML = `${head}<div class="grid2">${builder}<div id="build-out"><div class="empty">Choose and press <strong>${ahead ? "Show the task" : "Build the task"}</strong>${ahead ? "" : " (3–15 s)"}.</div></div></div>${gallery}`;
  motion(el);
  el.querySelectorAll(".seg").forEach((sg) => sg.addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b || b.disabled) return;
    sg.querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b));
    F[sg.dataset.seg] = sg.dataset.seg === "difficulty" ? +b.dataset.v : b.dataset.v;
  }));
  el.querySelectorAll("[data-g]").forEach((b) => b.addEventListener("click", () => {
    el.querySelectorAll("[data-g]").forEach((x) => x.classList.toggle("on", x === b));
    const t = all[+b.dataset.g];
    showBuilt({ ok: true, task_id: t.task_id, seconds: 0, made: S.o.tasks.includes(t) ? "reported task" : "pilot task", image: t.image, question: t.question, answer: t.answer, tolerance: t.tolerance, unit: t.unit, traps: t.traps, checks: t.checks, readable: S.o.tasks.includes(t) || !STATIC });
    $("#build-out").scrollIntoView({ behavior: REDUCED ? "auto" : "smooth", block: "nearest" });
  }));
  if (!canBuild) { el.querySelector("[data-g]").click(); return; }
  $("#dice").addEventListener("click", () => { $("#seed").value = ahead ? lo + Math.floor(Math.random() * (hi - lo + 1)) : Math.floor(Math.random() * 100000); });
  $("#go-build").addEventListener("click", async () => {
    const btn = $("#go-build"); btn.disabled = true; F.seed = Math.round(+$("#seed").value) || lo;
    el.querySelectorAll("[data-g]").forEach((x) => x.classList.remove("on"));
    $("#build-out").innerHTML = `<div class="card"><span class="spin"></span>${ahead ? "Opening the task the factory built ahead…" : "Building the data, computing the answer, drawing, running the 10 checks…"}</div>`;
    try {
      if (ahead) { await sleep(REDUCED ? 0 : 350); S.built = fromCatalogue(F); }
      else S.built = await api.build(F);
      showBuilt(S.built);
    }
    catch (e) { $("#build-out").innerHTML = `<div class="card"><span class="pill bad">error</span><p>${esc(e.message)}</p></div>`; }
    finally { btn.disabled = false; }
  });
  if (ahead) $("#go-build").click();
}
function fromCatalogue(f) {
  const lo = CAT.seeds[0], hi = CAT.seeds[CAT.seeds.length - 1];
  if (f.seed < lo || f.seed > hi) throw new Error(`This online copy holds seeds ${lo} to ${hi}. Seed ${f.seed} builds live in the local app (README → Run in Docker).`);
  const entry = CAT.index[`${f.template}|${f.difficulty}|${f.seed}`];
  if (!entry) throw new Error("This combination is not in the online copy; it builds in the local app.");
  if (!entry.task_id) return { ok: false, reason: entry.reason, skipped: entry.skipped };
  return { ...CAT.tasks[entry.task_id], ok: true, skipped: entry.skipped, seconds: entry.seconds, made: "built ahead", readable: false };
}
function checksList(checks) {
  return `<ul class="ticks">${Object.entries(checks || {}).map(([k, ok]) => `<li class="${ok ? "" : "no"}">${esc(k)}</li>`).join("")}</ul>`;
}
function showBuilt(b) {
  const out = $("#build-out");
  if (!b.ok) { out.innerHTML = `<div class="card result-in"><span class="pill warn">no fair task</span><p>${esc(b.reason)}</p>${(b.skipped || []).map((s) => `<span class="chip">seed ${s.seed}: ${esc(s.why)}</span>`).join("")}</div>`; return; }
  const r = b.reader;
  const reader = r ? `<div class="label field">MAAPAK reader (the 10th check)</div><div class="rline"><span class="mono">${r.abstained ? "CHECK MANUALLY" : esc(num(r.answer))}</span> <span class="${r.agrees ? "yes" : "no"}">${r.agrees ? "✓ agrees with the answer" : "✗ disagrees"}</span></div>` : "";
  const when = b.made === "built ahead" ? `built ahead · ${num(b.seconds, 1)} s` : b.made ? b.made : `${num(b.seconds, 1)} s`;
  out.innerHTML = `<div class="card result-in">
    <div class="row" style="justify-content:space-between"><span class="pill ok">all 10 checks pass</span><span class="muted mono">${esc(b.task_id)} · ${esc(when)}</span></div>
    <div class="built">
      <div><img class="preview" src="${img(b.image)}" data-zoom="${img(b.image)}" alt="">
        ${b.style ? `<div class="row" style="gap:6px;margin-top:10px"><span class="chip">seed ${esc(b.seed)}</span><span class="chip">${esc(b.style)} dial</span><span class="chip">level ${esc(b.level || "")}</span></div>` : ""}</div>
      <div>
        <p style="color:var(--t1);font-size:16px;margin-top:0">${esc(b.question)}</p>
        <div class="label">Answer (computed before drawing)</div><div class="big" style="font-size:40px">${esc(num(b.answer))}${typeof b.answer === "number" ? `<small>${b.tolerance ? `± ${num(b.tolerance)} ` : ""}${esc(b.unit)}</small>` : ""}</div>
        ${reader}
        <div class="label field">Traps: wrong answers this task is built to catch</div><div>${(b.traps || []).map((x) => `<span class="chip">${esc(x.name)}: ${esc(num(x.answer))}</span>`).join("") || `<span class="muted">none for this question type</span>`}</div>
        <div class="label field">Checks</div>${checksList(b.checks)}
        ${(b.skipped || []).length ? `<div class="label field">Seeds skipped first</div>${b.skipped.map((s) => `<span class="chip">seed ${s.seed}: ${esc(s.why)}</span>`).join("")}` : ""}
        ${b.readable === false ? "" : `<div class="field"><button class="btn ghost" id="read-built">Read it with MAAPAK →</button></div>`}
      </div>
    </div></div>`;
  const rb = $("#read-built");
  if (!rb) return;
  rb.addEventListener("click", () => {
    const known = S.o.tasks.findIndex((t) => t.task_id === b.task_id);
    if (known >= 0) { pickTask(known); show("read"); $("#go-read").click(); return; }
    S.sel = { kind: "task", task: { task_id: b.task_id, image: b.image, question: b.question, answer: b.answer, tolerance: b.tolerance, unit: b.unit, answers: {} } };
    document.querySelectorAll(".sample").forEach((x) => x.classList.remove("on"));
    const p = $("#preview"); p.src = img(b.image); p.hidden = false;
    $("#question").value = b.question; $("#limit").value = "";
    show("read"); $("#go-read").click();
  });
}

/* ---------- Hand check ---------- */
async function renderReview() {
  const el = $("#page-review");
  if (!S.review) {
    el.innerHTML = `<div class="card"><span class="spin"></span>Preparing zoomed views…</div>`;
    try { S.review = await api.review(); } catch (e) { el.innerHTML = `<div class="empty">${esc(e.message)}</div>`; return; }
  }
  const v = Object.fromEntries((S.review.verdicts || []).map((x) => [x.task_id, x]));
  const name = S.reviewName || localStorage.getItem("maapak-reviewer") || "Tarun Mhanta";
  const n = S.review.items.length, done = S.review.items.filter((i) => v[i.task_id]).length;
  const matches = S.review.items.filter((i) => v[i.task_id] && v[i.task_id].verdict === "matches").length;
  el.innerHTML = `${phead("Hand check", "Every reported task, checked by a person",
      `For each task: the picture, zoomed views of the needle and the printed numbers, and how to read it step by step; then a verdict on whether the reference answer is what the image shows. ${STATIC ? "These verdicts were given in the local app and are saved in <code>tasks/final/hand_check.json</code>." : "Each click is saved to <code>tasks/final/hand_check.json</code>."}`,
      `<div class="big" style="font-size:56px">${done}<small>/ ${n} checked</small></div><div class="muted" style="margin-top:8px">${matches} match the picture${done - matches ? ` · ${done - matches} do not` : ""}</div>
       ${STATIC ? "" : `<div class="field"><div class="label">Checked by</div><input id="rname" value="${esc(name)}" placeholder="Your name"></div>`}`)}
    ${S.review.items.map((it) => reviewCard(it, v[it.task_id])).join("")}`;
  motion(el);
  if (STATIC) return;
  $("#rname").addEventListener("input", (e) => { S.reviewName = e.target.value; localStorage.setItem("maapak-reviewer", e.target.value); });
  el.querySelectorAll("[data-verdict]").forEach((b) => b.addEventListener("click", async () => {
    const by = ($("#rname").value || "").trim();
    if (!by) { $("#rname").focus(); $("#rname").style.borderColor = "var(--bad)"; return; }
    const id = b.dataset.task, note = (el.querySelector(`[data-note="${id}"]`) || {}).value || "";
    b.disabled = true;
    try {
      const r = await api.saveReview({ task_id: id, verdict: b.dataset.verdict, by, note });
      S.review.verdicts = r.verdicts; const y = window.scrollY; S.noReveal = true; await renderReview(); S.noReveal = false;
      window.scrollTo(0, y);
    }
    catch (e) { alertBox(e.message); b.disabled = false; }
  }));
}
function alertBox(msg) { const d = document.createElement("div"); d.className = "card"; d.innerHTML = `<span class="pill bad">error</span> ${esc(msg)}`; $("#page-review").prepend(d); }
function reviewCard(it, verdict) {
  const views = it.views.map((w) => `<figure><img src="${img(w.file)}" data-zoom="${img(w.file)}" alt=""><figcaption>${esc(w.caption)}</figcaption></figure>`).join("");
  const state = verdict
    ? `<div class="done"><span class="pill ${verdict.verdict === "matches" ? "ok" : "bad"}">${verdict.verdict === "matches" ? "matches" : "does not match"}</span>checked by ${esc(verdict.by)} · ${esc(verdict.time_utc)} UTC${verdict.note ? ` · “${esc(verdict.note)}”` : ""}</div>`
    : "";
  const buttons = STATIC ? (verdict ? "" : `<span class="muted">not checked yet</span>`) : `<div class="row" style="margin-top:14px">
      <button class="btn ok ${verdict && verdict.verdict === "matches" ? "on" : ""}" data-verdict="matches" data-task="${esc(it.task_id)}">✓ It matches the picture</button>
      <button class="btn bad ${verdict && verdict.verdict === "differs" ? "on" : ""}" data-verdict="differs" data-task="${esc(it.task_id)}">✗ It does not match</button>
      <input data-note="${esc(it.task_id)}" placeholder="Note (only if it does not match)" style="flex:1;min-width:200px" value="${esc(verdict ? verdict.note : "")}"></div>`;
  return `<div class="card reveal"><div class="rcard"><div class="stick"><img class="full" src="${img(it.image)}" data-zoom="${img(it.image)}" alt="">
      <div class="row" style="gap:6px;margin-top:10px"><span class="chip">${esc(S.o.types[it.type] || it.type)}</span><span class="chip">level ${it.level}</span></div></div>
    <div><div class="muted mono" style="font-size:12px">${esc(it.task_id)}</div><p style="color:var(--t1);margin:6px 0 12px">${esc(it.question)}</p>
      <div class="label">Reference answer</div><div class="ref">${esc(it.reference)}</div>
      <div class="views">${views}</div>
      <div class="label">How to read it</div><ul class="explain">${it.explain.map((x) => `<li>${md(x)}</li>`).join("")}</ul>
      ${buttons}${state ? `<div style="margin-top:12px">${state}</div>` : ""}</div></div></div>`;
}

/* ---------- motion ---------- */
const REDUCED = matchMedia("(prefers-reduced-motion: reduce)").matches;
const IO = ("IntersectionObserver" in window) ? new IntersectionObserver((entries) => {
  entries.forEach((e) => { if (e.isIntersecting) { reveal(e.target); IO.unobserve(e.target); } });
}, { threshold: 0.12, rootMargin: "0px 0px -6% 0px" }) : null;
function reveal(el) {
  el.classList.add("in");
  el.querySelectorAll("svg .draw").forEach((pl) => { pl.style.strokeDashoffset = "0"; });
  el.querySelectorAll("[data-count]").forEach(countUp);
}
function motion(root) {
  root.querySelectorAll("svg .draw").forEach((pl) => {
    if (pl.dataset.len) return;
    const L = pl.getTotalLength ? pl.getTotalLength() : 0;
    pl.dataset.len = String(L); pl.style.strokeDasharray = String(L); pl.style.strokeDashoffset = REDUCED ? "0" : String(L);
  });
  root.querySelectorAll(".reveal").forEach((el) => {
    if (el.dataset.watched) return;
    el.dataset.watched = "1";
    if (!IO || REDUCED || S.noReveal) reveal(el); else IO.observe(el);
  });
  root.querySelectorAll(".tcard").forEach(tilt);
}
function countUp(el) {
  if (el.dataset.done) return;
  el.dataset.done = "1";
  const end = Number(el.dataset.count), dec = Number(el.dataset.dec || 0);
  if (!isFinite(end) || REDUCED) { el.textContent = el.dataset.count; return; }
  const t0 = performance.now(), dur = 1100;
  const step = (t) => {
    const k = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - k, 3);
    el.textContent = k < 1 ? (end * e).toFixed(dec) : el.dataset.count;
    if (k < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}
function tilt(card) {
  if (card.dataset.tilt || REDUCED || matchMedia("(hover: none)").matches) return;
  card.dataset.tilt = "1";
  card.addEventListener("pointermove", (e) => {
    const r = card.getBoundingClientRect(), x = (e.clientX - r.left) / r.width - 0.5, y = (e.clientY - r.top) / r.height - 0.5;
    card.style.transform = `perspective(900px) rotateX(${(-y * 6).toFixed(2)}deg) rotateY(${(x * 8).toFixed(2)}deg) translateY(-2px)`;
  });
  card.addEventListener("pointerleave", () => { card.style.transform = ""; });
}
let ticking = false;
function onScroll() {
  ticking = false;
  const h = document.documentElement, max = h.scrollHeight - h.clientHeight, y = h.scrollTop || document.body.scrollTop;
  $("#progress").style.transform = `scaleX(${max > 0 ? y / max : 0})`;
  $("#nav").classList.toggle("scrolled", y > 8);
  if (!REDUCED) $(".hero").style.setProperty("--py", `${Math.min(90, y * 0.3).toFixed(1)}px`);
}
addEventListener("scroll", () => { if (!ticking) { ticking = true; requestAnimationFrame(onScroll); } }, { passive: true });

/* the hero dial: a simulated pressure, reported the way MAAPAK reports a reading (value ± error, SAFE / UNSAFE) */
function liveGauge() {
  const svg = $("#live-dial"); if (!svg) return;
  const cx = 180, cy = 170, R = 122, max = 16, LIMIT = 12;
  const ang = (v) => 225 - 270 * v / max;
  const pt = (a, r) => [cx + r * Math.cos(a * Math.PI / 180), cy - r * Math.sin(a * Math.PI / 180)];
  const arc = (v0, v1, r) => { const [x0, y0] = pt(ang(v0), r), [x1, y1] = pt(ang(v1), r); return `M${x0.toFixed(1)} ${y0.toFixed(1)} A${r} ${r} 0 0 1 ${x1.toFixed(1)} ${y1.toFixed(1)}`; };
  let g = `<circle cx="${cx}" cy="${cy}" r="${R + 22}" fill="#0f0f0f" stroke="#3a3a3a"/><circle cx="${cx}" cy="${cy}" r="${R + 8}" fill="none" stroke="#242424" stroke-width="6"/>
    <path d="${arc(LIMIT, max, R - 4)}" stroke="#ef4444" stroke-width="6" fill="none" stroke-linecap="round" opacity="0.9"/>`;
  for (let k = 0; k <= max * 2; k++) {
    const v = k / 2, major = k % 4 === 0, [x0, y0] = pt(ang(v), R - (major ? 16 : 8)), [x1, y1] = pt(ang(v), R);
    g += `<line x1="${x0.toFixed(1)}" y1="${y0.toFixed(1)}" x2="${x1.toFixed(1)}" y2="${y1.toFixed(1)}" stroke="${major ? "#e6e6e6" : "#5a5a5a"}" stroke-width="${major ? 2.4 : 1.2}"/>`;
    if (major) { const [lx, ly] = pt(ang(v), R - 32); g += `<text x="${lx.toFixed(1)}" y="${(ly + 5).toFixed(1)}" fill="#cccccc" font-size="15" font-weight="600" text-anchor="middle">${v}</text>`; }
  }
  const [a0x, a0y] = pt(ang(LIMIT), R + 4), [a1x, a1y] = pt(ang(LIMIT), R + 20);
  g += `<line x1="${a0x}" y1="${a0y}" x2="${a1x}" y2="${a1y}" stroke="#faff69" stroke-width="3"/>
    <text x="${cx}" y="${cy + 58}" fill="#888888" font-size="13" text-anchor="middle" font-family="JetBrains Mono, monospace">bar</text>
    <g class="sweep"><line x1="${cx}" y1="${cy}" x2="${cx}" y2="${cy - R + 2}" stroke="#faff69" stroke-opacity="0.28" stroke-width="2"/></g>
    <g class="needle" id="live-needle"><path d="M${cx - 5} ${cy + 20} L${cx - 1.2} ${cy - R + 16} L${cx + 1.2} ${cy - R + 16} L${cx + 5} ${cy + 20} Z" fill="#faff69"/></g>
    <circle cx="${cx}" cy="${cy}" r="10" fill="#faff69"/><circle cx="${cx}" cy="${cy}" r="3.6" fill="#0a0a0a"/>`;
  svg.innerHTML = g;
  if (REDUCED) svg.querySelector(".sweep").remove();
  const needle = $("#live-needle"), val = $("#live-val"), ver = $("#live-verdict");
  let cur = 6, shown = 6;
  const set = (v) => {
    needle.style.transform = `rotate(${(90 - ang(v)).toFixed(2)}deg)`;
    const from = shown, t0 = performance.now(), dur = REDUCED ? 0 : 1000;
    const step = (t) => {
      const k = dur ? Math.min(1, (t - t0) / dur) : 1, e = 1 - Math.pow(1 - k, 3);
      shown = from + (v - from) * e;
      val.innerHTML = `${shown.toFixed(2)}<small>bar ± 0.02</small>`;
      if (k < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
    const over = v - 0.02 > LIMIT, under = v + 0.02 < LIMIT;
    ver.className = `pill ${over ? "bad" : under ? "ok" : "warn"}`;
    ver.textContent = over ? "UNSAFE" : under ? "SAFE" : "CHECK MANUALLY";
  };
  set(cur);
  if (REDUCED) return;
  setInterval(() => {
    if (document.hidden) return;
    const drift = (Math.random() - 0.42) * 3.4;
    cur = Math.max(3, Math.min(15.4, cur + drift));
    set(Math.round(cur * 40) / 40);
  }, 2400);
}

/* ---------- start ---------- */
(async function start() {
  const first = (location.hash || "#read").slice(1);
  if (["read", "bench", "factory", "review"].includes(first)) document.body.dataset.tab = first;   /* no hero flash */
  liveGauge(); onScroll();
  if (!STATIC) {
    let up = false;
    for (let i = 0; i < 40 && !(up = await healthy()); i++) {
      banner(`<span class="spin"></span>Waiting for the MAAPAK server to start… (${i + 1})`);
      await sleep(1000);
    }
    if (!up) { serverDown(); return; }
    banner(null);
    setInterval(async () => { if (await healthy()) banner(null); else serverDown(); }, 8000);
  }
  try { S.o = await api.overview(); }
  catch (e) { $("#read-out").innerHTML = `<div class="empty">Could not load the data: ${esc(e.message)}</div>`; return; }
  heroStats(); renderSamples();
  const tab = (location.hash || "#read").slice(1);
  if (["read", "bench", "factory", "review"].includes(tab)) show(tab);
  let last = 3;
  try { const k = parseInt(localStorage.getItem("maapak-sample"), 10); if (k >= 0 && k < S.o.tasks.length) last = k; } catch (e) { /* ignore */ }
  if (S.o.tasks.length) { pickTask(Math.min(last, S.o.tasks.length - 1)); $("#go-read").click(); }
  S.started = true;
  motion(document);
})();

