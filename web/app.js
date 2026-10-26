// Goodminton — điều khiển phiếu hẹn đặt sân.
const $ = id => document.getElementById(id);

const HOURS = ["06:00", "08:00", "10:00", "14:00", "16:00", "18:00", "20:00"];
const AREAS = ["Tonkin", "S1", "S2", "Masteri", "MIK"];   // lọc theo chuỗi con tên khu
const WD = ["CN", "T2", "T3", "T4", "T5", "T6", "T7"];

const state = {
  pick: { hours: [], areas: [], date: "" },   // hours giữ thứ tự ưu tiên
  sniper: {},             // cấu hình sniper từ server (giữ nguyên các field không chỉnh trên UI)
  phone: "",
  hasPassword: false,
  token: null,            // kết quả /api/token-status
  running: false,
  fireAtServer: "",       // giờ bắn server tính khi đang hẹn
  ticket: "draft",        // draft | armed | firing | success | failed | cancelled
  result: "",
  offsetMs: null,
  printedAt: null,        // lúc phiếu được "in" (vào trạng thái hẹn giờ)
};

// ---------- tiện ích ngày giờ ----------
const pad = n => String(n).padStart(2, "0");
const ymd = d => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const dm = d => `${d.getDate()}/${d.getMonth() + 1}`;
const hms = d => `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
function fromYmd(s) { const [y, m, d] = s.split("-").map(Number); return new Date(y, m - 1, d); }
function addDays(d, n) { const x = new Date(d); x.setDate(x.getDate() + n); return x; }
function today() { const d = new Date(); d.setHours(0, 0, 0, 0); return d; }
function dayName(d) {
  const diff = Math.round((d - today()) / 86400000);
  if (diff === 0) return "hôm nay";
  if (diff === 1) return "ngày mai";
  return `${WD[d.getDay()]} ${dm(d)}`;
}
function hourEnd(h) { return `${pad(Number(h.slice(0, 2)) + 2)}:00`; }

// Giờ bắn = 1 ngày trước ngày chơi, lúc giờ mở + độ trễ (giống app/config.py::compute_fire_at).
function previewFireAt() {
  if (!state.pick.date) return null;
  const [hh, mm] = (state.sniper.open_time || "08:30").split(":").map(Number);
  const d = addDays(fromYmd(state.pick.date), -1);
  d.setHours(hh, mm, 0, 0);
  return new Date(d.getTime() + (state.sniper.fire_bias_ms ?? 700));
}
function fireAt() {
  if ((state.ticket === "armed" || state.ticket === "firing") && state.fireAtServer) return new Date(state.fireAtServer);
  return previewFireAt();
}

// ---------- API ----------
async function api(path, opts = {}) {
  const r = await fetch(path, opts);
  let j = {};
  try { j = await r.json(); } catch { /* body rỗng */ }
  return { ok: r.ok && j.ok !== false, status: r.status, ...j };
}
const post = (path, body) => api(path, {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: body ? JSON.stringify(body) : undefined,
});

// ---------- nhật ký ----------
const LOG_MAX = 400;
function classify(msg) {
  if (/^\s*(✅|🎉)/.test(msg)) return "ok";
  if (/^\s*(⛔|❌|💥|🛑)/.test(msg)) return "bad";
  if (/^\s*🚀/.test(msg)) return "fire";
  if (/^\s{2,}/.test(msg)) return "sub";
  return "";
}
function clean(msg) {
  // bỏ emoji đầu dòng — màu chữ đã nói trạng thái
  return msg.replace(/^(\s*)(?:[⌀-⏿☀-➿⬀-⯿\u{1F000}-\u{1FAFF}←-⇿—]️?\s*)+/u, "$1");
}
function logLine(msg, kind) {
  const box = $("lines");
  $("logEmpty")?.remove();
  const stick = box.scrollHeight - box.scrollTop - box.clientHeight < 24;
  const row = document.createElement("div");
  row.className = "ln " + (kind ?? classify(msg));
  const t = document.createElement("time");
  t.textContent = hms(new Date());
  const s = document.createElement("span");
  s.textContent = clean(msg);
  row.append(t, s);
  box.append(row);
  while (box.children.length > LOG_MAX) box.firstChild.remove();
  if (stick) box.scrollTop = box.scrollHeight;
}
$("clearLog").onclick = () => {
  $("lines").innerHTML = '<p class="empty" id="logEmpty">Đã xoá. Dòng mới sẽ hiện ở đây.</p>';
};

// Đọc nhật ký server để biết phiếu đang ở bước nào.
function onServerLog(msg) {
  logLine(msg);
  const m = msg.match(/offset\s*=\s*(-?\d+)\s*ms/);
  if (m) { state.offsetMs = Number(m[1]); renderTicket(); }
  if (/ĐÃ HẸN GIỜ/.test(msg)) { state.result = ""; state.offsetMs = null; setTicket("armed"); }
  else if (/🚀 BẮN/.test(msg)) setTicket("firing");
  else if (/TRÚNG/.test(msg)) { state.result = msg.replace(/^.*?TRÚNG[^:]*:\s*/, ""); setTicket("success"); }
  else if (/Không đặt được|Dừng \(lỗi/.test(msg)) { state.result = msg.replace(/^.*?(Kết quả cuối|thử lại\)):\s*/, ""); setTicket("failed"); }
  else if (/Sai tài khoản|Không đăng nhập được|Lỗi phiên bắn/.test(msg)) { state.result = clean(msg); setTicket("failed"); }
  else if (/HUỶ lịch bắn/.test(msg)) setTicket("cancelled");
  if (/Kết thúc phiên/.test(msg)) refreshStatus();
}

let ws;
function connectWS() {
  ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
  ws.onopen = () => setConn(true);
  ws.onclose = () => { setConn(false); setTimeout(connectWS, 1500); };
  ws.onmessage = e => onServerLog(e.data);
}
function setConn(on) {
  $("ws").dataset.on = on;
  const p = $("logConn");
  p.dataset.tone = on ? "ok" : "wait";
  p.lastElementChild.textContent = on ? `realtime · ${location.host}` : "mất kết nối, đang nối lại…";
}

// ---------- lựa chọn ----------
function renderAreas() {
  const box = $("areas");
  box.replaceChildren(...AREAS.map(a => {
    const b = document.createElement("button");
    b.type = "button"; b.className = "chip"; b.textContent = a;
    b.setAttribute("aria-pressed", state.pick.areas.includes(a));
    b.onclick = () => { toggle(state.pick.areas, a); renderAreas(); changed(); };
    return b;
  }));
}

function renderDays() {
  const box = $("days");
  const t0 = today();
  box.replaceChildren(...Array.from({ length: 7 }, (_, i) => {
    const d = addDays(t0, i);
    const v = ymd(d);
    const b = document.createElement("button");
    b.type = "button"; b.className = "cell";
    const small = document.createElement("small");
    const big = document.createElement("b");
    small.textContent = i === 0 ? `${WD[d.getDay()]} · hôm nay` : WD[d.getDay()];
    big.textContent = dm(d);
    b.append(small, big);
    if (i === 0) {
      b.classList.add("off"); b.disabled = true;
      b.title = "Ngày hôm nay đã mở đặt từ hôm qua";
    } else {
      b.setAttribute("aria-pressed", state.pick.date === v);
      b.setAttribute("aria-label", `${dayName(d)}, ${dm(d)}`);
      b.onclick = () => { state.pick.date = v; renderDays(); changed(); };
    }
    if (i === 1) { const tag = document.createElement("span"); tag.className = "tag"; tag.textContent = "MAI"; b.append(tag); }
    return b;
  }));
  renderDayHint();
}

function renderDayHint() {
  const el = $("dayHint");
  const f = previewFireAt();
  el.classList.remove("warn");
  if (!f) { el.textContent = "Chọn ngày muốn chơi."; return; }
  if (f.getTime() <= Date.now()) {
    el.classList.add("warn");
    el.innerHTML = "Sân ngày này <b>đã mở đặt</b>. Bấm hẹn giờ là đặt ngay.";
  } else {
    el.innerHTML = `Sẽ bắn lúc <b>${fmtFire(f)}</b> ${dayName(dayOf(f))}, ngay khi sân mở.`;
  }
}

const dayOf = d => new Date(d.getFullYear(), d.getMonth(), d.getDate());
// 08:30 + 700ms -> "08:30:00,7"
function fmtFire(f) { return `${hms(f)},${Math.floor(f.getMilliseconds() / 100)}`; }

function renderHours() {
  const box = $("hours");
  box.replaceChildren(...HOURS.map(h => {
    const idx = state.pick.hours.indexOf(h);
    const b = document.createElement("button");
    b.type = "button"; b.className = "cell";
    b.setAttribute("aria-pressed", idx >= 0);
    b.setAttribute("aria-label", `${h} đến ${hourEnd(h)}${idx >= 0 ? `, ưu tiên ${idx + 1}` : ""}`);
    const big = document.createElement("b"); big.textContent = h;
    const small = document.createElement("small"); small.textContent = `đến ${hourEnd(h)}`;
    b.append(big, small);
    if (idx >= 0) { const tag = document.createElement("span"); tag.className = "tag"; tag.textContent = `#${idx + 1}`; b.append(tag); }
    b.onclick = () => { toggle(state.pick.hours, h); renderHours(); changed(); };
    return b;
  }));
  const [a, b] = state.pick.hours;
  $("hourHint").innerHTML = !a
    ? "Bấm theo thứ tự ưu tiên. Ca bấm trước được thử trước."
    : b
      ? `Thử <b>${a}</b> trước, hết sân thì lấy <b>${b}</b>${state.pick.hours.length > 2 ? ", rồi tới các ca sau" : ""}.`
      : `Chỉ thử ca <b>${a}</b>. Chọn thêm ca dự phòng nếu muốn.`;
}

