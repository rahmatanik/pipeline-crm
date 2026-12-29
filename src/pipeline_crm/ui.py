"""The single-page UI. Served as separate files so a strict Content-Security-Policy (no inline scripts) can be used."""

INDEX_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Pipeline CRM</title>
<link rel="stylesheet" href="/app.css">
</head>
<body>
<header>
  <h1>Pipeline CRM</h1>
  <input id="search" type="search" placeholder="Search name, email, company, notes" aria-label="Search leads">
  <div id="stats" aria-live="polite"></div>
  <button id="new">New lead</button>
  <label class="btn">Import CSV<input id="import" type="file" accept=".csv,text/csv" hidden></label>
  <button id="export">Export CSV</button>
</header>
<main id="board" aria-label="Pipeline"></main>
<dialog id="dlg">
  <form id="form" method="dialog">
    <h2 id="dlg-title">Lead</h2>
    <label>Name *<input name="name" required maxlength="200"></label>
    <label>Email<input name="email" type="email" maxlength="200"></label>
    <label>Phone<input name="phone" maxlength="50"></label>
    <label>Company<input name="company" maxlength="200"></label>
    <label>Source<input name="source" maxlength="100" placeholder="Referral, website, Fiverr..."></label>
    <label>Value<input name="value" type="number" min="0" step="0.01"></label>
    <label>Stage<select name="stage"></select></label>
    <label>Next follow-up<input name="next_follow_up" type="date"></label>
    <label>Notes<textarea name="notes" rows="4" maxlength="5000"></textarea></label>
    <p id="error" role="alert"></p>
    <div class="actions">
      <button type="button" id="delete" class="danger">Delete</button>
      <span class="spacer"></span>
      <button type="button" id="cancel">Cancel</button>
      <button type="submit" id="save">Save</button>
    </div>
  </form>
