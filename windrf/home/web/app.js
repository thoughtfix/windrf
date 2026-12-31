// WindRF's window. Every part answers through /api/ask, so nothing here knows about radios.
// Keys: arrows move, Enter chooses, Esc goes back, Space switches a part, Alt+number opens a page, Ctrl+` the terminal.

const $ = id => document.getElementById(id);
/** What to call the machine WindRF runs on, by its own name. */
const machine = () => home?.state?.host || "WindRF's machine";
const THEMES = [["amber", "Amber"], ["fstn", "FSTN"], ["matrix", "Matrix"], ["ipod", "iPod"], ["neon", "Neon"]];
const CATS = [["camera", "Cams", "CAM"], ["drone", "Drones", "DRN"], ["hackdev", "Hack", "HAK"], ["attack", "Attacks", "ATK"], ["tracker", "Trackers", "TRK"], ["subghz", "Sub-GHz", "SUB"]];
const CONF = { H: "high", M: "medium", L: "low" }, HEARD = { B: "Bluetooth LE", W: "Wi-Fi", R: "the backpack's RF board" };
const AUTH = ["OPEN", "WEP", "WPA", "WPA2", "WPA/2", "ENT", "WPA3", "WPA2/3", "WAPI", "OWE"];
const WEAK = new Set([0, 1, 2]);
const HEAT = ["#00005f", "#0000ff", "#00afff", "#00ffaf", "#00ff00", "#ffff00", "#ffd700", "#ff8700", "#ff0000"];
const BANDS = [["24", "2.4 GHz", "nrf24"], ["433", "433 MHz", "cc1101"], ["915", "915 MHz", "cc1101"]];

// ---------------------------------------------------------------- small helpers

/** An element. Text is always set as text: names come from strangers. */
function h(tag, how = {}, ...inside) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(how)) {
    if (k.startsWith("on")) e[k] = v;
    else if (k === "class") e.className = v;
    else if (v !== false && v != null) e.setAttribute(k, v === true ? "" : v);
  }
  e.append(...some(inside));
  return e;
}
const some = list => list.flat(Infinity).filter(x => x != null && x !== false);
const put = (e, ...inside) => e.replaceChildren(...some(inside));
const ago = s => s < 60 ? `${Math.max(Math.floor(s), 0)}s` : s < 3600 ? `${Math.floor(s / 60)}m` : `${Math.floor(s / 3600)}h`;
const fromHex = x => new TextDecoder().decode(Uint8Array.from(x.match(/../g) || [], b => parseInt(b, 16))).replace(/\p{C}/gu, "");
const mac = x => /^[0-9a-f]{12}$/.test(x) ? x.match(/../g).join(":") : x;
const clock = t => new Date(t * 1000).toLocaleString([], { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false });