function toggle(arr, v) { const i = arr.indexOf(v); if (i >= 0) arr.splice(i, 1); else arr.push(v); }

function renderAdvSum() {
  const codes = splitList($("courtCodes").value);
  $("advSum").innerHTML = `Mã sân <b>${codes.length ? escapeHtml(codes.join(", ")) : "bất kỳ"}</b> · Giờ mở <b>${escapeHtml(state.sniper.open_time || "08:30")}</b>`;
  $("openShow").textContent = state.sniper.open_time || "08:30";
}

const splitList = s => (s || "").split(",").map(x => x.trim()).filter(Boolean);
const escapeHtml = s => s.replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

// ---------- lưu cấu hình (tự động) ----------
let saveTimer;
function changed() {
  renderAdvSum();
  renderDayHint();
  renderTicket();
  clearTimeout(saveTimer);
  saveTimer = setTimeout(saveTarget, 450);
}

function targetBody() {
  return {
    target: {
      utility_id: 78,
      date: state.pick.date,
      want_hours: state.pick.hours,
      area_names: state.pick.areas,
      court_codes: splitList($("courtCodes").value),
    },
    // Giữ nguyên mọi field sniper khác (bias, burst, armed...) — chỉ đổi lịch + giờ mở.
    sniper: { ...state.sniper, auto_schedule: false, days_ahead: 1, open_time: state.sniper.open_time || "08:30" },
  };
}