</dialog>
<script src="/app.js"></script>
</body>
</html>
"""

APP_CSS = """
*{box-sizing:border-box}
body{margin:0;font:14px/1.4 system-ui,sans-serif;background:#f4f5f7;color:#172b4d}
header{display:flex;gap:10px;align-items:center;flex-wrap:wrap;padding:10px 16px;background:#fff;border-bottom:1px solid #dfe1e6}
h1{font-size:18px;margin:0 8px 0 0}
#search{flex:1;min-width:200px;padding:7px 10px;border:1px solid #c1c7d0;border-radius:6px}
#stats{font-size:13px;color:#5e6c84}
button,.btn{padding:7px 12px;border:1px solid #c1c7d0;border-radius:6px;background:#fff;cursor:pointer;font:inherit}
button:hover,.btn:hover{background:#f4f5f7}
#new,#save{background:#0052cc;border-color:#0052cc;color:#fff}
.danger{color:#bf2600;border-color:#ffbdad}
main{display:grid;grid-template-columns:repeat(6,minmax(210px,1fr));gap:10px;padding:14px;overflow-x:auto;align-items:start}
.col{background:#ebecf0;border-radius:8px;padding:8px;min-height:120px}
.col.over{outline:2px dashed #0052cc}
.col h2{font-size:12px;text-transform:uppercase;letter-spacing:.04em;margin:2px 4px 8px;color:#5e6c84;display:flex;justify-content:space-between}
.card{background:#fff;border-radius:6px;padding:8px 10px;margin-bottom:8px;box-shadow:0 1px 2px #091e4240;cursor:grab}
.card .name{font-weight:600}
.card .meta{color:#5e6c84;font-size:12px}
.card .due{color:#bf2600;font-weight:600}
dialog{border:0;border-radius:10px;padding:18px;width:min(460px,94vw);box-shadow:0 10px 40px #0004}
dialog::backdrop{background:#0006}
dialog form{display:grid;gap:8px}
dialog h2{margin:0 0 4px}
dialog label{display:grid;gap:3px;font-size:12px;color:#5e6c84}
dialog input,dialog select,dialog textarea{padding:7px 9px;border:1px solid #c1c7d0;border-radius:6px;font:inherit;color:#172b4d}
.actions{display:flex;gap:8px;margin-top:6px}
.spacer{flex:1}
#error{color:#bf2600;margin:0;min-height:1em}
"""

APP_JS = r"""
(() => {
  "use strict";
  const STAGES = ["new", "contacted", "qualified", "proposal", "won", "lost"];
  const $ = (s) => document.querySelector(s);
  let leads = [];
  let editing = null;
  let token = null;
  try { token = sessionStorage.getItem("crm-token"); } catch (e) { /* storage unavailable */ }

  async function api(path, opts = {}) {
    const headers = Object.assign({}, opts.headers || {});
    if (token) headers["Authorization"] = "Bearer " + token;
    if (opts.json !== undefined) { headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(opts.json); }
    const res = await fetch(path, Object.assign({}, opts, { headers }));
    if (res.status === 401) {
      token = window.prompt("This CRM is protected. Enter the access token:") || "";
      try { sessionStorage.setItem("crm-token", token); } catch (e) { /* ignore */ }
      if (token) return api(path, opts);
    }
    return res;
  }

  const money = (v) => new Intl.NumberFormat(undefined, { maximumFractionDigits: 0 }).format(v || 0);
  const today = () => new Date().toISOString().slice(0, 10);
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };

  async function load() {
    const q = $("#search").value.trim();
    const res = await api("/api/leads" + (q ? "?q=" + encodeURIComponent(q) : ""));
    leads = res.ok ? await res.json() : [];
    render();
    const s = await api("/api/stats");
    if (s.ok) {
      const st = await s.json();
      $("#stats").textContent = "Open pipeline: " + money(st.open_value) + " | Won: " + money(st.won_value) + " | Follow-ups due: " + st.due;
    }
  }

  function render() {
    const board = $("#board");
    board.replaceChildren();
    for (const stage of STAGES) {
      const col = el("section", "col");
      col.dataset.stage = stage;
      const items = leads.filter((l) => l.stage === stage);
      const h = el("h2");
      h.append(el("span", "", stage), el("span", "", String(items.length)));
      col.append(h);
      col.addEventListener("dragover", (e) => { e.preventDefault(); col.classList.add("over"); });
      col.addEventListener("dragleave", () => col.classList.remove("over"));
      col.addEventListener("drop", async (e) => {
        e.preventDefault(); col.classList.remove("over");
        const id = e.dataTransfer.getData("text/plain");
        if (id) { await api("/api/leads/" + encodeURIComponent(id), { method: "PATCH", json: { stage } }); load(); }
      });
      for (const l of items) col.append(card(l));
      board.append(col);
    }
  }

  function card(l) {
    const c = el("article", "card");
    c.draggable = true;
    c.addEventListener("dragstart", (e) => e.dataTransfer.setData("text/plain", String(l.id)));
    c.addEventListener("click", () => openDialog(l));
    c.append(el("div", "name", l.name));
    const sub = [l.company, l.value ? money(l.value) : ""].filter(Boolean).join(" | ");
    if (sub) c.append(el("div", "meta", sub));
    if (l.next_follow_up) {
      const overdue = l.next_follow_up <= today() && l.stage !== "won" && l.stage !== "lost";
      c.append(el("div", "meta" + (overdue ? " due" : ""), "Follow up: " + l.next_follow_up));
    }
    return c;
  }

  function openDialog(lead) {
    editing = lead || null;
    const f = $("#form");
    f.reset();
    $("#error").textContent = "";
    $("#dlg-title").textContent = lead ? "Edit lead" : "New lead";
    $("#delete").hidden = !lead;
    const sel = f.elements.stage;
    if (!sel.options.length) for (const s of STAGES) sel.add(new Option(s, s));
    const data = lead || { stage: "new" };
    for (const k of ["name", "email", "phone", "company", "source", "value", "stage", "next_follow_up", "notes"]) f.elements[k].value = data[k] === undefined || data[k] === null ? "" : data[k];
    $("#dlg").showModal();
  }

  $("#form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = Object.fromEntries(new FormData($("#form")).entries());
    const res = editing
      ? await api("/api/leads/" + editing.id, { method: "PATCH", json: payload })
      : await api("/api/leads", { method: "POST", json: payload });
    if (res.ok) { $("#dlg").close(); load(); }
    else { const err = await res.json().catch(() => ({})); $("#error").textContent = err.error || "Could not save"; }
  });
  $("#cancel").addEventListener("click", () => $("#dlg").close());
  $("#delete").addEventListener("click", async () => {
    if (editing && window.confirm("Delete this lead permanently?")) { await api("/api/leads/" + editing.id, { method: "DELETE" }); $("#dlg").close(); load(); }
  });
  $("#new").addEventListener("click", () => openDialog(null));
  $("#search").addEventListener("input", () => { clearTimeout(window.__t); window.__t = setTimeout(load, 200); });
  $("#export").addEventListener("click", async () => {
    const res = await api("/api/export.csv");
    if (!res.ok) return;
    const url = URL.createObjectURL(await res.blob());
    const a = document.createElement("a"); a.href = url; a.download = "leads.csv"; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
  $("#import").addEventListener("change", async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    const res = await api("/api/import", { method: "POST", body: await file.text(), headers: { "Content-Type": "text/csv" } });
    const out = res.ok ? await res.json() : { created: 0, errors: ["Import failed"] };
    window.alert("Imported " + out.created + " lead(s)." + (out.errors.length ? "\n\nSkipped:\n" + out.errors.slice(0, 10).join("\n") : ""));
    e.target.value = "";
    load();
  });
  load();
})();
"""