async function call(path, body) {
  const r = await fetch(path, body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (r.status === 401 && path !== "/api/login") { signIn(); throw new Error("signed out"); }
  const out = await r.json();
  if (out.error) throw new Error(out.error);
  return out;
}
const ask = (service, cmd, more = {}) => call("/api/ask", { service, cmd, ...more });

let noteTimer;
function note(text) {
  home.note = text;
  clearTimeout(noteTimer);
  noteTimer = setTimeout(() => { home.note = ""; drawStatus(); }, 6000);
  drawStatus();
}
/** Does something, and shows why not if it fails. */
const attempt = async what => { try { return await what(); } catch (e) { if (e.message !== "signed out") note(e.message); } };

const confirmFirst = (text, yes) => choose(text, [[yes, true]], "No");
/** Asks for one of [text, value, disabled], or false. */
function choose(text, options, no = "Cancel") {
  return new Promise(done => {
    const last = document.activeElement;
    const end = v => { $("cover").hidden = true; $("cover").className = ""; last?.focus?.(); done(v); };
    $("cover").className = "ask";
    put($("cover"), h("div", {}, h("div", {}, text), h("div", { class: "bar" },
      h("button", { onclick: () => end(false), "data-no": true }, no), options.map(([t, v, off]) => h("button", { onclick: () => end(v), disabled: !!off }, t)))));
    $("cover").hidden = false;
    $("cover").querySelector("button").focus();
  });
}

function signIn() {
  if (!$("cover").hidden && $("code")) return;
  const why = h("div", { class: "red" });
  const go = async () => {
    try { await call("/api/login", { key: $("code").value }); location.reload(); } catch (e) { why.textContent = e.message; $("code").select(); }
  };
  $("cover").className = "";
  put($("cover"), h("div", {}, h("h1", {}, "WindRF"), h("div", {}, "Type the four words shown on WindRF's own screen: gear, Remote access."),
    // A handler that gives false would cancel every key, so this one gives nothing.
    h("input", { id: "code", autocomplete: "off", spellcheck: "false", autocapitalize: "off", placeholder: "word-word-word-word", onkeydown: e => { if (e.key === "Enter") go(); } }), h("button", { onclick: go }, "Sign in"), why));
  $("cover").hidden = false;
  $("code").focus();
}

// ---------------------------------------------------------------- state

const home = { state: null, fud: null, note: "" };
const part = name => home.state?.parts.find(p => p.name === name);

async function toggle(name) {
  const p = part(name);
  if (!p || p.busy) return;
  if (!p.on && p.transmits && !await confirmFirst(`${p.title} transmits: ${p.transmits}. Turn it on?`, "Turn on")) return;
  const other = p.on ? [] : home.state.parts.filter(o => o !== p && o.on && o.uses.some(u => p.uses.includes(u)));
  if (other.length && !await confirmFirst(`${other.map(o => o.title).join(" and ")} ${other.length > 1 ? "have" : "has"} the ${p.uses.join(", ")}. Turn ${other.length > 1 ? "them" : "it"} off, and ${p.title} on?`, `Switch to ${p.title}`)) return;
  await attempt(() => call("/api/part", { name, on: !p.on, sure: !!p.transmits, replace: other.length > 0 }));
  refresh();
}

let busyRefreshing = false;
async function refresh() {
  if (busyRefreshing) return;
  busyRefreshing = true;
  try {
    home.state = await call("/api/home");
    home.fud = part("fud").on ? await ask("windrf-fud", "state").catch(() => null) : null;
    $("status").classList.remove("lost");
    home.lost = false;
  } catch (e) { home.lost = e.message !== "signed out"; }
  busyRefreshing = false;
  if (!home.state) return;
  drawRail(); drawStatus(); drawAlarm();
  if (page.live) attempt(page.live);
}

// ---------------------------------------------------------------- frame

const icon = d => { const s = new DOMParser().parseFromString(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">${d}</svg>`, "image/svg+xml"); return document.importNode(s.documentElement, true); };
const LISTEN = `<path d="M4 18V9h16v9z"/><circle cx="9" cy="13.5" r="2"/><path d="M14 12h3M14 15h3M6 9l11-5"/>`;
const PAGES = [
  ["home", "Home", `<path d="M4 11l8-7 8 7v9h-6v-6h-4v6H4z"/>`, null, pageHome],
  ["detect", "Detect", `<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>`, "fud", pageDetect],
  ["waterfall", "Waterfalls", `<path d="M4 4v16h16"/><path d="M8 16v-4M12 16V6M16 16v-7"/>`, "backpack", pageWaterfall],
  ["map", "Map and wardriving", `<path d="M9 4L3 6v14l6-2 6 2 6-2V4l-6 2z"/><path d="M9 4v14M15 6v14"/>`, "wardrive", pageMap],
  ["planes", "Planes", `<path d="M12 2c1 0 1.500 1.500 1.500 3v4l8 5v2l-8-2.500V18l2.500 2v1.500L12 20.500 8 21.500V20l2.500-2v-4.500L2.500 16v-2l8-5V5c0-1.500.5-3 1.500-3z"/>`, "planes", pagePlanes],
  ["sdr", "Listen", LISTEN, "sdr", root => pageSdr(root)],
  ["mesh", "Mesh", `<circle cx="5" cy="6" r="2"/><circle cx="19" cy="8" r="2"/><circle cx="11" cy="18" r="2"/><path d="M7 6.500l10 1.200M6 8l4 8.200M17.800 9.700L12.200 16.300"/>`, "mesh", root => pageMesh(root)],
  ["settings", "Settings", `<circle cx="12" cy="12" r="3"/><path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.600 5.600l2.100 2.100M16.300 16.300l2.100 2.100M5.600 18.400l2.100-2.100M16.300 7.700l2.100-2.100"/>`, null, pageSettings],
  ["help", "Help", `<circle cx="12" cy="12" r="9"/><path d="M9.500 9.500a2.500 2.500 0 1 1 3.500 2.300c-.700.300-1 .900-1 1.700M12 17v.010"/>`, null, pageHelp],
];
let page = {}, current = "";

function open(name, about) {
  const [id, title, , , draw] = PAGES.find(p => p[0] === name) || PAGES[0];
  page.leave?.();
  current = id;
  if (location.hash !== `#${id}`) history.replaceState(null, "", `#${id}`);
  document.title = `${title} - WindRF`;
  $("page").className = "";
  put($("page"));
  page = {};
  page = draw($("page"), about) || {};
  drawRail();
  if (page.live && home.state) attempt(page.live);
}

function drawRail() {
  if (!$("rail").children.length) {
    $("rail").append(...PAGES.map(([id, title, pic], n) => h("button", { "data-page": id, title: `${title} (Alt+${n + 1})`, "aria-label": title, onclick: () => open(id) }, icon(pic), h("i", { hidden: true }))));
  }
  let n = 0;
  for (const b of $("rail").children) {
    const p = part(PAGES.find(x => x[0] === b.dataset.page)[3]);
    // A page that cannot work here has no icon, except the map: it is useful without the part behind it.
    b.hidden = !!p?.missing && b.dataset.page !== "map" && b.dataset.page !== current;
    if (!b.hidden) b.title = `${b.ariaLabel} (Alt+${++n})`;
    b.toggleAttribute("aria-current", false);
    if (b.dataset.page === current) b.setAttribute("aria-current", "page");
    b.lastChild.hidden = !p || (!p.on && !p.problem);
    b.lastChild.className = p?.problem ? "bad" : "";
  }
}

/** The whole screen, over the desktop's panel and the window's title bar, and back. */
function wide() {
  if (document.fullscreenElement) document.exitFullscreen();
  else document.documentElement.requestFullscreen().catch(() => note("this browser will not go full screen"));
}
document.addEventListener("fullscreenchange", drawStatus);

function drawStatus() {
  const s = home.state, f = home.fud, bits = [];
  if (home.lost) bits.push(`LOST CONTACT with ${machine()}`);
  else if (home.note) bits.push(home.note);
  else if (s) {
    bits.push(!f ? "detection off" : !f.connected ? "nothing to listen with" : f.sensor_on ? `${f.networks.length} nets  ${f.ble.length} BLE` : `${f.backpack.board} listening`);
    if (f?.sensor.guard > 0) bits.push(`guarding ch ${f.sensor.guard}`);
    if (f?.recording) bits.push("REC");
    if (f && snoozed()) bits.push(snoozeText());
    const on = s.parts.filter(p => p.on && p.name !== "fud").map(p => p.title.toLowerCase());
    if (on.length) bits.push(on.join(" "));
    if (s.parts.some(p => p.on && p.transmits)) bits.push("TRANSMITTING");
    if (s.remote.on) bits.push("remote access on");
  }
  const right = s ? [s.battery ? `${s.battery.percent}%${s.battery.charging ? "+" : ""}` : "", new Date(s.time * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false })] : [];
  put($("status"), ...bits.map(b => h("span", {}, b)), h("span", { class: "grow" }), s?.terminal && h("button", { onclick: panel, title: "Ctrl+`", tabindex: -1 }, "terminal"),
    document.fullscreenEnabled && h("button", { onclick: wide, title: "Alt+Enter", tabindex: -1 }, document.fullscreenElement ? "restore" : "maximize"), ...right.map(b => h("span", {}, b)));
}

const alarming = d => (d.hit.active || d.following) && !d.quiet && !d.acked;
const alarmKind = d => d.hit.active ? (d.hit.cat === "hackdev" ? "hackdev" : "attack") : d.following ? "followed" : null;
const ALARMS = [["attack", "Attacks", "deauth floods and jamming"], ["hackdev", "Hacker gadgets", "Flipper, Pwnagotchi and the like"],
  ["followed", "Followed", "a device still here after you moved"]];
const snoozed = () => { const u = home.fud?.alarms?.until || 0; return u === -1 || u * 1000 > Date.now(); };
/** A red detection rings only if its kind is on and the alarms are not snoozed. It stays red either way. */
const rings = d => alarming(d) && (home.fud?.alarms?.kinds || []).includes(alarmKind(d)) && !snoozed();
const snoozeText = () => { const u = home.fud?.alarms?.until || 0;
  return u === -1 ? "alarms off" : `alarms snoozed till ${new Date(u * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false })}`; };
async function setAlarms(more, said, after) {
  if (await attempt(() => ask("windrf-fud", "alarms", more))) { if (said) note(said); await refresh(); after?.(); }
}
function drawAlarm() {
  const a = (home.fud?.dets || []).filter(rings), key = a.map(d => d.hit.key).join();
  if (key === home.alarmed) return;
  home.alarmed = key;
  $("alarm").hidden = !a.length;
  if (!a.length) return;
  const d = a[0];
  put($("alarm"), h("span", { class: "grow" }, `${d.following ? "FOLLOWED" : d.hit.cat === "hackdev" ? "HACKER DEVICE" : "ATTACK"}: ${d.hit.label} ${d.hit.name}, ${d.hit.rssi} dBm${a.length > 1 ? `, and ${a.length - 1} more` : ""}`),
    h("button", { onclick: () => open("detect", { key: d.hit.key }) }, "Details"),
    h("button", { onclick: async () => { for (const x of a) await attempt(() => ask("windrf-fud", "ack", { key: x.hit.key })); refresh(); } }, a.length > 1 ? "Acknowledge all" : "Acknowledge"),
    h("button", { onclick: () => setAlarms({ snooze: 15 }, "alarms snoozed for 15 minutes. Settings, Alarms, to ring again") }, "Snooze 15 min"));
}

/** What to show instead of a page whose part is off. Returns true if it did. */
function offMessage(root, name, more) {
  const p = part(name);
  if (!p || (p.on && !p.busy)) return false;
  root.className = "";
  put(root, h("h1", {}, p.title), h("div", {}, p.what), more && h("div", { class: "dim" }, more), p.problem && h("div", { class: "red" }, p.problem),
    h("div", { class: "bar" }, h("button", { disabled: !!(p.busy || p.missing), onclick: () => toggle(name) }, p.busy ? `${p.busy}...` : "Turn on"), p.missing && h("span", {}, `Cannot run here: ${p.missing}`)));
  return true;
}
/** A live drawer that redraws only if something changed, so focus and scrolling stay put. */
function keeper(draw) {
  let last;
  return () => { const now = JSON.stringify([...home.state.parts.map(p => [p.on, p.busy, p.problem, p.missing])]); if (now !== last) { last = now; keepFocus(draw); } };
}
/** True while a list is open. Drawing it again would close it under the pointer. */
let choosing = false;
document.addEventListener("pointerdown", e => choosing = e.target.tagName === "SELECT", true);
document.addEventListener("keydown", e => { if (e.target.tagName === "SELECT") choosing = !["Escape", "Tab", "Enter"].includes(e.key); }, true);
for (const ev of ["change", "focusout"]) document.addEventListener(ev, e => { if (e.target.tagName === "SELECT") choosing = false; }, true);

function keepFocus(draw) {
  if (choosing) return;
  const a = document.activeElement, at = a?.dataset?.k, inPage = $("page").contains(a), top = $("page").scrollTop;
  draw();
  $("page").scrollTop = top;
  if (inPage) ($("page").querySelector(`[data-k="${CSS.escape(at || "")}"]`) || $("page").querySelector("button, tbody tr"))?.focus({ preventScroll: true });
}

// ---------------------------------------------------------------- pages

const GOES = { fud: "detect", backpack: "waterfall", gps: "map", wardrive: "map", planes: "planes", sdr: "sdr", mesh: "mesh" };
const ABLE = { wifi: "Wi-Fi", wifi5: "5 GHz Wi-Fi", ble: "Bluetooth LE", cc1101: "CC1101", 433: "433 MHz", 915: "915 MHz", nrf24: "nRF24",
  sd: "SD card", ir: "IR", gps: "GPS", keyboard: "keyboard", screen: "screen", companion: "networks for this computer", scout: "Scout Cap (5 GHz Wi-Fi, GPS)", sdr: "24 MHz to 1.7 GHz" };
const BOARDS = { StickS3: "M5StickS3", CardputerADV: "Cardputer ADV" };
/** What the last look found on USB, each board in its own words. */
function boardsFound(found, looking, look, use) {
  const name = b => {
    const on = [(b.abilities.includes("cc1101") || b.abilities.includes("nrf24")) && "RF pack", b.abilities.includes("scout") && "Scout Cap"].filter(Boolean);
    return (BOARDS[b.board] || b.board || "ESP32 board") + (on.length ? ` with ${on.join(" and ")}` : "");
  };
  return [h("h1", {}, "Radio devices"),
    h("div", { class: "bar" }, h("button", { "data-k": "look", disabled: looking, onclick: look }, looking ? "Testing..." : "Test for RF devices"),
      h("span", { class: "dim" }, found ? `${found.length} found. Each board said itself what it runs and can do` : "Asks each board on USB what it is. Nothing transmits")),
    found?.length ? h("table", { class: "boards" }, h("thead", {}, h("tr", {}, ["Device", "Runs", "Can", ""].map(t => h("th", {}, t)))),
      h("tbody", {}, found.map(b => h("tr", {},
        h("td", {}, name(b), b.mac ? h("span", { class: "dim" }, ` ${b.mac}`) : null),
        h("td", { class: b.problem ? "dim" : "" }, b.problem || (b.runs ? `${b.runs} ${b.firmware}` : "")),
        h("td", { title: b.abilities.map(a => ABLE[a] || a).join(", ") }, b.abilities.map(a => ABLE[a] || a).join(", ")),
        h("td", {}, b.role ? `the ${b.role}${b.by ? `, read by ${b.by}` : ""}`
          : b.runs === "FUD-Firmware" ? h("button", { "data-k": `use${b.mac}`, onclick: () => use(b.mac, "backpack") }, "Use this one first")
          : b.runs === "esp32-c5-companion" ? h("button", { "data-k": `use${b.mac}`, onclick: () => use(b.mac, "sensor") }, "Use as sensor") : ""))))) : null];
}

function pageHome(root) {
  const draw = () => put(root, h("div", { class: "tiles" }, home.state.parts.filter(p => !p.missing).map(p => h("div", { class: `tile${p.on ? " on" : ""}`, "data-part": p.name },
    h("div", { class: "bar" }, h("h1", {}, p.title), h("span", { class: "grow" }), h("b", { class: p.on ? "" : "dim" }, p.busy ? `${p.busy}...` : p.on ? "ON" : "off")),
    h("p", {}, p.what), p.problem && h("p", { class: "red" }, p.problem),
    h("div", { class: "bar" }, h("button", { "data-k": `o${p.name}`, onclick: () => open(GOES[p.name]) }, "Open"), h("button", { "data-k": `t${p.name}`, disabled: !!p.busy, onclick: () => toggle(p.name) }, p.on ? "Turn off" : "Turn on"),
      p.uses.length ? h("span", { class: "dim" }, p.uses.join(", ")) : null)))),
    home.state.parts.some(p => p.missing) && [h("h1", {}, "Not on this machine"), h("dl", {}, home.state.parts.filter(p => p.missing).map(p => [h("dt", {}, p.title), h("dd", {}, p.missing)]))]);
  return { live: keeper(draw) };
}

const SENSOR_ONLY = new Set(["nets", "ble", "channels"]);
const TABS = [["around", "Around"], ["attacks", "Attacks"], ["nets", "Networks"], ["ble", "Bluetooth"], ["channels", "Channels"], ["history", "History"]];
function table(head, rows) {
  return h("table", {}, h("thead", {}, h("tr", {}, head.map(([t, n]) => h("th", { class: n && "n" }, t)))),
    h("tbody", {}, rows.map(r => h("tr", { tabindex: 0, "data-k": r.key, class: r.red ? "red" : "", onclick: r.go }, r.cells.map((c, i) => h("td", { class: head[i][1] && "n" }, c))))));
}
function pageDetect(root, about) {
  let tab = "around", cat = null, detail = about?.key || null;
  const go = what => { what(); draw().then(() => root.querySelector("tbody tr, button[data-k=back]")?.focus()); };
  async function draw() {
    const f = home.fud, now = home.state.time;
    if (offMessage(root, "fud") || !f) return;
    if (!f.sensor_on && SENSOR_ONLY.has(tab)) tab = "around";
    const nav = h("div", { class: "bar" }, TABS.filter(([id]) => f.sensor_on || !SENSOR_ONLY.has(id)).map(([id, t]) => h("button", { class: tab === id && !detail ? "on" : "", "data-k": id, onclick: () => { tab = id; cat = detail = null; keepFocus(draw); } }, t)));
    if (detail) {
      const d = f.dets.find(x => x.hit.key === detail || x.was === detail);
      if (!d) return put(root, nav, h("div", {}, "Gone. It is in the history."), h("div", { class: "bar" }, h("button", { "data-k": "back", onclick: () => go(() => detail = null) }, "Back")));
      detail = d.hit.key;
      const act = (what, done) => async () => { if (await attempt(() => ask("windrf-fud", what, { key: d.hit.key }))) { note(done); await refresh(); go(() => detail = null); } };
      const facts = [["What", d.hit.label], ["Means", meaning(d.hit)], ["Name", d.hit.name], ["Heard on", HEARD[d.hit.src]], ["Confidence", CONF[d.hit.conf]], ["Address", mac(d.hit.key)],
        d.hops && ["Followed", `through ${d.hops} address changes, by signal`], ["Signal", `${d.hit.rssi} dBm, best ${d.best}`],
        d.pack && ["Backpack", `${d.pack_rssi} dBm, ${ago(now - d.pack)} ago${d.hit.via && f.sensor_on ? ", the sensor did not hear it" : ""}`], d.hit.label === "AirTag?" && ["Note", "could be an iPhone. Only the ESP32-C5 can tell"],
        ["First heard", `${ago(now - d.first)} ago`], ["Last heard", `${ago(now - d.last)} ago, ${d.hits} reports`], d.following && ["Warning", "still here after you moved"], d.acked && ["Alarm", "acknowledged"]];
      return put(root, nav, h("h1", { class: alarming(d) ? "red" : "" }, d.hit.name || d.hit.label), h("dl", {}, facts.filter(x => x && x[1]).map(([k, v]) => [h("dt", {}, k), h("dd", {}, v)])),
        h("div", { class: "bar" }, h("button", { "data-k": "back", onclick: () => go(() => detail = null) }, "Back"), h("button", { "data-k": "ack", onclick: act("ack", "acknowledged") }, "Acknowledge"),
          !/^(deauth|jam):/.test(d.hit.key) && h("button", { "data-k": "ignore", onclick: act("ignore", "ignored from now on") }, "Ignore")));
    }
    let body;
    if (tab === "around") {
      const rows = f.dets.filter(d => !cat || d.hit.cat === cat).sort((a, b) => alarming(b) - alarming(a) || CATS.findIndex(c => c[0] === a.hit.cat) - CATS.findIndex(c => c[0] === b.hit.cat) || b.first - a.first);
      // AirTags change address all the time, so those not following you share one row: the strongest.
      const tags = rows.filter(d => d.hit.bundle && !d.following), top = tags.reduce((a, b) => !a || b.hit.rssi > a.hit.rssi ? b : a, null);
      const shown = rows.filter(d => !tags.includes(d) || d === top);
      body = [h("div", { class: "counts" }, CATS.map(([id, t]) => h("button", { class: cat === id ? "on" : "", "data-k": id, onclick: () => { cat = cat === id ? null : id; keepFocus(draw); } }, t, h("b", {}, f.dets.filter(d => d.hit.cat === id).length)))),
        rows.length ? table([["", 0], ["what"], ["name"], ["dBm", 1], ["sure"], ["for", 1], ["ago", 1]], shown.map(d => ({ key: d.hit.key, red: alarming(d), go: () => go(() => detail = d.hit.key),
          cells: [CATS.find(c => c[0] === d.hit.cat)?.[2] ?? "", d === top && tags.length > 1 ? `${d.hit.label} x${tags.length}` : d.hit.label, d.following ? "FOLLOWING YOU" : d.hit.name, d.hit.rssi, CONF[d.hit.conf], ago(now - d.first), ago(now - d.last)] }))) : h("div", { class: "dim" }, "nothing here right now")];
    } else if (tab === "nets") {
      body = [table([["network"], ["GHz", 1], ["ch", 1], ["dBm", 1], ["security"]], f.networks.map(([a, ch, rssi, auth, name]) => ({ key: a, red: WEAK.has(auth), cells: [fromHex(name) || "(hidden)", ch > 14 ? "5" : "2.4", ch, rssi, AUTH[auth] ?? auth] })))];
    } else if (tab === "ble") {
      body = [table([["address"], ["name"], ["dBm", 1], ["ago", 1]], [...f.ble].sort((a, b) => b[2] - a[2]).map(([a, at, rssi, name]) => ({ key: a, cells: [mac(a), name, rssi, ago(now - at)] })))];
    } else if (tab === "channels") {
      const most = Math.max(1, ...f.channels.map(c => c[1]));
      body = [table([["ch", 1], ["GHz", 1], ["nets", 1], ["frames/s", 1], ["busiest first"]], [...f.channels].sort((a, b) => b[1] - a[1]).map(([ch, fps]) => ({ key: `c${ch}`, cells: [ch, ch > 14 ? "5" : "2.4", f.networks.filter(n => n[1] === ch).length, Math.round(fps), h("div", { style: `width:${Math.round(240 * fps / most)}px;height:10px;background:currentColor` })] })))];
    } else if (tab === "attacks") {
      const { rows } = await ask("windrf-fud", "attacks", { n: 100 });
      body = [h("div", { class: "dim" }, `${f.attacks.deauth} deauth and ${f.attacks.disassoc} disassociation frames since the start. A few are normal.${f.sensor_on ? "" : " Only the ESP32-C5 counts them. The backpack's alarms are under Around."}`),
        table([["", 0], ["when"], ["frames", 1], ["", 0], ["network"], ["best", 1]], rows.map(e => ({ key: `a${e.first}`, red: e.alarm, cells: [e.alarm ? "ATTACK" : "few", clock(e.first), e.deauth + e.disassoc, e.mine ? "YOURS" : "", Object.keys(e.networks)[0] || "", e.best ?? ""] })))];
    } else {
      const { rows } = await ask("windrf-fud", "history", { n: 200 });
      body = [table([["when"], ["", 0], ["what"], ["name"], ["best", 1], ["for", 1]], rows.reverse().map(r => ({ key: `h${r.id}`, red: r.active || r.following, cells: [clock(r.first), CATS.find(c => c[0] === r.cat)?.[2] ?? "", r.label, r.name, r.best, ago(r.last - r.first)] })))];
    }
    put(root, nav, ...body);
  }
  return { live: () => new Promise((ok, no) => keepFocus(() => draw().then(ok, no))), back: () => { if (detail) { go(() => detail = null); return true; } if (cat) { cat = null; keepFocus(draw); return true; } } };
}

function pageWaterfall(root) {
  let band = localStorage.band || "433", after = 0, timer, stopped = false, built = false, why = null, axis, canvas, info, bands = BANDS, running = false;
  const pick = b => { band = localStorage.band = b; after = 0; built = false; live(); };
  function build() {
    built = true;
    info = h("div", { class: "dim" });
    axis = h("div", { class: "axis" });
    why = h("div", { class: "dim" }, "waiting for the backpack...");
    canvas = h("canvas", { width: 60, height: 100 });
    const paused = `The backpack's detection is PAUSED while it runs${home.fud?.sensor_on ? ". The sensor still listens" : ""}.`;
    why.textContent = running ? "waiting for the backpack..." : "Stopped. The backpack is detecting.";
    keepFocus(() => put(root, h("div", { class: "bar" },
      h("button", { class: running ? "on" : "", "data-k": "run", onclick: () => { running = !running; after = 0; built = false; live(); } }, running ? "Stop" : "Start"),
      bands.map(([b, t]) => h("button", { class: b === band ? "on" : "", "data-k": b, onclick: () => pick(b) }, t)),
      h("span", { class: "dim grow" }, running ? paused : ""), h("button", { "data-k": "off", onclick: () => toggle("backpack") }, "Turn off backpack")), axis, why, canvas, info));
  }
  async function tick() {
    if (stopped) return;
    if (built && running && part("backpack")?.on && !document.hidden) {
      try {
        const asked = band, { rows } = await ask("windrf-backpack", "waterfall", { band, after });
        if (asked === band && rows.length) {
          const c = canvas.getContext("2d"), n = Math.min(rows.length, canvas.height);
          why.hidden = true;
          c.drawImage(canvas, 0, n);
          rows.slice(-n).forEach((r, i) => r.levels.forEach((v, x) => { c.fillStyle = HEAT[v]; c.fillRect(x, n - 1 - i, 1, 1); }));
          const r = rows.at(-1), mhz = k => (k / 1000).toFixed(0);
          after = r.n;
          put(axis, [0, .25, .5, .75, 1].map(p => h("span", {}, `${mhz(r.first_khz + (r.last_khz - r.first_khz) * p)}${p === 1 ? " MHz" : ""}`)));
        }
      } catch (e) { why.hidden = false; why.textContent = e.message; after = 0; }
    }
    timer = setTimeout(tick, 150);
  }
  async function live() {
    if (offMessage(root, "backpack", "It needs a StickS3 or Cardputer ADV with FUD-Firmware on USB.")) { built = false; return; }
    const s = await ask("windrf-backpack", "state");
    if (stopped) return;
    if (s.connected) bands = BANDS.filter(b => s.board[b[2]]);
    if (!bands.length) {
      built = false;
      return put(root, h("h1", {}, `${s.board.board}, FUD ${s.board.firmware}`), h("div", {}, "It listens for Detect. Waterfalls, 433 MHz and jamming need an RF pack (CC1101 and nRF24) on it."));
    }
    if (!bands.some(b => b[0] === band)) { band = bands[0][0]; built = false; }
    if (!built) build();
    info.textContent = s.connected ? `${s.board.board}, FUD ${s.board.firmware}, battery ${s.status.battery ?? "?"}%` : s.problem;
  }
  tick();
  return { live, leave: () => { stopped = true; clearTimeout(timer); } };
}

function pageMap(root) {
  root.className = "full";
  const line = h("div", { class: "bar", style: "padding:5px 8px" }), box = h("div", { id: "map" });
  root.append(line, box);
  const map = L.map(box, { zoomControl: true, attributionControl: true, zoomAnimation: false, fadeAnimation: false }).setView(JSON.parse(localStorage.view || "[[39.5,-98.35],4]")[0], JSON.parse(localStorage.view || "[[39.5,-98.35],4]")[1]);
  map.attributionControl.setPrefix(false);
  map.on("moveend", () => localStorage.view = JSON.stringify([[map.getCenter().lat, map.getCenter().lng], map.getZoom()]));
  const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  const drawn = L.layerGroup().addTo(map);
  const found = L.layerGroup().addTo(map), mesh = L.layerGroup().addTo(map);
  let me, shown = localStorage.trip ? +localStorage.trip : null, trips = [], size, followed = false, maps = [], download = null, layer;
  attempt(async () => {
    await lookMaps();
    if (!maps.length) note(`no offline map on ${machine()}`);
  });
  async function lookMaps() {
    ({ maps, download } = await call("/api/maps"));
    draw(false);
  }
  function draw(again) {
    const m = maps.find(m => m.name === localStorage.map) || maps[0];
    if (!m || (!again && layer?.windrf === m.name + m.max)) return;
    layer?.remove();
    layer = L.tileLayer(`/tiles/${m.name}/{z}/{x}/{y}.png`, { minZoom: m.min, maxNativeZoom: m.max, maxZoom: 18, attribution: m.credit }).addTo(map);
    layer.windrf = m.name + m.max;
  }
  async function getMap() {
    const b = map.getBounds(), area = [b.getNorth(), b.getWest(), b.getSouth(), b.getEast()];
    const { sizes } = await call("/api/map/size", { area, zooms: [12, 14, 16] });
    const zoom = await choose("Download the area on the screen, for this map, Planes and Mesh. United States only, from USGS.",
      sizes.map((s, i) => [`${["roads", "streets", "every path"][i]}, ${s.mb < 1000 ? `${s.mb} MB` : `${(s.mb / 1000).toFixed(1)} GB`}`, s.zoom, !s.ok]));
    if (!zoom) return;
    await call("/api/map/get", { area, zoom });
    localStorage.map = "usgs-topo";
    download = { running: true, done: 0, total: 1 };        // a small one may be over before the first look
    await live();
  }
  async function show(id) {
    shown = id; localStorage.trip = id ?? "";
    drawn.clearLayers();
    if (!id) return;
    const t = await ask("windrf-wardrive", "trip", { trip: id });
    if (t.track.length) L.polyline(t.track, { color: css("--fg"), weight: 3 }).addTo(drawn);
    for (const [lat, lon, name, auth, rssi, ch] of t.networks) L.circleMarker([lat, lon], { radius: 4, weight: 1, color: "#000", fillOpacity: .85, fillColor: WEAK.has(auth) ? "#e00000" : "#0060d0" }).bindPopup(() => h("div", {}, `${name || "(hidden)"}  ${AUTH[auth] ?? ""}  ch ${ch}  ${rssi} dBm`)).addTo(drawn);
    if (t.track.length && !followed) map.fitBounds(L.latLngBounds(t.track).pad(.2), { maxZoom: 16 });
  }
  /** Where detections were heard: the last place of each, and the way a follower came along. */
  let past = [], pastAt = 0, nodes = null, nodesAt = 0;
  async function detections(f) {
    found.clearLayers();
    if (!f?.places_on || localStorage.mapDets === "off") return;
    if (Date.now() - pastAt > 30000) { pastAt = Date.now(); past = (await ask("windrf-fud", "history", { n: 500, since: Date.now() / 1000 - 86400 })).rows; }
    const now = new Set(f.dets.map(d => d.hit.key));
    const all = [...f.dets.map(d => ({ cat: d.hit.cat, label: d.hit.label, name: d.hit.name, spots: d.spots, red: alarming(d) || d.following, last: d.last, key: d.hit.key })),
      ...past.filter(r => !now.has(r.key)).map(r => ({ cat: r.cat, label: r.label, name: r.name, spots: r.spots, red: !!r.following, last: r.last, old: true }))];
    for (const d of all.filter(d => d.spots?.length)) {
      const at = d.spots.map(s => [s[1], s[2]]), colour = d.red ? css("--red") : d.old ? css("--dim") : css("--fg");
      if (at.length > 1) L.polyline(at, { color: colour, weight: 2, dashArray: d.red ? null : "4 4" }).addTo(found);
      L.circleMarker(at.at(-1), { radius: 5, weight: 2, color: colour, fillColor: css("--bg"), fillOpacity: 1 })
        .bindPopup(() => h("div", {}, `${CATS.find(c => c[0] === d.cat)?.[2] ?? ""} ${d.label} ${d.name}`, h("br"), `${ago(Date.now() / 1000 - d.last)} ago, ${at.length} place${at.length > 1 ? "s" : ""}`)).addTo(found);
    }
  }
  /** Meshtastic nodes that told where they are. Asked once a minute: Meshtastic serves one program at a time. */
  async function meshNodes() {
    if (!part("mesh")?.on || localStorage.mapNodes === "off") { mesh.clearLayers(); nodes = null; return; }
    if (nodes && Date.now() - nodesAt < 60000) return;
    nodesAt = Date.now();
    nodes = await call("/api/nodes");
    mesh.clearLayers();
    for (const n of nodes.nodes) {
      L.circleMarker([n.lat, n.lon], { radius: 6, weight: 3, color: "#000", fillColor: css("--alt"), fillOpacity: 1 })
        .bindTooltip(n.short || n.id, { permanent: true, direction: "bottom", offset: [0, 4], opacity: 1, className: "node" })
        .bindPopup(() => h("div", {}, n.name || n.id, h("br"), [n.hops === null ? "direct" : `${n.hops} hop${n.hops > 1 ? "s" : ""}`, n.snr !== null && `SNR ${n.snr}`,
          n.alt !== null && `${n.alt} m high`, n.heard && `heard ${ago(Date.now() / 1000 - n.heard)} ago`].filter(Boolean).join(", "))).addTo(mesh);
    }
  }
  async function live() {
    await attempt(() => detections(home.fud));
    await attempt(meshNodes);
    const g = part("gps"), w = part("wardrive"), gps = g.on ? await ask("windrf-gps", "state").catch(() => null) : null, ws = w.on ? await ask("windrf-wardrive", "state").catch(() => null) : null;
    const was = trips.length;
    trips = (await ask("windrf-wardrive", "trips")).trips;
    const busy = download?.running;
    if (busy) { await lookMaps(); if (!download.running) { draw(true); note(download.problem || (download.stopped ? "stopped. Download it again to go on" : `map saved${download.failed ? `, ${download.failed} tiles failed. Download it again to fill them in` : ""}`)); } }
    const f = gps?.fix || gps?.last;
    if (f) {
      me = me || L.circleMarker([f.lat, f.lon], { radius: 7, color: "#000", weight: 2, fillColor: "#00d000", fillOpacity: 1 }).addTo(map);
      me.setLatLng([f.lat, f.lon]);
      if (!followed && gps.fix) { followed = true; map.setView([f.lat, f.lon], Math.max(map.getZoom(), 13)); }
    }
    if (ws?.trip && (ws.trip !== shown || ws.wifi !== size)) { size = ws.wifi; await show(ws.trip); } else if (was !== trips.length && shown) await show(trips.some(t => t.id === shown) ? shown : null);
    const sw = p => h("button", { class: p.on ? "on" : "", "data-k": p.name, disabled: !!p.busy, onclick: () => toggle(p.name) }, `${p.title}: ${p.busy ? p.busy + "..." : p.on ? "on" : "off"}`);
    const text = g.problem || w.problem || (ws ? `${ws.problem || "logging"}. ${ws.wifi} nets, ${ws.ble} BT, ${(ws.meters / 1000).toFixed(1)} km` : gps ? (gps.problem || (gps.fix ? `${gps.fix.lat.toFixed(5)}, ${gps.fix.lon.toFixed(5)}` : `no position yet, ${gps.sats.filter(s => s.snr).length} satellites heard, ${gps.sats.filter(s => s.snr >= 25).length} strong`)) : "");
    keepFocus(() => put(line, sw(g), sw(w),
      trips.length ? h("select", { "data-k": "trip", onchange: e => attempt(() => show(+e.target.value || null)) }, h("option", { value: "" }, "no trip"), trips.map(t => h("option", { value: t.id, selected: t.id === shown }, `${clock(t.started)}: ${t.wifi} nets`))) : null,
      shown ? h("button", { "data-k": "export", onclick: () => attempt(async () => note(`WiGLE file: ${(await ask("windrf-wardrive", "export", { trip: shown })).file}`)) }, "Export") : null,
      shown && shown !== ws?.trip ? h("button", { "data-k": "delete", onclick: async () => { if (await confirmFirst("Delete this trip for good?", "Delete") && await attempt(() => ask("windrf-wardrive", "delete", { trip: shown }))) { await show(null); live(); } } }, "Delete") : null,
      maps.length > 1 ? h("select", { "data-k": "map", onchange: e => { localStorage.map = e.target.value; draw(false); } }, maps.map(m => h("option", { value: m.name, selected: m.name === layer?.windrf.slice(0, m.name.length) }, m.name))) : null,
      download?.running ? h("button", { "data-k": "getmap", onclick: () => attempt(async () => { await call("/api/map/stop", {}); await live(); }) }, `${Math.floor(100 * download.done / download.total)}%: stop`)
        : h("button", { "data-k": "getmap", onclick: () => attempt(getMap) }, "Get map"),
      home.fud ? h("button", { "data-k": "dets", onclick: () => attempt(async () => {
        if (!home.fud.places_on) { if (!await confirmFirst("Keep where each detection is heard, from the GPS? Never inside your private places.", "Keep places")) return; await ask("windrf-fud", "places", { on: true }); }
        else localStorage.mapDets = localStorage.mapDets === "off" ? "" : "off";
        await refresh(); await live(); }) }, `Detections: ${!home.fud.places_on ? "not kept" : localStorage.mapDets === "off" ? "hidden" : "shown"}`) : null,
      part("mesh")?.on ? h("button", { "data-k": "nodes", onclick: () => { localStorage.mapNodes = localStorage.mapNodes === "off" ? "" : "off"; nodes = null; attempt(live); } },
        `Nodes: ${localStorage.mapNodes === "off" ? "hidden" : nodes ? nodes.nodes.length : "..."}`) : null,
      h("span", { class: "dim" }, nodes?.problem && localStorage.mapNodes !== "off" ? `nodes: ${nodes.problem}` : text)));
    map.invalidateSize();
  }
  box.addEventListener("keydown", e => { if (e.key.startsWith("Arrow")) e.stopPropagation(); });
  return { live, leave: () => map.remove(), resize: () => map.invalidateSize() };
}

const tarStore = (k, v) => { k = `${location.origin}/planes/${k}`; return v === undefined ? localStorage[k] : localStorage[k] = v; };

/** Another program's page. It is served from here, so our keys can work inside it. */
function pagePlanes(root) {
  let frame;
  const live = keeper(() => {
    if (offMessage(root, "planes", "Shown by tar1090. The map is the offline one.")) { frame = null; return; }
    if (frame) return;
    root.className = "full";
    // tar1090 starts in New York unless it knows better. Its settings are in the same storage as ours.
    if (!tarStore("CenterLat")) { const [[lat, lon], zoom] = JSON.parse(localStorage.view || "[[39.5,-98.35],4]"); Object.entries({ CenterLat: lat, CenterLon: lon, zoomLvl: Math.min(zoom, 9) }).forEach(([k, v]) => tarStore(k, v)); }
    const whole = localStorage.planesWhole === "yes" || (localStorage.planesWhole === undefined && innerWidth >= 1000);
    frame = h("iframe", { src: `/planes/?offlineMap${whole ? "" : "&hideSidebar"}`, title: "Planes" });
    frame.onload = () => frame.contentWindow.addEventListener("keydown", pageKeys, true);
    put(root, h("div", { class: "bar", style: "padding:3px 8px" }, h("h1", {}, "Planes"), receiver, h("span", { class: "grow" }),
      h("button", { "data-k": "whole", onclick: () => { localStorage.planesWhole = whole ? "no" : "yes"; frame = null; live(); } }, whole ? "Map only" : "Aircraft list"),
      h("button", { onclick: () => toggle("planes") }, "Turn off")), frame);
  });
  /** Whether the receiver hears anything, from the file tar1090 reads. */
  const receiver = h("span", { class: "dim" }, "starting the receiver...");
  let last = null, timer = setTimeout(function look() {
    if (part("planes")?.on) fetch("/planes/data/aircraft.json", { cache: "no-store" }).then(r => r.ok ? r.json() : Promise.reject()).then(a => {
      const rate = last && a.now > last.now ? Math.round((a.messages - last.messages) / (a.now - last.now)) : null;
      last = a;
      receiver.textContent = `receiver on: ${a.aircraft.length} aircraft, ${a.aircraft.filter(x => x.lat !== undefined).length} on the map${rate === null ? "" : `, ${rate} messages/s`}`;
      receiver.className = a.aircraft.length || rate ? "green" : "dim";
    }, () => { receiver.textContent = "starting the receiver..."; receiver.className = "dim"; });
    timer = setTimeout(look, 3000);
  }, 500);
  return { live, leave: () => clearTimeout(timer) };
}

/** A program with an address of its own, some ports further on. */
const guest = further => `${location.protocol}//${location.hostname}:${+location.port + further}`;
const remote = () => location.protocol === "https:";
/** WindRF's machine made its certificate itself, so each browser asks once for each of its three ports. */
const certificates = r => h("div", {},
  `Browsers warn about the certificate, because ${machine()} made it itself. Before accepting it, check that the browser shows this SHA-256 fingerprint:`,
  h("div", { class: "dim", style: "word-break: break-all" }, r.fingerprint || "(not made yet)"),
  remote() && h("div", { class: "bar" }, "Listen and Mesh have ports of their own. Open each once to accept it there too:",
    [["Listen", 20], ["Mesh", 10]].map(([t, n]) => h("a", { href: `${guest(n)}/`, target: "_blank", rel: "noopener" }, t))));
const guestPage = (name, title, further, about, mark) => root => {
  let frame;
  return { live: keeper(() => {
    if (offMessage(root, name, about)) { frame = null; return; }
    if (frame) return;
    root.className = "full";
    frame = h("iframe", { src: `${guest(further)}/`, title, allow: "autoplay; fullscreen" });
    const accept = remote() && h("a", { href: `${guest(further)}/`, target: "_blank", rel: "noopener", class: "dim", title: "This page has a port of its own. Open it once in a tab and accept the certificate, then come back",
      onclick: () => addEventListener("focus", () => { frame.src = frame.src; }, { once: true }) }, "Blank? Accept its certificate");
    put(root, h("div", { class: "bar", style: "padding:3px 8px" }, h("h1", {}, title), mark && h("span", { class: "red" }, mark), h("span", { class: "grow" }), accept, h("button", { onclick: () => toggle(name) }, "Turn off")), frame);
  }) };
};
const pageSdr = guestPage("sdr", "Listen", 20, "By OpenWebRX+. It uses the SDR, so Planes must be off. The sound comes out where you are watching.");
const pageMesh = guestPage("mesh", "Mesh", 10, "It transmits while it is on. Its messages and settings are Meshtastic's own page.", "transmitting");

function setTheme(id) {
  localStorage.theme = document.documentElement.dataset.theme = id;
  term?.draw();
}
/** Samples a second for Listen. More than the first asks, because it works the USB harder. */
function listenRate() {
  const r = home.state.sdr_rate, sdr = part("sdr");
  if (!r || !sdr || sdr.missing) return null;
  const pick = async v => {
    if (v > r.rates[0] && !await confirmFirst(`${r.warning} Use ${v / 1e6} MS/s anyway?`, "Use it")) return;
    if (await attempt(() => call("/api/sdr/rate", { rate: v }))) { note(`Listen uses ${v / 1e6} MS/s${sdr.on ? " from its next start" : ""}`); await refresh(); }
  };
  return [h("h1", {}, "Listen"), h("div", {}, "Samples a second from the SDR. More shows more of a band at once."),
    h("div", { class: "bar" }, r.rates.map(v => h("button", { class: v === r.rate ? "on" : "", "data-k": `rate${v}`, onclick: () => pick(v) }, `${v / 1e6} MS/s`)))];
}

function alarmSettings(redraw) {
  const a = home.fud?.alarms, set = (more, said) => setAlarms(more, said, () => keepFocus(redraw));
  if (!a) return [h("h1", {}, "Alarms"), h("div", { class: "dim" }, "Turn Detect on to set which alarms ring.")];
  const flip = k => set({ kinds: a.kinds.includes(k) ? a.kinds.filter(x => x !== k) : [...a.kinds, k] });
  return [h("h1", {}, "Alarms"),
    h("div", {}, snoozed() ? `${snoozeText()[0].toUpperCase()}${snoozeText().slice(1)}. Red detections are still listed.` : "Which alarms ring. Red detections are listed either way."),
    h("div", { class: "bar" }, ALARMS.map(([k, t, what]) => h("button", { class: a.kinds.includes(k) ? "on" : "", "data-k": `alarm-${k}`, title: what, onclick: () => flip(k) }, t))),
    h("div", { class: "bar" }, snoozed() ? h("button", { "data-k": "alarm-ring", onclick: () => set({ snooze: 0 }, "alarms ring again") }, "Ring again")
      : [["15 min", 15], ["1 hour", 60], ["4 hours", 240], ["Until I turn them on", -1]].map(([t, m]) =>
        h("button", { "data-k": `snooze${m}`, onclick: () => set({ snooze: m }, m === -1 ? "alarms off until you turn them on here" : `alarms snoozed for ${t}`) }, m === -1 ? "Off" : `Snooze ${t}`)))];
}

function pageSettings(root) {
  let found = null, looking = false;
  const look = async () => { looking = true; keepFocus(draw); await attempt(async () => found = (await call("/api/boards", {})).boards); looking = false; keepFocus(draw); };
  const use = async (mac, role) => {
    const r = await attempt(() => call("/api/boards/use", { mac, role }));
    if (r?.boards) { found = r.boards; note(role === "backpack" ? "it goes first now, whenever it is plugged in" : "chosen. Detect takes it when it next starts"); await refresh(); keepFocus(draw); }
  };
  const draw = () => {
    const r = home.state.remote, theme = document.documentElement.dataset.theme;
    put(root, h("h1", {}, "Theme"), h("div", { class: "bar" }, THEMES.map(([id, t]) => h("button", { class: id === theme ? "on" : "", "data-k": id, onclick: () => { setTheme(id); keepFocus(draw); } }, t))),
      boardsFound(found, looking, look, use),
      alarmSettings(draw),
      listenRate(),
      h("h1", {}, "Remote access"),
      r.code === null && r.on ? [h("div", {}, `You are using it now. It is switched on ${machine()}'s own screen.`), certificates(r)] : [
        h("div", {}, r.on ? "Other computers on your network can open one of these, and need the code." : "Off. Turn it on to use WindRF from another computer on your network. The terminal stays here."),
        r.on && h("dl", {}, h("dt", {}, "Code"), h("dd", {}, h("b", {}, r.code)), r.addresses.map((a, i) => [h("dt", {}, i ? "or" : "Address"), h("dd", {}, a)])),
        r.on && certificates(r),
        h("div", { class: "bar" }, h("button", { "data-k": "remote", onclick: async () => { await attempt(() => call("/api/remote", { on: !r.on })); await refresh(); } }, r.on ? "Turn off" : "Turn on"))],
      h("div", { class: "dim" }, `WindRF ${home.state.version}, GPL-3.0. Detection from FUD. Planes by tar1090 and readsb, radio by OpenWebRX+, mesh by Meshtastic, map by Leaflet, terminal by xterm.js.`));
  };
  let last;
  return { live: () => { const now = JSON.stringify(home.state.remote); if (now !== last) { last = now; keepFocus(draw); } } };
}

// ---------------------------------------------------------------- help

/** What a kind of detection is, in a sentence: by its label, else by its category. */
const MEANS = {
  AirTag: "Apple Find My tag away from its owner's phone. If it stays with you after you move, someone may be tracking you",
  "AirTag?": "Something on Apple's Find My network. The backpack cannot tell an AirTag from an iPhone; the ESP32-C5 can",
  "FindMy tag": "a third-party tag on Apple's Find My network. Treat it like an AirTag",
  Tile: "a Tile tracker", SmartTag: "a Samsung SmartTag tracker", Chipolo: "a Chipolo tracker", Tracker: "a Bluetooth item tracker",
  Flipper: "a Flipper Zero. Harmless by itself; it can also replay sub-GHz signals, read badges and spam Bluetooth",
  Pwnagotchi: "a Pwnagotchi: it deauths nearby clients to capture WPA handshakes",
  pwned: "a network named by a Pwnagotchi or similar handshake-capture tool",
  PineAP: "a WiFi Pineapple or similar rogue access point, which answers for networks your devices remember",
  Skimmer: "a Bluetooth module name common in card skimmers. Check the payment terminal or pump near it",
  "evil twin": "one network name both open and secured: a classic rogue access point to catch logins",
  deauth: "someone is knocking Wi-Fi clients off their network, to capture handshakes or push them onto a rogue access point",
  deauths: "a few deauth frames. Some are normal when devices leave",
  RemoteID: "a drone broadcasting its Remote ID: position, and often where its pilot is",
  Flock: "a Flock Safety license plate camera", "Flock?": "possibly a Flock Safety camera, by its name only", ALPR: "a license plate reader",
  Raven: "a Flock Raven gunshot detector", ShotSpotter: "a ShotSpotter gunshot detector",
  Axon: "Axon police gear: body camera, Taser or dash camera", BodyWorn: "a police body camera", WatchGuard: "a police body or dash camera",
  DigitalAlly: "a police body or dash camera", Meta: "Meta smart glasses, which can record", Luxottica: "Ray-Ban or Oakley smart glasses, which can record",
  Snap: "Snap Spectacles, which can record", Vuzix: "Vuzix smart glasses, which can record",
};
const CAT_MEANS = {
  camera: "a camera or recorder, by its maker. Most are fixed; one that moves with you is worth a look",
  tracker: "an item tracker. Alone it means nothing; one that stays with you after you move is the warning",
  drone: "a drone or its controller", hackdev: "a hacker gadget. Not an attack by itself",
  attack: "an attack in progress on Wi-Fi or radio", subghz: "activity on 433 MHz, heard by the backpack's CC1101",
};
const meaning = hit => hit.key === "jam:24" ? "the 2.4 GHz band is flooded: a jammer, or something very busy right next to you"
  : MEANS[hit.label] || CAT_MEANS[hit.cat] || "";

function pageHelp(root) {
  const dl = rows => h("dl", {}, rows.filter(Boolean).map(([k, v]) => [h("dt", {}, k), h("dd", {}, v)]));
  put(root,
    h("h1", {}, "Start"),
    dl([["Detect", "needs a board on USB: an ESP32-C5 with esp32-c5-companion, or a StickS3 or Cardputer ADV with FUD-Firmware 0.70b or later. bin/windrf-flash puts either on a board. Settings, Test for RF devices, assigns it"],
      ["Backpack", "the FUD board. With an RF pack (CC1101, nRF24) it adds 433 MHz, jamming and the waterfalls"],
      ["GPS", "for Wardrive, your trips, and where detections were heard. A FUD board with its own GPS needs no other for Wardrive"],
      ["SDR", "an RTL-SDR runs Planes or Listen, one at a time"],
      ["LoRa", "an SX1262 runs Mesh, which transmits"]]),
    h("div", { class: "dim" }, "A part whose hardware is missing has no icon. Each part is also a command, bin/windrf-<part>, with status, start and stop. Its README says more."),
    h("h1", {}, "Detect"),
    dl([["Red", "an alarm. Acknowledge quiets it; Ignore marks it as your own gear for good (~/.config/windrf/ignore.txt)"],
      ["Snooze", "on the alarm bar, 15 minutes of quiet. Settings, Alarms, picks which kinds ring, snoozes longer, or turns them off"],
      ["sure", "confidence: high, medium, low"], ["for", "how long it has been around"], ["dBm", "signal. Nearer to 0 is closer"],
      ["Followed", "it changed its address and was kept by its signal"], ["Warning", "still here after you moved: a tracker that came along. The one to look at"],
      ["guarding ch", "the sensor spends extra time on your own Wi-Fi channel, to catch deauths aimed at you"]]),
    h("h1", {}, "Keys"),
    h("dl", {}, [["Arrows", "move"], ["Enter", "choose"], ["Esc", "back, then the icons"], ["Space", "turn the part under the cursor on or off"], ["Alt+1 to 9", "open the first page, the second..."], ["?", "this page"], ["Alt+Enter", "maximize over the desktop's bars, and back"], home.state?.terminal && ["Ctrl+`", "terminal"]].filter(Boolean).map(([k, v]) => [h("dt", {}, k), h("dd", {}, v)])),
  );
}

// ---------------------------------------------------------------- terminal

let term;
function makeTerminal() {
  const t = new Terminal({ fontSize: 13, fontFamily: '"DejaVu Sans Mono", monospace', scrollback: 5000, cursorBlink: true }), fit = new FitAddon.FitAddon();
  t.loadAddon(fit);
  t.open($("term"));
  let sending = Promise.resolve();
  t.onData(keys => { sending = sending.then(() => attempt(() => call("/api/term", { keys }))); });      // one after another, in order
  t.onResize(({ cols, rows }) => attempt(() => call("/api/term", { size: [cols, rows] })));
  t.attachCustomKeyEventHandler(e => !(e.ctrlKey && e.key === "`") && !(e.altKey && /^[1-9]$/.test(e.key)));
  let seen = 0, source;
  const listen = () => {
    source = new EventSource(`/api/term?seen=${seen}`);
    source.onmessage = e => { seen = +e.lastEventId; if (e.data) t.write(Uint8Array.from(atob(e.data), c => c.charCodeAt(0))); };
    source.onerror = () => { source.close(); setTimeout(listen, 2000); };
  };
  listen();
  const draw = () => {
    const c = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim(), light = ["fstn", "ipod"].includes(document.documentElement.dataset.theme);
    t.options.theme = { background: c("--bg"), foreground: c("--fg"), cursor: c("--fg"), cursorAccent: c("--bg"), selectionBackground: c("--dim"),
      ...(light ? { black: "#000000", red: "#8c0000", green: "#004d00", yellow: "#5c4300", blue: "#0000a0", magenta: "#700070", cyan: "#004f5c", white: "#3a3000", brightBlack: "#5a4a10", brightRed: "#a00000", brightGreen: "#005c00", brightYellow: "#5c4300", brightBlue: "#0000c0", brightMagenta: "#800080", brightCyan: "#005c6b", brightWhite: "#000000" } : {}) };
    $("panel").style.background = c("--bg");
  };
  draw();
  return { t, fit: () => fit.fit(), draw };
}
function panel() {
  if (!home.state?.terminal) return;
  $("panel").hidden = !$("panel").hidden;
  if (!$("panel").hidden) { term = term || makeTerminal(); term.fit(); term.t.focus(); } else $("rail").querySelector("[aria-current]")?.focus();
  page.resize?.();
}
$("panelclose").onclick = panel;
addEventListener("resize", () => { if (term && !$("panel").hidden) term.fit(); page.resize?.(); });

// ---------------------------------------------------------------- keys

/** The nearest thing to choose in a direction. */
function step(key) {
  const from = document.activeElement, zone = $("cover").hidden ? document : $("cover");
  const all = [...zone.querySelectorAll("button, select, input, tbody tr")].filter(e => !e.disabled && e.offsetParent && !e.closest("#status") && !e.closest("#panel"));
  if (!all.includes(from)) return all.find(e => e.closest("#page")) || all[0];
  const a = from.getBoundingClientRect(), across = key === "ArrowLeft" || key === "ArrowRight", sign = key === "ArrowRight" || key === "ArrowDown" ? 1 : -1;
  let best, score = Infinity;
  for (const e of all) {
    if (e === from) continue;
    const b = e.getBoundingClientRect(), x = (b.left + b.right - a.left - a.right) / 2, y = (b.top + b.bottom - a.top - a.bottom) / 2;
    const gap = across ? (sign > 0 ? b.left - a.right : a.left - b.right) : (sign > 0 ? b.top - a.bottom : a.top - b.bottom);
    if (gap < -3) continue;
    // How far to the side, not counting where the two overlap
    const side = across ? Math.max(0, b.top - a.bottom, a.top - b.bottom) : Math.max(0, b.left - a.right, a.left - b.right);
    const s = gap + side * 4 + Math.abs(across ? y : x) * .05 + (from.closest("#rail") && !across && !e.closest("#rail") ? 1e5 : 0);
    if (s < score) { score = s; best = e; }
  }
  return best;
}
function pageKeys(e) {
  const icons = [...$("rail").children].filter(b => !b.hidden);
  if (e.altKey && /^[1-9]$/.test(e.key) && icons[e.key - 1]) { const b = icons[e.key - 1]; open(b.dataset.page); b.focus(); } else if (e.ctrlKey && e.key === "`") panel(); else if (e.altKey && e.key === "Enter") wide(); else return;
  e.preventDefault(); e.stopPropagation();
}
addEventListener("keydown", pageKeys, true);
addEventListener("message", e => {      // the same keys, from inside another program's page
  const k = e.data?.windrfKey;
  if (k && [guest(10), guest(20)].includes(e.origin)) pageKeys({ key: String(k.key), altKey: !!k.altKey, ctrlKey: !!k.ctrlKey, preventDefault() {}, stopPropagation() {} });
});
addEventListener("keydown", e => {
  if (e.ctrlKey || e.altKey || e.metaKey || $("term").contains(document.activeElement) || $("code")) return;
  const a = document.activeElement;
  if (e.key === "Escape") {
    if (!$("cover").hidden) $("cover").querySelector("[data-no]")?.click();
    else if (!page.back?.()) $("rail").querySelector("[aria-current]")?.focus();
  } else if (e.key.startsWith("Arrow")) {
    if (a.tagName === "SELECT" && /Up|Down/.test(e.key)) return;
    const to = step(e.key);
    to?.focus();
    to?.scrollIntoView({ block: "nearest" });
  } else if (e.key === " " && a.closest("[data-part]")) toggle(a.closest("[data-part]").dataset.part);
  else if (e.key === "Enter" && a.tagName === "TR") a.click();
  else if (e.key === "?" && !/INPUT|SELECT|TEXTAREA/.test(a.tagName)) open("help");
  else return;
  e.preventDefault();
});

// ---------------------------------------------------------------- start

document.documentElement.dataset.theme = THEMES.some(t => t[0] === localStorage.theme) ? localStorage.theme : "amber";
(async () => {
  const key = location.hash.slice(1);
  if (key && !PAGES.some(p => p[0] === key)) {          // our own window's key, which works once
    history.replaceState(null, "", "#home");
    await call("/api/login", { key }).catch(() => {});
  }
  open(location.hash.slice(1) || "home");
  await refresh();
  if ($("cover").hidden) $("rail").querySelector("[aria-current]")?.focus();
  (async function loop() { await new Promise(ok => setTimeout(ok, document.hidden ? 5000 : 1000)); await refresh(); loop(); })();
})();