async function saveTarget() {
  clearTimeout(saveTimer);
  if (state.running) return;
  const r = await post("/api/config", targetBody());
  $("saveState").textContent = r.ok ? `Đã lưu lúc ${hms(new Date())}` : "Không lưu được cấu hình";
  if (r.ok) await loadConfig(false);
}

$("courtCodes").addEventListener("input", changed);
$("openTime").addEventListener("change", e => {
  if (/^\d{2}:\d{2}$/.test(e.target.value)) { state.sniper.open_time = e.target.value; changed(); }
});

async function loadConfig(applyPick = true) {
  const c = await api("/api/config");
  state.sniper = c.sniper || {};
  state.phone = c.phone || "";
  state.hasPassword = !!c.has_password;
  if (applyPick) {
    const t = c.target || {};
    state.pick.hours = (t.want_hours || []).filter(h => HOURS.includes(h));
    state.pick.areas = (t.area_names || []).filter(a => AREAS.includes(a));
    const tomorrow = ymd(addDays(today(), 1));
    state.pick.date = t.date && t.date >= tomorrow && t.date <= ymd(addDays(today(), 6)) ? t.date : tomorrow;
    $("phone").value = state.phone;
    $("courtCodes").value = (t.court_codes || []).join(", ");
    $("openTime").value = state.sniper.open_time || "08:30";
    renderAreas(); renderDays(); renderHours(); renderAdvSum();
  }
  $("password").placeholder = state.hasPassword ? "Đã lưu · để trống để dùng lại" : "Nhập mật khẩu";
  renderTicket();
}

