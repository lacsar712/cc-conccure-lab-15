/* 混凝土试块养护台 · 龄期台账
 * conccure-15：龄期页是“龄期读名册空”的执行口——
 * 活表 /api/ages 照常维护；名册龄期表只读 /api/ages/roster-view 的快照集合，
 * 无齐套 formal 名册时 ages=[] 且红灯，绝不回退活表凑数。
 */
(function () {
  const api = "/api/ages";
  const title = "龄期台账";
  const $ = (id) => document.getElementById(id);

  function esc(v) {
    return String(v == null ? "" : v)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  async function refresh() {
    const rows = await CU.get(api);
    CU.renderTable($("data-table"), rows.items || [], ["id", "status", "note"]);
    const sum = await CU.get(api + "/summary");
    $("summary-box").textContent = JSON.stringify(sum, null, 2);
  }

  // ---- 名册龄期读口 + 灯 ----
  function renderAgeView(data) {
    const lamp = $("age-lamp");
    const line = $("age-light-text");
    const green = data && data.light === "green";
    const lit = !!(data && data.seal_lit);
    let cls = "off";
    let text = "龄期灯不亮 · 读名册为空";
    if (green && lit) { cls = "green"; text = "龄期出证灯亮 · 读已签发名册"; }
    else if (green) { cls = "amber"; text = "名册齐套已冻结 · 龄期读快照"; }
    else if (data && data.state === "broken_binding") { cls = "red"; text = "签发键断链 · 龄期灯红"; }
    else if (data && data.state === "incomplete") { cls = "red"; text = "名册残缺 · 龄期读名册为空"; }
    else if (data && data.state === "missing") { cls = "red"; text = "缺名册快照 · 龄期读名册为空"; }
    if (lamp) { lamp.className = "lamp " + cls; lamp.textContent = text; }
    if (line) {
      const parts = [];
      if (data && data.code) parts.push("code=" + data.code);
      if (data && data.reason) parts.push(data.reason);
      if (data && data.snapshot_id) parts.push("snapshot_id=" + data.snapshot_id);
      if (data && data.checked_at) parts.push("checked_at=" + data.checked_at);
      line.textContent = parts.join(" · ") || "查询完成。";
      line.className = "roster-state-line " + (green ? "roster-ok" : "roster-missing");
    }
  }

  function renderFrozenAges(rows) {
    const box = $("age-roster-table");
    if (!box) return;
    if (!rows || !rows.length) {
      box.innerHTML = '<p class="roster-missing">名册快照中无龄期行（名册未落 / 残缺）：龄期读名册为空。' +
        '下方“在仓数据”是活表，仅供日常台账，不得作为出证口径。</p>';
      return;
    }
    box.innerHTML = "<table><thead><tr>" +
      "<th>age_no</th><th>grade_no</th><th>days</th><th>status</th><th>note</th><th>row_key</th>" +
      "</tr></thead><tbody>" +
      rows.map((r) => "<tr>" +
        "<td>" + esc(r.age_no) + "</td>" +
        "<td>" + esc(r.grade_no) + "</td>" +
        "<td>" + esc(r.days) + "</td>" +
        "<td>" + esc(r.status) + "</td>" +
        "<td>" + esc(r.note) + "</td>" +
        "<td class='muted'>" + esc(r.row_key || "") + "</td>" +
        "</tr>").join("") + "</tbody></table>" +
      '<p class="muted">以上为冻结时点快照副本（共 ' + rows.length + " 行）；冻结后活龄期改动（含天数修改/新增行）不进快照。</p>";
  }

  async function refreshRosterView() {
    const no = ($("age-report-no").value || "").trim();
    const ref = ($("age-ref").value || "").trim();
    const qs = [];
    if (no) qs.push("report_no=" + encodeURIComponent(no));
    if (ref) qs.push("ref=" + encodeURIComponent(ref));
    const url = "/api/ages/roster-view" + (qs.length ? "?" + qs.join("&") : "");
    const data = await CU.get(url);
    renderAgeView(data);
    renderFrozenAges(data.ages || []);
    return data;
  }

  async function autoSelectAndRead() {
    if (!($("age-report-no").value || "").trim() && !($("age-ref").value || "").trim()) {
      try {
        const board = await CU.get("/api/reports/roster-board");
        if (board && board.items && board.items.length) {
          $("age-report-no").value = board.items[0].report_no;
        }
      } catch (_) { /* 保持空作用域红灯空态 */ }
    }
    await refreshRosterView();
  }

  function bind() {
    CU.wireChrome();
    $("btn-refresh").onclick = () => refresh().catch((e) => CU.flash(e, true));
    $("action-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const fd = new FormData(e.target);
        const body = {};
        fd.forEach((v, k) => { body[k] = v; });
        await CU.post(api, body);
        CU.flash(title + "活表已写入（不影响已冻结名册）", false);
        e.target.reset();
        await refresh();
      } catch (ex) { CU.flash(ex, true); }
    };
    $("btn-cross").onclick = async () => {
      try {
        const ref = $("cross-ref").value.trim();
        const out = await CU.get("/api/gate/snapshot?ref=" + encodeURIComponent(ref));
        $("cross-out").textContent = JSON.stringify(out, null, 2);
        CU.renderReadiness($("readiness-box"), out.readiness);
      } catch (ex) { CU.flash(ex, true); }
    };
    $("btn-age-light").onclick = () => refreshRosterView().catch((e) => CU.flash(e, true));
    for (const id of ["age-report-no", "age-ref"]) {
      const el = $(id);
      if (el) el.addEventListener("keydown", (e) => {
        if (e.key === "Enter") { e.preventDefault(); refreshRosterView().catch((ex) => CU.flash(ex, true)); }
      });
    }
  }

  async function start() {
    bind();
    try {
      await CU.boot(title);
      await refresh();
      await autoSelectAndRead();
    } catch (e) { CU.flash(e, true); }
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
