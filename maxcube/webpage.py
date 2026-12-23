"""The plugin's web page for pairing, rooms and settings, and the small page it puts in Domoticz's Custom menu."""

PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>MAX! rooms and devices</title>
<style>
  :root { --bg:#f6f7f9; --card:#fff; --ink:#1d2330; --muted:#5d6675; --line:#dfe3ea; --accent:#2f6fde;
          --warn:#a65a00; --warnbg:#fff3e0; --bad:#b3261e; --badbg:#fdecea; --ok:#1e7a3c; }
  @media (prefers-color-scheme: dark) {
    :root { --bg:#14171c; --card:#1d2128; --ink:#e7eaf0; --muted:#9aa3b2; --line:#2d333d; --accent:#6d9cf0;
            --warn:#f0b35a; --warnbg:#3a2c16; --bad:#f28b82; --badbg:#3c1f1d; --ok:#7bd88f; }
  }
  * { box-sizing: border-box; }
  body { margin:0; font:15px/1.45 system-ui, sans-serif; background:var(--bg); color:var(--ink); }
  header { padding:16px 20px; border-bottom:1px solid var(--line); background:var(--card); display:flex; gap:20px; align-items:center; flex-wrap:wrap; }
  h1 { font-size:18px; margin:0; font-weight:600; }
  main { max-width:980px; margin:0 auto; padding:16px 20px 40px; }
  .meter { display:flex; align-items:center; gap:8px; color:var(--muted); font-size:13px; }
  .bar { width:140px; height:8px; border-radius:4px; background:var(--line); position:relative; overflow:hidden; }
  .bar span { position:absolute; inset:0 auto 0 0; background:var(--accent); border-radius:4px; }
  .bar i { position:absolute; top:0; bottom:0; width:2px; background:var(--muted); }
  section { background:var(--card); border:1px solid var(--line); border-radius:8px; margin:14px 0; }
  section > h2 { font-size:15px; margin:0; padding:10px 14px; border-bottom:1px solid var(--line); display:flex; justify-content:space-between; align-items:center; gap:8px; }
  table { width:100%; border-collapse:collapse; }
  td { padding:8px 14px; border-top:1px solid var(--line); vertical-align:middle; }
  tr:first-child td { border-top:0; }
  .muted { color:var(--muted); font-size:13px; }
  .rf { font-family:ui-monospace, monospace; font-size:12px; color:var(--muted); }
  .note { display:inline-block; font-size:12px; padding:1px 7px; border-radius:10px; background:var(--warnbg); color:var(--warn); margin:2px 4px 2px 0; }
  .note.bad { background:var(--badbg); color:var(--bad); }
  .actions { text-align:right; white-space:nowrap; }
  button { font:inherit; font-size:13px; padding:4px 10px; border-radius:6px; border:1px solid var(--line); background:var(--card); color:var(--ink); cursor:pointer; }
  button:hover { border-color:var(--accent); }
  button.primary { background:var(--accent); border-color:var(--accent); color:#fff; }
  button.danger { color:var(--bad); }
  button:disabled { opacity:.5; cursor:default; }
  .job { padding:12px 14px; }
  .job ol { margin:8px 0 0; padding-left:20px; }
  .job li.done { color:var(--ok); } .job li.busy, .job li.waiting { font-weight:600; } .job li.todo { color:var(--muted); }
  .big { font-size:17px; font-weight:600; }
  form.pair { padding:12px 14px; display:flex; gap:10px; flex-wrap:wrap; align-items:end; }
  label { display:flex; flex-direction:column; font-size:13px; color:var(--muted); gap:3px; }
  input, select { font:inherit; padding:5px 8px; border-radius:6px; border:1px solid var(--line); background:var(--bg); color:var(--ink); }
  .error { color:var(--bad); padding:0 14px 10px; }
  .help { padding:0 14px 12px; color:var(--muted); font-size:13px; }
  dialog { border:1px solid var(--line); border-radius:10px; background:var(--card); color:var(--ink); padding:0; width:min(860px, 96vw); max-height:92vh; }
  dialog::backdrop { background:rgba(0,0,0,.45); }
  dialog h2 { font-size:16px; margin:0; padding:12px 16px; border-bottom:1px solid var(--line); display:flex; justify-content:space-between; align-items:center; position:sticky; top:0; background:var(--card); z-index:1; }
  fieldset { border:0; border-top:1px solid var(--line); margin:0; padding:12px 16px; }
  legend { font-weight:600; padding:0; float:left; width:100%; margin-bottom:8px; }
  .row { display:flex; gap:12px; flex-wrap:wrap; align-items:end; clear:both; }
  .row + .row { margin-top:10px; }
  .warnline { color:var(--warn); font-size:13px; margin:6px 0 0; clear:both; }
  .day { display:grid; grid-template-columns:96px 1fr; gap:6px 12px; align-items:start; padding:8px 0; border-top:1px dashed var(--line); clear:both; }
  .day:first-of-type { border-top:0; }
  .daybar { display:flex; height:18px; border-radius:4px; overflow:hidden; gap:2px; margin-bottom:6px; }
  .daybar span { font-size:11px; line-height:18px; text-align:center; color:#1d2330; overflow:hidden; white-space:nowrap; }
  .points { display:flex; flex-wrap:wrap; gap:6px 10px; align-items:center; }
  .point { display:flex; gap:4px; align-items:center; font-size:13px; color:var(--muted); }
  .point select, .point input { padding:2px 4px; font-size:13px; }
  .tiny { padding:1px 7px; font-size:12px; }
  .daytools { display:flex; gap:6px; flex-wrap:wrap; margin-top:4px; }
  .connstatus { padding:12px 16px 4px; font-size:14px; }
  .connstatus .ok { color:#1a7f37; font-weight:600; } .connstatus .bad { color:#b42318; font-weight:600; }
  .term { background:#0f1419; color:#c9d1d9; font:12px/1.5 Consolas, "Cascadia Mono", Menlo, monospace; height:340px;
          overflow:auto; margin:8px 16px 6px; padding:8px 10px; border-radius:6px; }
  .term div { white-space:nowrap; overflow:hidden; text-overflow:ellipsis; cursor:pointer; }
  .term div.open { white-space:pre-wrap; word-break:break-all; }
  .term .t { color:#6e7681; } .term .out { color:#79c0ff; } .term .in { color:#a5d6a7; } .term .ev { color:#d2a8ff; }
  .term .m { color:#8b949e; display:inline-block; min-width:25ch; }
</style>
</head>
<body>
<header>
  <h1>MAX! rooms and devices</h1>
  <div class="meter" title="The Cube may transmit 1% of the time (36 s an hour). Changes pause above the mark.">
    Radio time used <div class="bar"><span id="duty"></span><i id="dutymark"></i></div> <b id="dutytext">?</b>
  </div>
  <div class="muted" id="updated"></div>
</header>
<main>
  <section id="jobbox" hidden></section>
  <section id="lostbox" hidden></section>
  <section>
    <h2>Pair a new device</h2>
    <form class="pair" id="pairform">
      <label>Room <select id="pairroom"></select></label>
      <label id="newroomlabel" hidden>New room name <input id="newroom" maxlength="40"></label>
      <label>Device name <input id="pairname" maxlength="40" placeholder="for example: window"></label>
      <button class="primary" id="pairbutton">Start pairing (60 s)</button>
    </form>
    <div class="help">Start pairing here first, then put the device in pairing mode within 60 seconds (radiator
      thermostat: hold the Boost button for 3 seconds until a countdown appears; other devices: see their manual).
      Each other device in the room costs two radio commands, plus one for the room.</div>
    <div class="error" id="pairerror"></div>
  </section>
  <section id="housebox" hidden></section>
  <div id="rooms"></div>
  <section id="connbox">
    <h2><span>Connection to the Cube</span><label class="muted" style="font-weight:normal;font-size:13px;display:flex;flex-direction:row;align-items:center;gap:6px"><input type="checkbox" id="termpause"> pause</label></h2>
    <div class="connstatus" id="connstatus">…</div>
    <div class="term" id="term"></div>
    <div class="help" style="padding-top:0">Everything sent to the Cube (<span style="color:#1f6feb">&gt;</span>) and received from it
      (<span style="color:#1a7f37">&lt;</span>) in the last 5 minutes. Click a line to see it whole.</div>
  </section>
</main>
<dialog id="settings"></dialog>
<script>
const $ = id => document.getElementById(id);
const esc = s => String(s).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
let state = null, timer = null;

async function api(path, body) {
  const r = await fetch(path, body ? {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)} : {cache: "no-store"});
  return r.json();
}
async function act(body) {
  const r = await api("api/action", body);
  if (r.error) alert(r.error);
  refresh();
}
function values(v) {
  const parts = [];
  if (v.actual_temperature !== undefined) parts.push(v.actual_temperature + " °C");
  if (v.target_temperature !== undefined) parts.push("set " + v.target_temperature + " °C");
  if (v.valve_position !== undefined) parts.push("valve " + v.valve_position + "%");
  return parts.join(" · ");
}
function roomNames() { return state.rooms.map(r => r.name); }
function askRoom(current) {
  const name = prompt("Room (an existing one: " + roomNames().join(", ") + "; or a new name):", current || "");
  return name && name.trim() ? name.trim() : null;
}
function restoreTitle(d) {
  return "Pair it again (put it in pairing mode when asked); its room and links come back, and its settings "
    + (d.saved ? "from the backup of " + d.saved : "from the other thermostats of its room") + ".";
}
function renderLost(busy) {
  const lost = state.rooms.flatMap(r => r.devices.filter(d => !d.paired).map(d => [r, d]));
  const box = $("lostbox");
  box.hidden = !lost.length;
  if (!lost.length) return;
  box.innerHTML = "<h2><span>The Cube has forgotten " + (lost.length === 1 ? "1 device" : lost.length + " devices") + "</span></h2>"
    + "<div class='help'>This happens when the Cube restarts or loses power. The devices themselves are fine. Restore them one at a time: "
    + "click Restore, walk to the device and put it in pairing mode within 60 seconds (radiator thermostat: hold Boost for 3 seconds until a countdown appears;"
    + " other devices: see their manual). Its name, room, links and settings come back; the Domoticz devices and their history stay.</div><table>"
    + lost.map(([r, d]) => "<tr><td><div>" + esc(d.name || "(no name)") + "</div><div class='muted'>" + esc(r.name) + " · " + esc(d.typeName)
      + " · <span class='rf'>" + d.rf + "</span></div></td><td class='muted'>" + esc(d.saved ? "settings from the backup of " + d.saved : "no backup of its settings: gets those of its room")
      + "</td><td class='actions'><button class='primary' data-act='repair' data-rf='" + d.rf + "'" + (busy ? " disabled" : "") + ">Restore</button></td></tr>").join("")
    + "</table>";
}
function deviceRow(d, busy) {
  const notes = d.notes.map(n => '<span class="note' + (/not paired|no radio|sends no data/.test(n) ? " bad" : "") + '">' + esc(n) + "</span>").join("");
  const actions = [];
  if (!d.paired && d.room !== null) actions.push('<button class="primary" data-act="repair" data-rf="' + d.rf + '" title="' + esc(restoreTitle(d)) + '">Restore</button>');
  if (d.wrongRoom) actions.push('<button class="primary" data-act="fixroom" data-rf="' + d.rf + '" title="The device itself has another room number than this room, so messages for that other room also reach it. One radio message gives it this room again.">Fix room</button>');
  if (d.room !== null) actions.push('<button data-act="rename" data-rf="' + d.rf + '">Rename</button>');
  if (d.paired) actions.push('<button data-act="move" data-rf="' + d.rf + '">' + (d.room === null ? "Give a room" : "Move") + "</button>");
  actions.push('<button class="danger" data-act="remove" data-rf="' + d.rf + '">Remove</button>');
  return "<tr><td><div>" + esc(d.name || "(no name)") + "</div><div class='muted'>" + esc(d.typeName) + " · <span class='rf'>" + d.rf + "</span></div></td>"
    + "<td class='muted'>" + esc(values(d.values)) + "</td><td>" + notes + "</td>"
    + "<td class='actions'>" + actions.join(" ").replace(/<button/g, busy ? "<button disabled" : "<button") + "</td></tr>";
}
function render() {
  const busy = !!state.job;
  const duty = state.duty;
  $("duty").style.width = (duty === null ? 0 : Math.min(100, duty)) + "%";
  $("dutymark").style.left = state.dutyPause + "%";
  $("dutytext").textContent = duty === null ? "?" : duty + "%";
  $("updated").textContent = "updated " + new Date().toLocaleTimeString();

  const job = state.job || state.last;
  const box = $("jobbox");
  if (job) {
    box.hidden = false;
    let head = "";
    if (job.pairing) head = "<div class='big'>Press the pairing button of the device now — " + job.pairingLeft + " s left</div>";
    else if (!job.result && job.waiting) head = "<div class='big'>" + (job.waitReason === "confirm"
      ? "Waiting for the devices to confirm (" + job.waiting + " s)" : "Waiting " + Math.ceil(job.waiting / 60) + " min for radio time") + "</div>";
    const result = job.result ? " — " + ({done: "finished", failed: "failed", cancelled: "stopped"}[job.result] || job.result) : " — running";
    box.innerHTML = "<h2><span>" + esc(job.title) + result + "</span>"
      + (state.job ? "<button id='cancel'>Stop after this step</button>" : "<button id='hidejob'>Close</button>") + "</h2>"
      + "<div class='job'>" + head + "<ol>" + job.steps.map(s => "<li class='" + s.state + "'>" + esc(s.text) + "</li>").join("") + "</ol>"
      + (job.log.length ? "<div class='muted' style='margin-top:8px'>" + job.log.map(esc).join("<br>") + "</div>" : "") + "</div>";
    if ($("cancel")) $("cancel").onclick = () => api("api/cancel", {}).then(refresh);
    if ($("hidejob")) $("hidejob").onclick = () => { state.last = null; box.hidden = true; api("api/forget", {}); };
  } else box.hidden = true;

  renderLost(busy);
  renderHouse(busy);
  renderConnection();
  const sel = $("pairroom"), keep = sel.value;
  sel.innerHTML = state.rooms.map(r => "<option>" + esc(r.name) + "</option>").join("") + "<option value='__new'>New room…</option>";
  if (keep) sel.value = keep;
  $("newroomlabel").hidden = sel.value !== "__new";
  $("pairbutton").disabled = busy;

  let html = "";
  for (const room of state.rooms) {
    html += "<section><h2><span>" + esc(room.name) + "</span><span>"
      + (room.settings ? "<button data-act='settings' data-room='" + room.id + "'>Settings</button> " : "")
      + "<button data-act='renameroom' data-room='" + room.id + "'" + (busy ? " disabled" : "") + ">Rename room</button></span></h2>"
      + (room.settings ? "<div class='help' style='padding-top:8px'>" + esc(summary(room.settings)) + "</div>" : "") + "<table>"
      + (room.devices.length ? room.devices.map(d => deviceRow(d, busy)).join("") : "<tr><td class='muted'>No devices</td></tr>") + "</table></section>";
  }
  if (state.unassigned.length) {
    html += "<section><h2>Paired with the Cube, but in no room</h2><div class='help'>Often devices that no longer exist; remove them, or give them a room.</div><table>"
      + state.unassigned.map(d => deviceRow(d, busy)).join("") + "</table></section>";
  }
  $("rooms").innerHTML = html;
}
// --- connection status and traffic ---------------------------------------------------------------
function ago(s) { return s < 90 ? s + " s ago" : s < 5400 ? Math.round(s / 60) + " min ago" : Math.round(s / 3600) + " h ago"; }
function renderConnection() {
  const c = state.connection;
  if (!c) return;
  const mode = {Permanent: "Stay connected", Periodic: "Connect for every update", Off: "Off"}[c.mode] || c.mode;
  let health;
  if (c.failures) health = "<span class='bad'>no answer</span> since " + ago(c.lastRead) + (c.error ? ": " + esc(c.error) : "");
  else if (c.frozen) health = "<span class='bad'>the Cube passes on the same data</span> (" + esc(c.frozen) + ")";
  else health = "<span class='ok'>working</span> · last read " + ago(c.lastRead);
  $("connstatus").innerHTML = health + "<br><span class='muted'>Cube " + esc(c.address || "not found yet") + (c.serial ? " (" + esc(c.serial) + ")" : "")
    + (c.found ? ", found on the network" : "") + " · " + esc(mode) + (c.mode === "Permanent" ? (c.open ? ", connection open" : ", connection closed") : "")
    + " · reads every " + (c.interval >= 120 ? c.interval / 60 + " min" : c.interval + " s") + "</span>";
}
const MEANING = {"H:": "about the Cube", "M:": "room list", "C:": "record of a device", "L:": "status of all devices", "A:": "done",
  "N:": "pairing result", "l:": "ask for the status", "s:": "radio message", "q:": "close the connection", "n:": "start pairing",
  "m:": "save the room list", "t:": "remove a device"};
function meaning(dir, text) {
  const k = text.slice(0, 2);
  if (k === "S:") {
    const f = text.slice(2).split(",");
    return "radio time used " + parseInt(f[0], 16) + "%, " + (f[1] === "1" ? "REFUSED" : "accepted");
  }
  if (k === "C:" && state) {
    const rf = text.slice(2, 8).toUpperCase(), d = state.rooms.flatMap(r => r.devices).concat(state.unassigned).find(x => x.rf === rf);
    return "record of " + (d && d.name ? d.name.trim() : rf);
  }
  return MEANING[k] || "";
}
let traffic = [], trafficSeq = 0;
const opened = new Set();
async function pollTraffic() {
  try {
    const r = await api("api/traffic?after=" + trafficSeq);
    if (r.reset) traffic = [];
    traffic = traffic.concat(r.entries);
    trafficSeq = r.seq;
    const cutoff = Date.now() / 1000 - 300;
    traffic = traffic.filter(e => e[1] >= cutoff);
    if (!$("termpause").checked) renderTraffic();
  } catch (e) { /* the plugin may be restarting */ }
  setTimeout(pollTraffic, 3000);
}
function renderTraffic() {
  const box = $("term"), atEnd = box.scrollHeight - box.scrollTop - box.clientHeight < 30;
  box.innerHTML = traffic.map(([n, t, dir, text]) => {
    const time = new Date(t * 1000).toLocaleTimeString([], {hour12: false}) + "." + String(Math.floor(t * 1000) % 1000).padStart(3, "0");
    const cls = dir === ">" ? "out" : dir === "<" ? "in" : "ev", m = dir === "*" ? "" : meaning(dir, text);
    return "<div data-n='" + n + "'" + (opened.has(n) ? " class='open'" : "") + "><span class='t'>" + time + "</span> <span class='" + cls + "'>"
      + (dir === "*" ? "·" : esc(dir)) + "</span> " + (dir === "*" ? "" : "<span class='m'>" + esc(m) + "</span> ") + "<span class='" + cls + "'>" + esc(text) + "</span></div>";
  }).join("") || "<span class='m'>Nothing in the last 5 minutes yet.</span>";
  if (atEnd) box.scrollTop = box.scrollHeight;
}
$("term").onclick = e => {
  const line = e.target.closest("div[data-n]"); if (!line) return;
  const n = +line.dataset.n;
  opened.has(n) ? opened.delete(n) : opened.add(n);
  line.classList.toggle("open");
};
$("termpause").onchange = () => { if (!$("termpause").checked) renderTraffic(); };

async function refresh() {
  clearTimeout(timer);
  try { state = await api("api/state"); render(); } catch (e) { $("updated").textContent = "no answer from the plugin"; }
  timer = setTimeout(refresh, state && state.job ? 1500 : 15000);
}
$("pairroom").onchange = () => { $("newroomlabel").hidden = $("pairroom").value !== "__new"; };
$("pairform").onsubmit = e => {
  e.preventDefault();
  const room = $("pairroom").value === "__new" ? $("newroom").value.trim() : $("pairroom").value;
  $("pairerror").textContent = room ? "" : "Choose a room";
  if (room) act({action: "pair", room: room, name: $("pairname").value.trim()});
};
$("lostbox").onclick = e => {
  const b = e.target.closest("button");
  if (b && b.dataset.act === "repair") act({action: "pair", rf: b.dataset.rf});
};
$("rooms").onclick = e => {
  const b = e.target.closest("button"); if (!b) return;
  const rf = b.dataset.rf, all = state.rooms.flatMap(r => r.devices).concat(state.unassigned);
  const d = all.find(x => x.rf === rf);
  if (b.dataset.act === "repair") act({action: "pair", rf: rf});
  if (b.dataset.act === "fixroom") act({action: "fix_room", rf: rf});
  if (b.dataset.act === "rename") { const n = prompt("New name for " + d.name + ":", d.name); if (n && n.trim()) act({action: "rename", rf: rf, name: n.trim()}); }
  if (b.dataset.act === "move") { const r = askRoom(); if (r) act({action: "room", rf: rf, room: r}); }
  if (b.dataset.act === "remove" && confirm("Remove " + (d.name || rf) + " from the Cube? It must be paired again to use it."))
    act({action: "remove", rf: rf, reachable: !d.notes.some(n => /sends no data|not paired|first report/.test(n))});
  if (b.dataset.act === "settings") openSettings(+b.dataset.room);
  if (b.dataset.act === "renameroom") {
    const room = state.rooms.find(r => r.id == b.dataset.room);
    const n = prompt("New name for room " + room.name + ":", room.name);
    if (n && n.trim()) act({action: "rename_room", room: room.id, name: n.trim()});
  }
};
// --- settings of a room ---------------------------------------------------------------------------
const ORDER = [2, 3, 4, 5, 6, 0, 1];  // Monday first; the MAX! system counts from Saturday (0)
const hhmm = m => String(Math.floor(m / 60)).padStart(2, "0") + ":" + String(m % 60).padStart(2, "0");
const toMin = t => { const [h, m] = t.split(":").map(Number); return h * 60 + m; };
function opts(list, selected, fmt) {
  return list.map(v => "<option value='" + v + "'" + (v == selected ? " selected" : "") + ">" + (fmt ? fmt(v) : v) + "</option>").join("");
}
function range(a, b, step) { const r = []; for (let v = a; v <= b + 1e-9; v += step) r.push(Math.round(v * 10) / 10); return r; }
const TEMPS = range(4.5, 30.5, 0.5);
const tempName = t => t == 4.5 ? "off (4.5)" : t == 30.5 ? "on (30.5)" : t.toFixed(1);
function summary(st) {
  const parts = ["comfort " + st.comfort + " °C", "eco " + st.eco + " °C"];
  if (st.windowTemperature !== null) parts.push("open window " + st.windowTemperature + " °C");
  if (st.descaleDay !== null) parts.push("descaling " + state.days[st.descaleDay] + " " + st.descaleHour + ":00");
  return parts.join(" · ");
}
function color(t) {  // one warm hue, lighter for cooler
  const f = Math.max(0, Math.min(1, (t - 5) / 20));
  return "hsl(24, 85%, " + Math.round(88 - f * 40) + "%)";
}
function dayBar(points) {
  let from = 0;
  return "<div class='daybar'>" + points.map(([t, until]) => {
    const w = (until - from) / 14.4, title = hhmm(from) + "–" + hhmm(until) + "  " + t + " °C";
    from = until;
    return "<span style='width:" + w + "%;background:" + color(t) + "' title='" + title + "'>" + (w > 9 ? t : "") + "</span>";
  }).join("") + "</div>";
}

function valveFields(p, st) {
  return "<label>Boost time <select id='" + p + "bm'>" + opts(state.boostMinutes, st.boostMinutes, v => v + " min") + "</select></label>"
    + "<label>Boost valve <select id='" + p + "bv'>" + opts(range(0, 100, 5), st.boostValve, v => v + "%") + "</select></label>"
    + "<label>Descaling on <select id='" + p + "dd'>" + ORDER.map(i => "<option value='" + i + "'" + (i == st.descaleDay ? " selected" : "") + ">" + state.days[i] + "</option>").join("") + "</select></label>"
    + "<label>at <select id='" + p + "dh'>" + opts(range(0, 23, 1), st.descaleHour, v => String(v).padStart(2, "0") + ":00") + "</select></label>"
    + "<label>Max valve <select id='" + p + "mv'>" + opts(range(0, 100, 5), Math.round(st.maxValve / 5) * 5, v => v + "%") + "</select></label>"
    + "<label>Valve offset <select id='" + p + "vo'>" + opts(range(0, 100, 5), Math.round(st.valveOffset / 5) * 5, v => v + "%") + "</select></label>";
}
function valveValues(p) {
  return {boostMinutes: +$(p + "bm").value, boostValve: +$(p + "bv").value, descaleDay: +$(p + "dd").value, descaleHour: +$(p + "dh").value,
          maxValve: +$(p + "mv").value, valveOffset: +$(p + "vo").value};
}
const VALVE_NAMES = {boostMinutes: "boost time", boostValve: "boost valve", descaleDay: "descaling day", descaleHour: "descaling hour",
                     maxValve: "max valve", valveOffset: "valve offset"};
function renderHouse(busy) {
  const box = $("housebox"), st = state.house;
  box.hidden = !st;
  if (!st) return;
  if (box.dataset.dirty) { if ($("save_house")) $("save_house").disabled = busy; return; }  // keep a choice being made
  const differs = st.differs.filter(k => k in VALVE_NAMES).map(k => VALVE_NAMES[k]);
  box.innerHTML = "<h2><span>All radiator thermostats</span></h2><div style='padding:12px 16px'><div class='help' style='padding:0 0 8px'>"
    + "Now: descaling every " + esc(state.days[st.descaleDay]) + " at " + String(st.descaleHour).padStart(2, "0") + ":00 · boost " + st.boostMinutes + " min at " + st.boostValve
    + "% · valve " + st.valveOffset + "–" + st.maxValve + "% (" + st.radiators + " radiator thermostats)"
    + (differs.length ? "<br><span class='warnline'>They differ in: " + esc(differs.join(", ")) + ". Saving makes them all the same.</span>" : "") + "</div>"
    + "<div class='row'>" + valveFields("hv_", st) + "<button class='primary' id='save_house'" + (busy ? " disabled" : "") + ">Save for all</button></div>"
    + "<div class='muted' style='margin-top:6px'>Descaling: once a week each valve opens and closes fully, so that it does not get stuck; best at a time nobody needs heat."
    + " Max valve limits how far a valve opens; valve offset keeps it a little open. Costs one radio message per room.</div></div>";
  box.querySelectorAll("select").forEach(el => el.onchange = () => { box.dataset.dirty = "1"; });
  $("save_house").onclick = () => {
    if (state.job) { alert("Another change is still running; wait until it has finished."); return; }
    if (!confirm("Send these settings to all " + st.radiators + " radiator thermostats?")) return;
    delete box.dataset.dirty;
    act(Object.assign({action: "valve", room: "all"}, valveValues("hv_")));
  };
}

let editing = null;  // {room, week}
function openSettings(roomId) {
  const room = state.rooms.find(r => r.id === roomId), st = room.settings;
  editing = {room: room, week: JSON.parse(JSON.stringify(st.week || []))};
  const thermostats = room.devices.filter(d => d.settings);
  const radiators = thermostats.filter(d => d.type === 1 || d.type === 2);
  const walls = thermostats.filter(d => d.type === 3);
  const differs = st.differs.length ? "<p class='warnline'>The thermostats in this room differ in: " + esc(st.differs.join(", ")) + ". Saving makes them the same.</p>" : "";
  let html = "<h2><span>Settings of " + esc(room.name) + "</span><button id='closeset'>Close</button></h2>" + (differs ? "<div style='padding:0 16px'>" + differs + "</div>" : "");
  html += "<fieldset><legend>Temperatures</legend><div class='row'>"
    + "<label>Comfort <select id='s_comfort'>" + opts(TEMPS, st.comfort, tempName) + "</select></label>"
    + "<label>Eco <select id='s_eco'>" + opts(TEMPS, st.eco, tempName) + "</select></label>"
    + "<label>Maximum <select id='s_max'>" + opts(TEMPS, st.max, tempName) + "</select></label>"
    + "<label>Minimum <select id='s_min'>" + opts(TEMPS, st.min, tempName) + "</select></label>"
    + "<label>Open window <select id='s_wt'>" + opts(TEMPS, st.windowTemperature ?? 12, tempName) + "</select></label>"
    + "<label>for (min) <select id='s_wm'>" + opts(range(0, 60, 5), st.windowMinutes ?? 15) + "</select></label>"
    + "<button class='primary' id='save_temps'>Save</button></div>"
    + "<div class='muted' style='margin-top:6px'>Open window: the temperature while a window contact reports an open window, or when a thermostat sees the temperature drop suddenly.</div></fieldset>";
  html += "<fieldset><legend>Week program</legend><div id='week'></div><div class='row'><button class='primary' id='save_week'>Save week program</button>"
    + "<span class='muted' id='weekcost'></span></div></fieldset>";
  if (radiators.length) html += "<fieldset><legend>Radiator thermostats</legend><div class='row'>" + valveFields("s_", st) + "</div><div class='row'><label style='flex-direction:row;align-items:center;gap:6px'><input type='checkbox' id='s_allv'> for all rooms</label>"
    + "<button class='primary' id='save_valve'>Save</button></div>"
    + "<div class='muted' style='margin-top:6px'>Descaling: once a week the valve opens and closes fully, so that it does not get stuck. Max valve limits how far it opens; valve offset keeps it a little open.</div></fieldset>";
  html += "<fieldset><legend>Thermostats</legend>" + thermostats.map(d =>
      "<div class='row' style='align-items:center'><span style='min-width:200px'>" + esc(d.name) + " <span class='muted'>" + esc(d.typeName) + "</span></span>"
      + "<label style='flex-direction:row;align-items:center;gap:6px'>Offset <select data-offset='" + d.rf + "'>" + opts(range(-3.5, 3.5, 0.5), d.settings.offset ?? 0, v => (v > 0 ? "+" : "") + v.toFixed(1) + " °C") + "</select></label>"
      + "<button data-saveoffset='" + d.rf + "'>Save offset</button>"
      + (d.type === 3 ? " <button data-display='1' data-rf='" + d.rf + "'>Show measured</button> <button data-display='0' data-rf='" + d.rf + "'>Show setpoint</button>" : "")
      + "</div>").join("")
    + "<div class='muted' style='margin-top:6px'>Offset: added to the temperature the thermostat measures, for a thermostat that reads too warm or too cold.</div></fieldset>";
  const tomorrow = new Date(Date.now() + 7 * 864e5); tomorrow.setHours(18, 0, 0, 0);
  const local = new Date(tomorrow - tomorrow.getTimezoneOffset() * 6e4).toISOString().slice(0, 16);
  html += "<fieldset><legend>Holiday</legend><div class='row'>"
    + "<label>Temperature <select id='h_t'>" + opts(TEMPS, st.eco, tempName) + "</select></label>"
    + "<label>until <input type='datetime-local' id='h_until' step='1800' value='" + local + "'></label>"
    + "<label style='flex-direction:row;align-items:center;gap:6px'><input type='checkbox' id='h_all'> all rooms</label>"
    + "<button class='primary' id='start_holiday'>Start holiday</button><button id='end_holiday'>End holiday</button></div>"
    + "<div class='muted' style='margin-top:6px'>Keeps this temperature until the date and time (whole or half hour), then follows the week program again.</div></fieldset>";
  const dlg = $("settings");
  dlg.innerHTML = html;
  renderWeek();
  dlg.showModal();
  $("closeset").onclick = () => dlg.close();
  $("save_temps").onclick = () => send({action: "temperatures", room: room.id, comfort: +$("s_comfort").value, eco: +$("s_eco").value,
    max: +$("s_max").value, min: +$("s_min").value, windowTemperature: +$("s_wt").value, windowMinutes: +$("s_wm").value},
    "Send the temperatures to " + thermostats.length + " thermostat(s)?");
  $("save_week").onclick = saveWeek;
  if ($("save_valve")) $("save_valve").onclick = () => send(Object.assign({action: "valve", room: $("s_allv").checked ? "all" : room.id}, valveValues("s_")),
    $("s_allv").checked ? "Send these settings to the radiator thermostats of all rooms?" : null);
  $("start_holiday").onclick = () => send({action: "holiday", room: $("h_all").checked ? "all" : room.id, temperature: +$("h_t").value, until: $("h_until").value});
  $("end_holiday").onclick = () => send({action: "holiday_end", room: $("h_all").checked ? "all" : room.id});
  dlg.querySelectorAll("[data-saveoffset]").forEach(b => b.onclick = () => {
    const rf = b.dataset.saveoffset; send({action: "offset", rf: rf, offset: +dlg.querySelector("[data-offset='" + rf + "']").value});
  });
  dlg.querySelectorAll("[data-display]").forEach(b => b.onclick = () => send({action: "display", rf: b.dataset.rf, actual: b.dataset.display === "1"}));
}
function send(body, question) {
  if (state.job) { alert("Another change is still running; wait until it has finished."); return; }
  if (question && !confirm(question)) return;
  $("settings").close();
  act(body);
}
function renderWeek() {
  const w = editing.week, box = $("week");
  if (!w.length) { box.innerHTML = "<div class='muted'>No week program known.</div>"; return; }
  box.innerHTML = ORDER.map(day => {
    const points = w[day];
    let from = 0;
    const rows = points.map(([t, until], i) => {
      const last = i === points.length - 1;
      const html = "<span class='point'>" + hhmm(from) + "–" + (last ? "24:00" : "<input type='time' step='300' data-day='" + day + "' data-i='" + i + "' data-k='u' value='" + hhmm(until) + "'>")
        + " <select data-day='" + day + "' data-i='" + i + "' data-k='t'>" + opts(TEMPS, t, v => v.toFixed(1) + " °C") + "</select>"
        + (points.length > 1 ? "<button class='tiny' title='Remove this period' data-del='" + day + "," + i + "'>×</button>" : "") + "</span>";
      from = until;
      return html;
    }).join("");
    return "<div class='day'><div><b>" + state.days[day] + "</b></div><div>" + dayBar(points) + "<div class='points'>" + rows + "</div>"
      + "<div class='daytools'>" + (points.length < 13 ? "<button class='tiny' data-add='" + day + "'>+ period</button>" : "")
      + "<button class='tiny' data-copy='" + day + ",work'>copy to Mon–Fri</button><button class='tiny' data-copy='" + day + ",weekend'>copy to Sat–Sun</button>"
      + "<button class='tiny' data-copy='" + day + ",all'>copy to every day</button></div></div></div>";
  }).join("");
  const original = editing.room.settings.week, changed = ORDER.filter(d => JSON.stringify(w[d]) !== JSON.stringify(original[d]));
  const messages = changed.reduce((n, d) => n + (w[d].length > 7 ? 2 : 1), 0);
  $("weekcost").textContent = changed.length ? changed.length + " day(s) changed, about " + messages + " radio message(s) per target" : "no changes";
}
$("settings").addEventListener("change", e => {
  const el = e.target; if (!el.dataset.day) return;
  const p = editing.week[+el.dataset.day][+el.dataset.i];
  if (el.dataset.k === "t") p[0] = +el.value;
  else if (el.value) p[1] = Math.round(toMin(el.value) / 5) * 5;
  renderWeek();
});
$("settings").addEventListener("click", e => {
  const b = e.target.closest("button"); if (!b) return;
  const w = editing && editing.week;
  if (b.dataset.add !== undefined) {  // split the longest period in two
    const pts = w[+b.dataset.add]; let best = 0, bestLen = -1, bestFrom = 0, from = 0;
    pts.forEach(([t, u], i) => { if (u - from > bestLen) { best = i; bestLen = u - from; bestFrom = from; } from = u; });
    const mid = Math.round((bestFrom + pts[best][1]) / 2 / 5) * 5;
    if (mid > bestFrom && mid < pts[best][1]) pts.splice(best, 0, [pts[best][0], mid]);
    renderWeek();
  }
  if (b.dataset.del) { const [d, i] = b.dataset.del.split(",").map(Number); const pts = w[d];
    if (i === pts.length - 1) { pts[i - 1][1] = 1440; pts.splice(i, 1); } else pts.splice(i, 1); renderWeek(); }
  if (b.dataset.copy) { const [d, to] = b.dataset.copy.split(","); const days = to === "work" ? [2, 3, 4, 5, 6] : to === "weekend" ? [0, 1] : [0, 1, 2, 3, 4, 5, 6];
    days.forEach(x => { w[x] = JSON.parse(JSON.stringify(w[+d])); }); renderWeek(); }
});
function saveWeek() {
  const w = editing.week;
  for (const day of ORDER) {
    let last = 0;
    for (const [t, u] of w[day]) { if (u <= last) { alert(state.days[day] + ": the times must rise."); return; } last = u; }
  }
  send({action: "week", room: editing.room.id, week: w});
}
refresh();
pollTraffic();
</script>
</body>
</html>
"""

# Put in Domoticz's www/templates, so that it appears in Domoticz's "Custom" menu
MENU_PAGE = """<div style="height:calc(100vh - 140px)">
<p id="maxlink" style="margin:6px 0">MAX! rooms and devices: <a id="maxa" target="_blank">open in a new tab</a>
(only on your own network)</p>
<iframe id="maxframe" style="width:100%;height:100%;border:0"></iframe>
</div>
<script>
(function () {
  function show(url) {
    document.getElementById("maxa").href = url;
    if (location.protocol === "http:") document.getElementById("maxframe").src = url;
    else document.getElementById("maxframe").style.display = "none";
  }
  // The plugin writes the page's address on the local network next to this page
  fetch("templates/MAX.json", {cache: "no-store"}).then(function (r) { return r.json(); })
    .then(function (d) { show(d.url); }).catch(function () { show("http://" + location.hostname + ":PORT/"); });
})();
</script>
"""