// ---------- đăng nhập + token ----------
$("loginForm").addEventListener("submit", async e => {
  e.preventDefault();
  const phone = $("phone").value.trim();
  const password = $("password").value;
  if (!phone) return setLogin("bad", "Nhập số điện thoại trước.");
  if (!password && !state.hasPassword) return setLogin("bad", "Nhập mật khẩu trước.");
  busy($("loginBtn"), true, "Đang đăng nhập…");
  try {
    await post("/api/config", { account: { phone, password: password || undefined } });
    const r = await post("/api/login");
    $("password").value = "";
    if (r.ok) setLogin("ok", r.verified === false ? "Đăng nhập OK, nhưng chưa xác minh được token." : "Đăng nhập OK. Token đã lưu cho giờ bắn.");
    else setLogin("bad", `Đăng nhập lỗi: ${r.error || "HTTP " + r.status}`);
  } catch {
    setLogin("bad", "Không gọi được máy chủ Goodminton. Kiểm tra uvicorn còn chạy.");
  } finally {
    busy($("loginBtn"), false);
    await loadConfig(false);
    await refreshToken();
  }
});

function setLogin(tone, text) { $("loginStatus").dataset.tone = tone; $("loginText").textContent = text; }

function busy(btn, on, label) {
  if (on) { btn.dataset.label = btn.innerHTML; btn.textContent = label; btn.disabled = true; btn.setAttribute("aria-busy", "true"); }
  else { if (btn.dataset.label) btn.innerHTML = btn.dataset.label; btn.disabled = false; btn.removeAttribute("aria-busy"); }
}

// Đọc hạn token từ JWT cục bộ — không gọi Vinhomes.
async function refreshToken() {
  let j;
  try { j = await api("/api/token-status"); } catch { return; }
  state.token = j;
  const pill = $("tokenPill");
  if (!j.logged_in) {
    pill.dataset.tone = "idle"; $("tokenText").textContent = "Chưa đăng nhập";
    if ($("loginStatus").dataset.tone !== "bad") setLogin("idle", "Đăng nhập trước để token sẵn sàng lúc bắn.");
  } else if (j.expired) {
    pill.dataset.tone = "bad"; $("tokenText").textContent = "Token hết hạn";
    setLogin("bad", "Token đã hết hạn. Đăng nhập lại.");
  } else {
    const s = Math.max(0, Math.round(j.seconds_left || 0));
    const left = `${Math.floor(s / 3600)}g${pad(Math.floor(s % 3600 / 60))}p`;
    pill.dataset.tone = "ok"; $("tokenText").textContent = `Token còn hạn ~${left}`;
    if ($("loginStatus").dataset.tone !== "bad") {
      const exp = j.expires_at ? new Date(j.expires_at) : null;
      setLogin("ok", `Token còn hạn ~${left}${exp ? ` · hết hạn ${hms(exp).slice(0, 5)} ${dayName(dayOf(exp))}` : ""}`);
    }
  }
  renderTicket();
}

// Gọi THẬT lên Vinhomes (tốn 1 request).
$("checkBtn").onclick = async () => {
  const p = $("checkText");
  busy($("checkBtn"), true, "Đang kiểm tra…");
  p.dataset.tone = "";
  try {
    const j = await post("/api/token-check");
    if (!("live" in j)) { p.dataset.tone = "bad"; p.textContent = j.error || "Chưa đăng nhập."; }
    else if (j.live) { p.dataset.tone = "ok"; p.textContent = `Token còn sống (HTTP ${j.http_status}) lúc ${hms(new Date())}.`; }
    else { p.dataset.tone = "bad"; p.textContent = `Token không dùng được (HTTP ${j.http_status}). Đăng nhập lại.`; }
  } catch {
    p.dataset.tone = "bad"; p.textContent = "Không gọi được máy chủ Goodminton.";
  } finally { busy($("checkBtn"), false); }
};

// ---------- phiếu ----------
function setTicket(s) {
  const prev = state.ticket;
  state.ticket = s;
  const tk = $("ticket");
  if (s === "armed" && prev !== "armed") state.printedAt = new Date();
  if (prev === "draft" && s !== "draft") {
    tk.classList.remove("printing"); void tk.offsetWidth; tk.classList.add("printing");
  }
  renderTicket();
  lockForm(s === "armed" || s === "firing");
}
$("ticket").addEventListener("animationend", e => { if (e.animationName === "print") e.currentTarget.classList.remove("printing"); });

