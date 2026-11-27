/* Doobit owner site: sign-in, one canvas per user, presets (library), header menus, sharing.
   Same-origin only, no inline handlers, user text only ever set via textContent (CSP + XSS).
   Server shapes (devices/api.py) live in normaliseMe() and the API_* helpers. */
"use strict";

(() => {
  const $ = (id) => document.getElementById(id);
  const HEX6 = /^[0-9a-f]{6}$/;
  const BLANK = "000000";
  const CODE_LEN = 8;
  const MIN_SLOTS = 10;
  const MAX_BRIGHTNESS = 45;       // same ceiling as the server and the firmware
  const DEFAULT_BRIGHTNESS = 15;
  const CANVAS_NAME = "My canvas";
  const CODE_COLOURS = { R: "#ff0000", G: "#00c800", B: "#0000ff", Y: "#ffb000", C: "#00ffff", P: "#ff69b4" };
  const CODE_NAMES = { R: "Red", G: "Green", B: "Blue", Y: "Yellow", C: "Cyan", P: "Pink" };

  // Heroicons (the Tailwind icon set), outline 24px, drawn inline because the CSP loads nothing from other sites.
  const ICONS = {
    share: "M7.217 10.907a2.25 2.25 0 1 0 0 2.186m0-2.186c.18.324.283.696.283 1.093s-.103.77-.283 1.093m0-2.186 9.566-5.314m-9.566 7.5 9.566 5.314m0 0a2.25 2.25 0 1 0 3.935 2.186 2.25 2.25 0 0 0-3.935-2.186Zm0-12.814a2.25 2.25 0 1 0 3.933-2.185 2.25 2.25 0 0 0-3.933 2.185Z",
    release: "M9 15 3 9m0 0 6-6M3 9h12a6 6 0 0 1 0 12h-3",
    signout: "M15.75 9V5.25A2.25 2.25 0 0 0 13.5 3h-6a2.25 2.25 0 0 0-2.25 2.25v13.5A2.25 2.25 0 0 0 7.5 21h6a2.25 2.25 0 0 0 2.25-2.25V15m3 0 3-3m0 0-3-3m3 3H9",
  };

  const state = {
    me: null, boardId: null, canvasId: null,
    pixels: Array(64).fill(BLANK), brightness: DEFAULT_BRIGHTNESS,
    dirty: false, erasing: false, busy: false, code: "", inviteCanvas: null,
    presets: [],                   // library: snapshots { f: 384 hex, b: brightness }, kept in this browser
    live: Array(64).fill(BLANK), adding: false, matchup: "", mode: "",
    sig: "",                       // signature of the menus' data, to re-render only on change
  };

  /* ---------- helpers ---------- */
  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  }
  function icon(name) {
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", "0 0 24 24"); svg.setAttribute("fill", "none"); svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "1.5"); svg.setAttribute("class", "ico"); svg.setAttribute("aria-hidden", "true");
    const p = document.createElementNS(ns, "path");
    p.setAttribute("stroke-linecap", "round"); p.setAttribute("stroke-linejoin", "round"); p.setAttribute("d", ICONS[name]);
    svg.appendChild(p); return svg;
  }
  function iconButton(name, tip, onClick) {
    const b = el("button", "icon-btn"); b.type = "button"; b.setAttribute("data-tip", tip); b.setAttribute("aria-label", tip); b.setAttribute("role", "menuitem");
    b.appendChild(icon(name)); b.addEventListener("click", (e) => { e.stopPropagation(); closeMenus(); onClick(); }); return b;
  }
  let toastTimer = 0;
  function toast(text, kind) {
    const t = $("toast"); t.textContent = text; t.className = "toast show " + (kind || "");
    clearTimeout(toastTimer); toastTimer = setTimeout(() => { t.className = "toast"; }, 3200);
  }
  function setStatus(text, cls) { const s = $("statusSlot"); s.textContent = text; s.className = "message-slot " + (cls || ""); }
  const clampB = (n) => { n = Math.round(Number(n)); return Number.isFinite(n) ? Math.max(1, Math.min(MAX_BRIGHTNESS, n)) : DEFAULT_BRIGHTNESS; };
  const colourOf = (hex) => "#" + hex;
  function toPixels(f) {
    if (typeof f !== "string" || f.length !== 384 || !/^[0-9a-fA-F]+$/.test(f)) return null;
    return Array.from({ length: 64 }, (_, i) => f.slice(i * 6, i * 6 + 6).toLowerCase());
  }
  function lsGet(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function lsSet(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* storage may be blocked */ } }

  /* ---------- API ---------- */
  async function api(method, path, body) {
    const opt = { method, credentials: "same-origin", headers: {}, redirect: "error" };
    // The server refuses any write without Content-Type: application/json, so DELETE (no body) must send it too.
    if (method !== "GET") opt.headers["Content-Type"] = "application/json";
    if (body !== undefined) opt.body = JSON.stringify(body);
    let res;
    try { res = await fetch(path, opt); } catch (e) { return { ok: false, status: 0, data: null }; }
    let data = null;
    try { data = await res.json(); } catch (e) { /* empty body */ }
    if (res.status === 401 && state.me) { state.me = null; render(); }
    return { ok: res.ok, status: res.status, data };
  }
  const errText = (r, fallback) => r.status === 0 ? "Cannot reach the server" : r.status === 429 ? "Too many tries. Wait a moment"
    : r.status === 404 ? "Not found, or you do not have access" : fallback;

  // GET /api/me -> { boards:[{id,target,fw,last_seen,power,sleep_on,sleep_start,sleep_end,brightness}], canvases:[{id,name,role,version}], leagues:["afl",...], online:{canvasId:n} }
  function normaliseMe(d) {
    d = d || {};
    return {
      boards: (d.boards || []).map((b) => ({
        id: String(b.id), target: String(b.target || ""),
        power: b.power !== 0 && b.power !== false, sleepOn: !!b.sleep_on,
        start: Number.isFinite(b.sleep_start) ? b.sleep_start : 1365, end: Number.isFinite(b.sleep_end) ? b.sleep_end : 465,
        brightness: Number.isFinite(b.brightness) ? clampB(b.brightness) : null,
      })),
      canvases: (d.canvases || []).map((c) => ({ id: String(c.id), name: String(c.name || "Untitled"), role: String(c.role || "viewer") })),
      leagues: (d.leagues || []).map((l) => String(l)),
      online: d.online && typeof d.online === "object" ? d.online : {},
    };
  }
  // GET /api/canvases/<id> -> { id, name, frame, brightness|null, version, role }
  const API_canvasFrame = (c) => toPixels(c && c.frame);
  const API_canvasBrightness = (c) => (c && Number.isFinite(c.brightness) ? clampB(c.brightness) : null);
  // PUT /api/canvases/<id>/frame {"f","b"}; the server clamps b to 1-45 as well
  const API_frameBody = (px, b) => ({ f: px.join(""), b });
  // POST /api/canvases/<id>/invites {"role","hours","uses"} -> { id, token, role, expires_at, max_uses }
  const API_inviteBody = (role, ttl, uses) => (ttl === "forever" ? { role, forever: true, uses }
    : { role, hours: Math.max(1, Math.round(Number(ttl) / 3600)), uses });
  // POST /api/boards/<id>/settings {"power","sleep_on","start","end","brightness","tz","tz_offset"} (all optional) -> 204
  const API_settings = (b, body) => api("POST", "/api/boards/" + encodeURIComponent(b.id) + "/settings", body);

  async function loadMe() {
    const r = await api("GET", "/api/me");
    if (!r.ok) { state.me = null; return false; }
    state.me = normaliseMe(r.data);
    if (!state.me.boards.some((b) => b.id === state.boardId)) state.boardId = state.me.boards.length ? state.me.boards[0].id : null;
    if (state.canvasId && !visibleCanvases().some((c) => c.id === state.canvasId)) state.canvasId = null;
    return true;
  }

  /* ---------- selection: one canvas of your own, plus any shared with you ---------- */
  const currentBoard = () => (state.me ? state.me.boards.find((b) => b.id === state.boardId) : null);
  function myCanvas() {
    const owned = state.me.canvases.filter((c) => c.role === "owner");
    const last = lsGet("doobit_last_canvas");
    return owned.find((c) => c.id === last) || owned[0] || null;
  }
  function visibleCanvases() {
    const mine = myCanvas();
    return (mine ? [mine] : []).concat(state.me.canvases.filter((c) => c.role !== "owner"));
  }
  const currentCanvas = () => (state.me ? state.me.canvases.find((c) => c.id === state.canvasId) : null);
  const canEdit = () => { if (isSport()) return false; const c = currentCanvas(); return !c || c.role === "owner" || c.role === "editor"; };

  /* ---------- sport mode: the board shows a league feed, so the canvas mirrors it read-only ---------- */
  const NBA = [["hawks","ATL"],["celtics","BOS"],["nets","BKN"],["hornets","CHA"],["bulls","CHI"],["cavaliers","CLE"],["mavericks","DAL"],["nuggets","DEN"],["pistons","DET"],["warriors","GSW"],["rockets","HOU"],["pacers","IND"],["clippers","LAC"],["lakers","LAL"],["grizzlies","MEM"],["heat","MIA"],["bucks","MIL"],["timberwolves","MIN"],["pelicans","NOP"],["knicks","NYK"],["thunder","OKC"],["magic","ORL"],["76ers","PHI"],["suns","PHX"],["trail blazers","POR"],["blazers","POR"],["kings","SAC"],["spurs","SAS"],["raptors","TOR"],["jazz","UTA"],["wizards","WAS"]];
  const AFL = [["port adelaide","PTA"],["adelaide","ADE"],["north melbourne","NTH"],["melbourne","MEL"],["west coast","WCE"],["western bulldogs","WBD"],["bulldogs","WBD"],["gold coast","GCS"],["greater western","GWS"],["giants","GWS"],["gws","GWS"],["brisbane","BRL"],["lions","BRL"],["carlton","CAR"],["collingwood","COL"],["essendon","ESS"],["fremantle","FRE"],["geelong","GEE"],["hawthorn","HAW"],["richmond","RIC"],["st kilda","STK"],["sydney","SYD"]];
  function abbrOf(name, league) {
    name = String(name || "").trim(); if (!name) return "";
    if (/^[A-Z]{2,4}$/.test(name)) return name;
    const low = name.toLowerCase(), tables = league === "nba" ? [NBA] : league === "afl" ? [AFL] : [NBA, AFL];
    for (const t of tables) { const hit = t.find((e) => low.includes(e[0])); if (hit) return hit[1]; }
    return name.length <= 4 ? name.toUpperCase() : "";
  }
  function sportTarget() {                       // { league, team } when the selected board shows a league, else null
    const b = currentBoard(); if (!b || !b.target.startsWith("league:")) return null;
    const p = b.target.split(":"); return { league: p[1] || "", team: p.slice(2).join(":") };
  }
  const isSport = () => !!sportTarget();
  const sideAbbr = (v, league) => {
    if (v && typeof v === "object") {
      for (const k of ["abbr", "abbreviation", "tricode", "code", "short", "short_name", "shortName", "alias", "name", "team"]) { const a = typeof v[k] === "string" ? abbrOf(v[k], league) : ""; if (a) return a; }
      return "";
    }
    return abbrOf(v, league);
  };
  function matchupFrom(data, st) {               // defensive: the feed shape is not fixed, so any miss falls back to the league/team
    const fallback = (st.team ? abbrOf(st.team, st.league) || st.team : st.league.toUpperCase());
    try {
      let games = Array.isArray(data) ? data : (data && (data.games || data.matches || data.fixtures)) || [data];
      if (!Array.isArray(games)) games = [games];
      const mine = st.team ? games.find((g) => JSON.stringify(g).toLowerCase().includes(st.team.toLowerCase())) : null;
      const g = mine || games[0] || {};
      const home = sideAbbr(g.home || g.home_team || g.homeTeam, st.league), away = sideAbbr(g.away || g.away_team || g.awayTeam, st.league);
      if (home && away) return away + " @ " + home;
    } catch (e) { /* fall through */ }
    return fallback;
  }
  function parseFrame(text) {                    // plain 384 hex, or JSON carrying it
    const t = String(text || "").trim(), direct = toPixels(t); if (direct) return direct;
    try { const j = JSON.parse(t); return toPixels(j.f || j.frame || (j.data && j.data.f)); } catch (e) { return null; }
  }
  let liveSeq = 0;
  async function refreshLive() {
    const st = sportTarget(); if (!st || document.hidden) return;
    const seq = ++liveSeq, q = st.team ? "?team=" + encodeURIComponent(st.team) : "", base = "/v1/" + encodeURIComponent(st.league);
    try {
      const [f, s] = await Promise.all([
        fetch(base + "/frame" + q, { credentials: "omit", cache: "no-store" }).then((r) => (r.ok ? r.text() : "")).catch(() => ""),
        fetch(base + "/state" + q, { credentials: "omit", cache: "no-store" }).then((r) => (r.ok ? r.json() : null)).catch(() => null),
      ]);
      if (seq !== liveSeq || !isSport()) return;
      const px = parseFrame(f); if (px) { state.live = px; drawGrid(); }
      state.matchup = matchupFrom(s, st); $("panelTitle").textContent = state.matchup;
    } catch (e) { /* keep what is shown */ }
  }

  /* ---------- menus ---------- */
  function closeMenus() {
    document.querySelectorAll(".menu.open").forEach((m) => { m.classList.remove("open"); m.querySelector(".menu-btn").setAttribute("aria-expanded", "false"); });
  }
  function initMenus() {
    document.querySelectorAll(".menu-btn").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        const menu = btn.parentElement, was = menu.classList.contains("open");
        closeMenus();
        if (!was) { menu.classList.add("open"); btn.setAttribute("aria-expanded", "true"); }
      });
    });
    document.addEventListener("click", closeMenus);
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeMenus(); });
  }
  function menuItem(label, current, onClick, badge) {
    const b = el("button", "menu-item"); b.type = "button"; b.setAttribute("role", "menuitem");
    if (current) b.setAttribute("aria-current", "true");
    b.appendChild(el("span", "", label)); if (badge) b.appendChild(el("span", "badge", badge));
    b.addEventListener("click", (e) => { e.stopPropagation(); closeMenus(); onClick(); });
    return b;
  }
  function renderMenus() {
    const board = currentBoard(), target = board ? board.target : "";
    // CANVASES: yours (share on hover) and any shared with you
    const cm = $("canvasMenu"); cm.replaceChildren(el("div", "menu-title", "Canvases"));
    visibleCanvases().forEach((c) => {
      const row = el("div", "menu-row");
      row.appendChild(menuItem(c.role === "owner" ? c.name : c.name, target === "canvas:" + c.id, () => showCanvas(c.id), c.role === "owner" ? "" : c.role));
      if (c.role === "owner") row.appendChild(iconButton("share", "Share this canvas", () => openShare(c)));
      cm.appendChild(row);
    });
    if (!visibleCanvases().length) cm.appendChild(el("div", "menu-title", "Press Push to create yours"));
    // SPORTS
    const sm = $("sportsMenu"); sm.replaceChildren(el("div", "menu-title", "Show on this board"));
    state.me.leagues.forEach((l) => {
      const id = "league:" + l;
      sm.appendChild(menuItem(l.toUpperCase(), target === id || target.startsWith(id + ":"), () => setTarget(id)));
    });
    // ACCOUNT: boards, release, sign out
    const am = $("accountMenu"); am.replaceChildren(el("div", "menu-title", "Your boards"));
    state.me.boards.forEach((b, i) => {
      const row = el("div", "menu-row");
      row.appendChild(menuItem("Board " + (i + 1) + " (" + b.id + ")", b.id === state.boardId, () => { state.boardId = b.id; renderMenus(); renderOnline(); applyRole(); }));
      row.appendChild(iconButton("release", "Release this board", () => releaseBoard(b.id)));
      am.appendChild(row);
    });
    if (!state.me.boards.length) am.appendChild(el("div", "menu-title", "No boards yet"));
    am.appendChild(menuItem("+ Add a new Doobit", false, startAdd));
    const row = el("div", "icon-row");
    row.appendChild(iconButton("signout", "Sign out", signOut));
    am.appendChild(row);
  }
  function renderOnline() {
    const pill = $("onlineIndicator");
    const n = state.canvasId ? Number(state.me.online[state.canvasId]) || 0 : 0;
    $("onlineCount").textContent = String(n);
    pill.classList.toggle("none", n === 0);
  }

  /* ---------- views ---------- */
  function render() {
    const on = !!state.me, code = !on || state.adding;       // adding = a signed-in person is attaching another Doobit
    $("signinView").hidden = !code; $("designerView").hidden = code;
    $("userNav").hidden = !on; $("onlineIndicator").hidden = !on || code;
    $("codeCancel").hidden = !state.adding;
    if (code) { $("libraryBar").hidden = true; renderCode(); if (!on) return; }
    if (state.adding) return;
    state.sig = menuSig();
    renderMenus(); renderOnline(); renderLibrary(); applyRole();
  }
  const menuSig = () => JSON.stringify([state.me.boards, state.me.canvases, state.me.leagues, state.boardId]);
  function applyRole() {
    const sport = isSport(), edit = canEdit(), b = currentBoard();
    $("grid").classList.toggle("readonly", !edit && !sport);
    $("grid").classList.toggle("sport", sport);
    $("controlsPanel").classList.toggle("sport", sport);
    $("paintTools").hidden = sport; $("libraryBar").hidden = sport || !state.me;
    $("drawHint").textContent = sport ? "LIVE: THIS IS WHAT YOUR DOOBIT SHOWS" : ""; $("drawHint").hidden = !sport;
    $("teamsBtn").hidden = !sport;
    ["pushBtn", "wipeBtn"].forEach((id) => { $(id).disabled = !edit; });
    $("brightnessSlider").disabled = sport ? !b : !edit;
    const key = sport ? b.target : "canvas";
    if (key !== state.mode) {                                  // the board switched between a sport and the canvas
      state.mode = key;
      if (sport) { state.live = Array(64).fill(BLANK); $("panelTitle").textContent = state.matchup || sportTarget().league.toUpperCase(); refreshLive(); }
      else $("panelTitle").textContent = "DOOBIT DESIGNER";
    }
    drawGrid(); showBrightness(); updateSleepUI();
  }
  function shownBrightness() { const b = currentBoard(); return isSport() ? (b && b.brightness !== null ? b.brightness : DEFAULT_BRIGHTNESS) : state.brightness; }
  function showBrightness() { const v = shownBrightness(); $("brightnessSlider").value = String(v); $("brightVal").textContent = String(v); }

  /* ---------- grid ---------- */
  function buildGrid() {
    const g = $("grid"); g.replaceChildren();
    for (let i = 0; i < 64; i++) { const p = el("div", "pixel"); p.dataset.i = String(i); p.setAttribute("role", "gridcell"); g.appendChild(p); }
    let drawing = false;
    const hit = (e) => { const t = document.elementFromPoint(e.clientX, e.clientY); if (t && t.dataset && t.dataset.i !== undefined && g.contains(t)) paint(Number(t.dataset.i)); };
    g.addEventListener("pointerdown", (e) => { if (!canEdit()) return; drawing = true; hit(e); e.preventDefault(); });
    g.addEventListener("pointermove", (e) => { if (drawing) hit(e); });
    window.addEventListener("pointerup", () => { drawing = false; });
    window.addEventListener("pointercancel", () => { drawing = false; });
  }
  function drawPixel(i) { const v = (isSport() ? state.live : state.pixels)[i]; $("grid").children[i].style.background = v === BLANK ? "" : colourOf(v); }
  function drawGrid() { for (let i = 0; i < 64; i++) drawPixel(i); }
  function paint(i) {
    if (!canEdit()) return;
    const v = state.erasing ? BLANK : $("brushColor").value.slice(1).toLowerCase();
    if (!HEX6.test(v) || state.pixels[i] === v) return;
    state.pixels[i] = v; state.dirty = true; drawPixel(i);
  }
  function toggleEraser() {
    state.erasing = !state.erasing;
    $("eraserTool").setAttribute("aria-pressed", String(state.erasing));
    $("pickerContainer").classList.toggle("show-checker", state.erasing);
    setStatus(state.erasing ? "Eraser Active" : "Brush Active", "active-msg");
  }

  /* ---------- library: presets that fill your canvas. Snapshots; they never change until you save again ---------- */
  function loadPresets() {
    try {
      const raw = JSON.parse(lsGet("doobit_presets") || "[]");
      state.presets = (Array.isArray(raw) ? raw : []).filter((p) => p && toPixels(p.f)).slice(0, MIN_SLOTS)
        .map((p) => ({ f: p.f.toLowerCase(), b: clampB(p.b) }));
    } catch (e) { state.presets = []; }
  }
  const savePresets = () => lsSet("doobit_presets", JSON.stringify(state.presets));
  function renderLibrary() {
    const bar = $("libraryBar"); bar.replaceChildren(el("div", "library-tag", "LIBRARY"));
    for (let i = 0; i < MIN_SLOTS; i++) {
      const p = state.presets[i];
      const card = el("div", "slot-card" + (p ? "" : " empty"));
      const prev = el("div", "slot-preview"), px = p ? toPixels(p.f) : null;
      for (let k = 0; k < 64; k++) { const m = el("div", "mini-pixel"); if (px && px[k] !== BLANK) m.style.background = colourOf(px[k]); prev.appendChild(m); }
      card.append(prev, el("span", "slot-label", p ? "Slot " + (i + 1) : "Empty"));
      if (p) {
        card.tabIndex = 0; card.setAttribute("role", "button"); card.title = "Put this design on your canvas";
        card.addEventListener("click", () => applyPreset(i));
        card.addEventListener("keydown", (e) => { if ((e.key === "Enter" || e.key === " ") && e.target === card) { e.preventDefault(); applyPreset(i); } });
        const d = el("button", "delete-btn", "×"); d.type = "button"; d.setAttribute("aria-label", "Delete slot " + (i + 1));
        d.addEventListener("click", (e) => { e.stopPropagation(); deletePreset(i); });
        card.appendChild(d);
      }
      bar.appendChild(card);
    }
  }
  function saveToLibrary() {
    state.presets.unshift({ f: state.pixels.join(""), b: clampB(state.brightness) });
    state.presets = state.presets.slice(0, MIN_SLOTS);
    savePresets(); renderLibrary(); setStatus("Saved to Library", "success-msg");
  }
  function applyPreset(i) {
    const p = state.presets[i], px = p && toPixels(p.f);
    if (!px || !canEdit()) { if (!canEdit()) setStatus("View only: shared with you", "error-msg"); return; }
    state.pixels = px; state.brightness = clampB(p.b); state.dirty = true;
    drawGrid(); showBrightness(); setStatus("Slot " + (i + 1) + " loaded: press Push to boards", "active-msg");
  }
  function deletePreset(i) {
    if (!confirm("Delete Design in Slot " + (i + 1) + "?")) return;
    state.presets.splice(i, 1); savePresets(); renderLibrary(); setStatus("Slot Deleted", "active-msg");
  }

  /* ---------- canvas actions ---------- */
  async function loadCanvas(id) {
    state.canvasId = id; state.dirty = false; state.pixels = Array(64).fill(BLANK); state.brightness = DEFAULT_BRIGHTNESS;
    renderOnline(); applyRole();
    const r = await api("GET", "/api/canvases/" + encodeURIComponent(id));
    if (state.canvasId !== id) return;                       // moved on while loading
    if (!r.ok) { setStatus(errText(r, "Could not load canvas"), "error-msg"); return; }
    const px = API_canvasFrame(r.data), b = API_canvasBrightness(r.data), c = currentCanvas();
    if (px) state.pixels = px;
    if (b !== null) state.brightness = b;
    applyRole();
    setStatus(c && c.role === "viewer" ? "View only: shared with you" : "Ready to paint", c && c.role === "viewer" ? "active-msg" : "");
    if (c && c.role === "owner") lsSet("doobit_last_canvas", id);
  }
  // From the CANVASES menu: open it in the editor and point the selected board at it.
  async function showCanvas(id) {
    if (id !== state.canvasId && state.dirty && !confirm("Discard unpublished changes?")) return;
    if (id !== state.canvasId) await loadCanvas(id);
    renderMenus();
    const b = currentBoard();
    if (b && b.target !== "canvas:" + id) await setTarget("canvas:" + id);
  }
  async function ensureMyCanvas() {
    let c = state.canvasId ? currentCanvas() : myCanvas();
    if (c) { state.canvasId = c.id; return c; }
    const r = await api("POST", "/api/canvases", { name: CANVAS_NAME });
    if (!r.ok || !r.data || !r.data.id) { setStatus(errText(r, "Could not create your canvas"), "error-msg"); return null; }
    await loadMe(); state.canvasId = String(r.data.id); lsSet("doobit_last_canvas", state.canvasId);
    return currentCanvas();
  }
  async function pushToBoards() {
    if (state.busy) return; state.busy = true;
    $("pushBtn").disabled = true; setStatus("Syncing...", "active-msg");
    try {
      const c = await ensureMyCanvas(); if (!c) return;
      const r = await api("PUT", "/api/canvases/" + encodeURIComponent(c.id) + "/frame", API_frameBody(state.pixels, clampB(state.brightness)));
      if (!r.ok) { setStatus(r.status === 0 ? "Connection Failed" : errText(r, "Push failed"), "error-msg"); return; }
      state.dirty = false;
      const b = currentBoard();                               // point the selected board at this canvas so you see it
      if (b && b.target !== "canvas:" + c.id) {
        const t = await api("POST", "/api/boards/" + encodeURIComponent(b.id) + "/target", { target: "canvas:" + c.id });
        if (!t.ok) { setStatus("Published, but your board could not be switched", "error-msg"); render(); return; }
        b.target = "canvas:" + c.id;
      }
      render(); setStatus("Push Success!", "success-msg");
    } finally { state.busy = false; applyRole(); }
  }
  function wipe() {
    if (!canEdit() || !confirm("Wipe canvas?")) return;
    state.pixels = Array(64).fill(BLANK); state.dirty = true; drawGrid(); setStatus("Canvas Wiped", "active-msg");
  }

  /* ---------- boards ---------- */
  async function setTarget(target) {
    const b = currentBoard(); if (!b) { toast("Sign in with a board first", "error"); return; }
    const r = await api("POST", "/api/boards/" + encodeURIComponent(b.id) + "/target", { target });
    if (!r.ok) { toast(errText(r, "Could not change what the board shows"), "error"); return; }
    b.target = target; state.sig = menuSig(); renderMenus(); applyRole(); toast("Board updated. It switches within a few seconds", "ok");
  }
  async function releaseBoard(id) {
    const b = state.me.boards.find((x) => x.id === id);
    if (!b || !confirm("Release this board? It becomes unclaimed. Hold BOOT on it to sign in again.")) return;
    const r = await api("POST", "/api/boards/" + encodeURIComponent(b.id) + "/release");
    if (!r.ok) { toast(errText(r, "Could not release"), "error"); return; }
    state.mode = ""; await loadMe(); render(); toast("Board released", "ok");
  }
  async function signOut() {
    await api("POST", "/api/signout", {});
    state.me = null; state.boardId = null; state.canvasId = null; state.code = ""; state.dirty = false; state.adding = false;
    render();
  }

  /* ---------- sign in ---------- */
  function buildCodePad() {
    const pad = $("codePad");
    Object.keys(CODE_COLOURS).forEach((k) => {
      const b = el("button", "", k); b.type = "button"; b.style.background = CODE_COLOURS[k]; b.setAttribute("aria-label", CODE_NAMES[k]);
      b.addEventListener("click", () => { if (state.code.length < CODE_LEN) { state.code += k; renderCode(); if (state.code.length === CODE_LEN) submitCode(); } });
      pad.appendChild(b);
    });
    for (let i = 0; i < CODE_LEN; i++) $("codeSlots").appendChild(el("div", "slot"));
    $("codeBack").addEventListener("click", () => { state.code = state.code.slice(0, -1); renderCode(); });
    $("codeCancel").addEventListener("click", cancelAdd);
    $("codeClear").addEventListener("click", () => { state.code = ""; renderCode(); signinMsg("ENTER YOUR CODE", ""); });
  }
  function signinMsg(text, cls) { const m = $("signinMsg"); m.textContent = text; m.className = "message-slot " + cls; }
  function renderCode() {
    Array.from($("codeSlots").children).forEach((s, i) => { const k = state.code[i]; s.classList.toggle("filled", !!k); s.style.background = k ? CODE_COLOURS[k] : ""; });
  }
  function startAdd() {                                  // same colour-code screen as sign-in; the server attaches the board to this person
    state.adding = true; state.code = ""; signinMsg("ENTER YOUR CODE", ""); render();
  }
  function cancelAdd() { state.adding = false; state.code = ""; render(); }
  async function submitCode() {
    signinMsg("Checking...", "active-msg");
    const r = await api("POST", "/api/signin", { code: state.code });
    state.code = ""; renderCode();
    if (!r.ok) {
      signinMsg(r.status === 429 ? "Too many tries. Wait a few minutes" : r.status === 0 ? "Cannot reach the server" : "That code did not work. Hold BOOT again for a fresh one", "error-msg");
      return;
    }
    signinMsg("ENTER YOUR CODE", "");
    const wasAdding = state.adding; state.adding = false; state.mode = "";
    await enter();
    if (wasAdding) toast("Doobit added", "ok");
  }

  /* ---------- sharing ---------- */
  function openShare(c) {
    if (!c || c.role !== "owner") return;
    state.inviteCanvas = c.id; $("linkBox").hidden = true; $("shareDialog").showModal(); refreshShare();
  }
  async function refreshShare() {
    const id = encodeURIComponent(state.inviteCanvas);
    const [inv, mem] = await Promise.all([api("GET", "/api/canvases/" + id + "/invites"), api("GET", "/api/canvases/" + id + "/members")]);
    const il = $("inviteList"); il.replaceChildren();
    const invites = (inv.ok && inv.data && inv.data.invites) || [];
    invites.forEach((i) => {
      const left = Math.max(0, (i.max_uses || 0) - (i.uses || 0));
      const until = !i.expires_at ? "" : i.expires_at - Date.now() / 1000 > 50 * 365 * 86400 ? ", never expires" : ", until " + new Date(i.expires_at * 1000).toLocaleString();
      const li = el("li"); li.appendChild(el("span", "", (i.role || "viewer") + " link, " + left + " use(s) left" + until));
      const b = el("button", "dock-btn", "Revoke"); b.type = "button";
      b.addEventListener("click", async () => { const r = await api("DELETE", "/api/canvases/" + id + "/invites/" + encodeURIComponent(i.id)); if (!r.ok) toast(errText(r, "Could not revoke"), "error"); refreshShare(); });
      li.appendChild(b); il.appendChild(li);
    });
    if (!invites.length) il.appendChild(el("li", "", "None"));
    const ml = $("memberList"); ml.replaceChildren();
    const members = (mem.ok && mem.data && mem.data.members) || [];
    members.forEach((m) => {
      const li = el("li"); li.appendChild(el("span", "", m.id + " (" + m.role + ")"));
      const b = el("button", "dock-btn", "Remove"); b.type = "button";
      b.addEventListener("click", async () => { const r = await api("DELETE", "/api/canvases/" + id + "/members/" + encodeURIComponent(m.id)); if (!r.ok) toast(errText(r, "Could not remove"), "error"); refreshShare(); });
      li.appendChild(b); ml.appendChild(li);
    });
    if (!members.length) ml.appendChild(el("li", "", "Only you"));
  }
  async function createInvite() {
    const uses = Math.max(1, Math.min(50, parseInt($("inviteUses").value, 10) || 1));
    const r = await api("POST", "/api/canvases/" + encodeURIComponent(state.inviteCanvas) + "/invites",
      API_inviteBody($("inviteRole").value, $("inviteTtl").value === "forever" ? "forever" : parseInt($("inviteTtl").value, 10), uses));
    const token = r.ok && r.data && r.data.token;
    if (!token) { toast(errText(r, "Could not create link"), "error"); return; }
    $("linkText").value = location.origin + location.pathname + "#join=" + token;     // secret after #: never sent to the server
    $("linkBox").hidden = false; refreshShare();
  }
  async function copyLink() {
    const t = $("linkText");
    try { await navigator.clipboard.writeText(t.value); toast("Copied", "ok"); } catch (e) { t.select(); toast("Press Ctrl+C to copy", ""); }
  }
  async function redeemFromHash() {
    const m = /^#join=([0-9a-f]{32})$/i.exec(location.hash);
    if (!m) return;
    history.replaceState(null, "", location.pathname + location.search);               // remove the secret from the address bar
    const r = await api("POST", "/api/invites/redeem", { token: m[1] });
    if (!r.ok) { toast(r.status === 429 ? "Too many tries. Wait a moment" : "That invite link is no longer valid", "error"); return; }
    toast("Canvas added. Find it under CANVASES to show it on your board", "ok");
  }

  /* ---------- all teams: names under their 4x8 crests ---------- */
  const teamCache = {};
  // GET /api/teams/<league> -> { teams:[{ name, crest: 192 hex = 32 colours, 4 across x 8 down }] }
  async function openTeams() {
    const st = sportTarget(); if (!st) return;
    $("teamsTitle").textContent = "TEAMS: " + st.league.toUpperCase();
    const grid = $("teamGrid"), msg = $("teamsMsg"); grid.replaceChildren(); msg.hidden = true;
    $("teamsDialog").showModal();
    if (!teamCache[st.league]) {
      msg.textContent = "Loading..."; msg.hidden = false;
      const r = await api("GET", "/api/teams/" + encodeURIComponent(st.league));
      if (r.ok && r.data && Array.isArray(r.data.teams) && r.data.teams.length) teamCache[st.league] = r.data.teams;
      else { msg.textContent = r.ok ? "No team list is available for this league yet." : errText(r, "Could not load the teams"); return; }
    }
    msg.hidden = true;
    teamCache[st.league].forEach((t) => {
      const px = /^[0-9a-fA-F]{192}$/.test(String(t.crest || "")) ? String(t.crest).toLowerCase() : "";
      const card = el("div", "team"), crest = el("div", "crest");
      for (let i = 0; i < 32; i++) { const d = el("i"); const v = px.slice(i * 6, i * 6 + 6); if (v && v !== BLANK) d.style.background = colourOf(v); crest.appendChild(d); }
      card.append(crest, el("span", "", String(t.name || "")));
      grid.appendChild(card);
    });
  }

  /* ---------- sleep and power: per board, times in this browser's timezone ---------- */
  const fmtMin = (m) => { const h = Math.floor(m / 60), mm = String(m % 60).padStart(2, "0"); return ((h + 11) % 12 + 1) + ":" + mm + (h < 12 ? " AM" : " PM"); };
  const toHHMM = (m) => String(Math.floor(m / 60)).padStart(2, "0") + ":" + String(m % 60).padStart(2, "0");
  const fromHHMM = (v) => { const m = /^(\d{2}):(\d{2})$/.exec(v || ""); return m ? Number(m[1]) * 60 + Number(m[2]) : null; };
  function sleepingNow(b) {
    if (!b.sleepOn || b.start === b.end) return false;
    const d = new Date(), m = d.getHours() * 60 + d.getMinutes();
    return b.start < b.end ? m >= b.start && m < b.end : m >= b.start || m < b.end;
  }
  function updateSleepUI() {
    const b = currentBoard(), bar = $("sleepBar"); if (!bar) return;
    bar.disabled = !b;
    let text = "no board", off = false, asleep = false;
    if (b) {
      if (!b.power) { text = "Doobit is OFF"; off = true; }
      else if (!b.sleepOn) text = "off (always on)";
      else { asleep = sleepingNow(b); text = fmtMin(b.start) + " - " + fmtMin(b.end) + (asleep ? " (sleeping now)" : ""); }
    }
    bar.classList.toggle("off", off); bar.classList.toggle("active", asleep);
    $("sleepText").textContent = text;
  }
  function openSleep() {
    const b = currentBoard(); if (!b) return;
    $("powerOn").checked = b.power;
    $("sleepModeOn").checked = b.sleepOn; $("sleepModeOff").checked = !b.sleepOn;
    $("sleepStart").value = toHHMM(b.start); $("sleepEnd").value = toHHMM(b.end);
    syncSleepInputs(); $("sleepDialog").showModal();
  }
  function syncSleepInputs() { const on = $("sleepModeOn").checked; $("sleepStart").disabled = !on; $("sleepEnd").disabled = !on; }
  async function saveSleep() {
    const b = currentBoard(); if (!b) return;
    const on = $("sleepModeOn").checked, start = fromHHMM($("sleepStart").value), end = fromHHMM($("sleepEnd").value);
    if (on && (start === null || end === null)) { toast("Pick a sleep and a wake time", "error"); return; }
    const body = { power: $("powerOn").checked, sleep_on: on, tz_offset: -new Date().getTimezoneOffset() };
    try { body.tz = Intl.DateTimeFormat().resolvedOptions().timeZone; } catch (e) { /* offset still works */ }
    if (start !== null) body.start = start;
    if (end !== null) body.end = end;
    if (!body.tz) delete body.tz;
    const r = await API_settings(b, body);
    if (!r.ok) { toast(errText(r, "Could not save"), "error"); return; }
    b.power = body.power; b.sleepOn = on; if (start !== null) b.start = start; if (end !== null) b.end = end;
    state.sig = menuSig(); $("sleepDialog").close(); updateSleepUI(); toast("Saved. The board follows it within a few seconds", "ok");
  }
  let brightTimer = 0;
  function sendBoardBrightness(v) {                // sport mode: the slider sets this board's brightness (canvases keep their own)
    const b = currentBoard(); if (!b) return;
    b.brightness = v; clearTimeout(brightTimer);
    brightTimer = setTimeout(async () => { const r = await API_settings(b, { brightness: v }); if (!r.ok) toast(errText(r, "Could not set brightness"), "error"); }, 400);
  }

  /* ---------- start ---------- */
  async function enter() {
    const ok = await loadMe(); if (!ok) { render(); return; }
    if (!myCanvas() && state.me.boards.length) {              // a signed-in board owner always has their one canvas
      const r = await api("POST", "/api/canvases", { name: CANVAS_NAME });
      if (r.ok) await loadMe();
    }
    const mine = myCanvas(), first = mine || visibleCanvases()[0];
    render();
    if (first) await loadCanvas(first.id);
    renderMenus();
  }
  async function refreshQuietly() {
    if (document.hidden || !state.me || state.busy) return;
    const ok = await loadMe(); if (!ok) return;
    renderOnline();
    const sig = menuSig();
    if (sig !== state.sig && !document.querySelector(".menu.open")) { state.sig = sig; renderMenus(); applyRole(); }
  }

  function init() {
    loadPresets(); buildGrid(); buildCodePad(); initMenus();
    $("eraserTool").addEventListener("click", toggleEraser);
    $("brushColor").addEventListener("input", () => { if (state.erasing) toggleEraser(); });
    $("pushBtn").addEventListener("click", pushToBoards);
    $("saveBtn").addEventListener("click", saveToLibrary);
    $("wipeBtn").addEventListener("click", wipe);
    $("brightnessSlider").addEventListener("input", (e) => {
      const v = clampB(e.target.value); $("brightVal").textContent = String(v);
      if (isSport()) sendBoardBrightness(v); else { state.brightness = v; state.dirty = true; }
    });
    $("sleepBar").addEventListener("click", openSleep);
    $("teamsBtn").addEventListener("click", openTeams);
    $("sleepSave").addEventListener("click", saveSleep);
    ["sleepModeOn", "sleepModeOff"].forEach((id) => $(id).addEventListener("change", syncSleepInputs));
    $("inviteCreate").addEventListener("click", createInvite);
    $("linkCopy").addEventListener("click", copyLink);
    window.addEventListener("beforeunload", (e) => { if (state.dirty) { e.preventDefault(); e.returnValue = ""; } });
    document.addEventListener("visibilitychange", refreshQuietly);
    setInterval(refreshQuietly, 10000);
    setInterval(updateSleepUI, 60000); setInterval(refreshLive, 10000); updateSleepUI();
    redeemFromHash().then(enter);
  }
  init();
})();