function renderTicket() {
  const tk = $("ticket");
  const s = state.ticket;
  tk.dataset.state = s;
  const f = fireAt();
  const play = state.pick.date ? fromYmd(state.pick.date) : null;
  const hours = state.pick.hours;

  $("tkTitle").textContent = s === "draft" ? "PHIẾU NHÁP" : "PHIẾU HẸN ĐẶT SÂN";
  if (f) {
    $("tkFire").textContent = hms(f).slice(0, 5);
    const tenth = Math.floor(f.getMilliseconds() / 100);
    $("tkFireMs").textContent = !f.getSeconds() && tenth ? `,${tenth}` : "";
    $("tkFireExact").textContent = fmtFire(f);
    const past = f.getTime() <= Date.now() && s === "draft";
    $("tkFireLabel").textContent = past ? "Sân đã mở từ" : "Gọi số lúc";
    $("tkFireDay").textContent = `${cap(dayName(dayOf(f)))} · ${WD[f.getDay()]} ${dm(f)}`;
  }
  $("tkNo").textContent = play ? `${pad(play.getDate())}${pad(play.getMonth() + 1)}-${hours[0] ? hours[0].slice(0, 2) : "00"}` : "—";
  $("tkDate").textContent = play ? `${WD[play.getDay()]} ${dm(play)}` : "—";
  $("tkArea").textContent = state.pick.areas.length ? state.pick.areas.join(", ") : "Mọi khu";
  const codes = splitList($("courtCodes").value);
  if (codes.length) $("tkArea").textContent += ` · ${codes.join(", ")}`;
  $("tkHours").innerHTML = hours.length
    ? escapeHtml(hours.join(" → ")) + (hours.length > 1 ? " <em>(ưu tiên)</em>" : "")
    : "<em>Chưa chọn</em>";
  $("tkAcc").textContent = maskPhone($("phone").value || state.phone) || "—";

  const key = $("stKey"), note = $("stNote"), capEl = $("cdCap");
  const stamp = $("stamp");
  stamp.textContent = { success: "ĐÃ ĐẶT SÂN", failed: "KHÔNG ĐẶT ĐƯỢC", cancelled: "ĐÃ HUỶ" }[s] || "";
  capEl.textContent = "Còn";
  if (s === "draft") {
    key.textContent = "CHƯA HẸN GIỜ";
    note.textContent = !hours.length ? "Chọn ít nhất một ca giờ" : !tokenOk() && !state.hasPassword ? "Đăng nhập rồi bấm hẹn giờ" : "Bấm hẹn giờ để in phiếu";
    $("tkFoot").textContent = "Phiếu chỉ là bản nháp cho tới khi bấm hẹn giờ";
  } else if (s === "armed") {
    key.textContent = "ĐANG GIỮ CHỖ";
    note.textContent = state.offsetMs != null ? `Đồng hồ máy chủ lệch ${fmtOffset(state.offsetMs)}` : "Tool tự đo giờ máy chủ sát giờ bắn";
    $("tkFoot").textContent = `Giữ máy và server mở tới khi gọi số${state.printedAt ? ` · In lúc ${hms(state.printedAt)}` : ""}`;
  } else if (s === "firing") {
    key.textContent = "ĐANG BẮN";
    note.textContent = state.offsetMs != null ? `Lệch máy chủ ${fmtOffset(state.offsetMs)}` : "Đang gửi lệnh đặt";
    $("tkFoot").textContent = "Đang đặt sân, xem nhật ký bên dưới";
  } else {
    capEl.textContent = "";
    key.textContent = { success: "ĐÃ ĐẶT", failed: "KHÔNG ĐẶT ĐƯỢC", cancelled: "ĐÃ HUỶ LỊCH" }[s];
    note.textContent = s === "cancelled" ? "Lịch bắn đã được huỷ" : (state.result || "Xem nhật ký để biết chi tiết");
    $("tkFoot").textContent = s === "success" ? "Mở app Vinhomes Resident để xem vé" : "Chỉnh lựa chọn rồi hẹn giờ lại";
  }

  const arm = $("armBtn");
  const active = s === "armed" || s === "firing";
  arm.disabled = active;
  arm.innerHTML = active ? `Đã hẹn giờ <small>${s === "firing" ? "ĐANG BẮN" : "ĐANG GIỮ CHỖ"}</small>`
    : previewFireAt() && previewFireAt().getTime() <= Date.now() ? "Đặt sân ngay <small>LẤY SỐ</small>"
    : "Hẹn giờ đặt sân <small>LẤY SỐ</small>";
  $("stopBtn").disabled = !active;
  tick();
}

function tokenOk() { return state.token && state.token.logged_in && !state.token.expired; }
function maskPhone(p) { p = (p || "").replace(/\s+/g, ""); return p.length >= 7 ? `${p.slice(0, 4)} ••• ${p.slice(-3)}` : p; }
function fmtOffset(ms) { return `${ms < 0 ? "−" : "+"}${(Math.abs(ms) / 1000).toFixed(3).replace(".", ",")}s`; }
const cap = s => s.charAt(0).toUpperCase() + s.slice(1);

function lockForm(on) {
  document.querySelector(".work").classList.toggle("locked", on);
  document.querySelectorAll(".work .chip, .work .cell:not(.off), #courtCodes, #openTime").forEach(el => { el.disabled = on; });
  $("saveState").textContent = on ? "Đang giữ chỗ · huỷ lịch để thay đổi"
    : `Sân mở lúc ${state.sniper.open_time || "08:30"} mỗi ngày cho ngày hôm sau`;
}

// ---------- hẹn giờ / huỷ ----------
$("armBtn").onclick = async () => {
  const msg = $("actMsg");
  msg.dataset.tone = "";
  if (!state.pick.hours.length) { msg.dataset.tone = "bad"; msg.textContent = "Chưa chọn giờ chơi. Bấm ít nhất một ca."; return; }
  if (!($("phone").value.trim() || state.phone) || (!state.hasPassword && !tokenOk())) {
    msg.dataset.tone = "bad"; msg.textContent = "Chưa có tài khoản. Đăng nhập trước."; $("phone").focus(); return;
  }
  busy($("armBtn"), true, "Đang in phiếu…");
  try {
    await saveTarget();
    const r = await post("/api/start");
    if (!r.ok) { msg.dataset.tone = "bad"; msg.textContent = r.error || `Không hẹn giờ được (HTTP ${r.status}).`; return; }
    msg.textContent = "";
    await refreshStatus();
    if (state.ticket === "draft") setTicket("armed");
  } catch {
    msg.dataset.tone = "bad"; msg.textContent = "Không gọi được máy chủ Goodminton.";
  } finally {
    busy($("armBtn"), false);
    renderTicket();
  }
};

$("stopBtn").onclick = async () => {
  const r = await post("/api/stop");
  const msg = $("actMsg");
  if (!r.ok) { msg.dataset.tone = "bad"; msg.textContent = r.error || "Không huỷ được."; }
  else { msg.dataset.tone = ""; msg.textContent = ""; }
  setTimeout(refreshStatus, 300);
};

async function refreshStatus() {
  let j;
  try { j = await api("/api/status"); } catch { return; }
  state.running = !!j.running;
  state.fireAtServer = j.fire_at || "";
  if (state.running && !["armed", "firing"].includes(state.ticket)) setTicket("armed");
  if (!state.running && ["armed", "firing"].includes(state.ticket)) setTicket(state.result ? "failed" : "cancelled");
  if (!state.running && document.querySelector(".work.locked")) lockForm(false);
}

// ---------- đồng hồ ----------
function tick() {
  const now = new Date();
  $("clock").textContent = `${WD[now.getDay()]} ${dm(now)} · ${hms(now)}`;
  const el = $("countdown");
  const s = state.ticket;
  if (s === "success" || s === "failed" || s === "cancelled") { el.textContent = ""; return; }
  const f = fireAt();
  if (!f) { el.textContent = "--:--:--"; return; }
  const diff = f.getTime() - now.getTime();
  if (diff <= 0 && s === "draft") { $("cdCap").textContent = "Bắn"; el.textContent = "Ngay"; return; }
  $("cdCap").textContent = "Còn";
  if (diff <= 0) { el.textContent = "00:00.000"; return; }
  const sec = Math.floor(diff / 1000);
  if (diff < 60000 && s !== "draft") el.textContent = `00:${pad(sec)}.${String(diff % 1000).padStart(3, "0")}`;
  else el.textContent = `${pad(Math.floor(sec / 3600))}:${pad(Math.floor(sec % 3600 / 60))}:${pad(sec % 60)}`;
}

// ---------- khởi động ----------
(async function init() {
  connectWS();
  renderAreas(); renderDays(); renderHours();
  await loadConfig();
  await Promise.all([refreshToken(), refreshStatus()]);
  setInterval(tick, 53);
  setInterval(refreshToken, 30000);
  setInterval(refreshStatus, 4000);
  setInterval(() => { renderDayHint(); }, 30000);
  // Qua nửa đêm thì dải ngày phải dời theo.
  let day = ymd(today());
  setInterval(() => { if (ymd(today()) !== day) { day = ymd(today()); renderDays(); } }, 60000);
})();
