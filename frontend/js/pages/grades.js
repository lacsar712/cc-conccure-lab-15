/* 混凝土试块养护台 · 强度评定
 * conccure-15：本页是“评定源页”的防假绿窗口——
 * 活表 /api/grades 照常录入；出证灯与名册表只读 /api/grades/issuance-light
 * 返回的 formal 齐套快照集合，残册/空册/半修挂键一律红灯。
 */
(function () {
  const api = "/api/grades";
  const title = "强度评定";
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

  // ---- 名册出证灯 + 冻结评定行 ----
  function renderGradeLight(data) {
    const lamp = $("grade-lamp");
    const line = $("grade-light-text");
    const green = data && data.light === "green";
    const lit = !!(data && data.seal_lit);
    let cls = "off";
    let text = "评定灯不亮 · 缺名册快照";
    if (green && lit) { cls = "green"; text = "评定出证灯亮 · 已按名册快照出证"; }
    else if (green) { cls = "amber"; text = "名册齐套已冻结 · 待报告签发"; }
    else if (data && data.state === "broken_binding") { cls = "red"; text = "签发键断链 · 评定灯红（半修不得假绿）"; }
    else if (data && data.state === "incomplete") { cls = "red"; text = "名册残缺 · 评定灯红"; }
    else if (data && data.state === "missing") { cls = "red"; text = "缺名册快照 · 评定灯红"; }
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

  function renderFrozenGrades(rows) {
    const box = $("grade-roster-table");
    if (!box) return;
    if (!rows || !rows.length) {
      box.innerHTML = '<p class="roster-missing">名册快照中无强度评定行：快照未落或名册残缺。' +
        '本表不回退活表——活表中的评定再新也不进未冻结口径。</p>';
      return;
    }
    box.innerHTML = "<table><thead><tr>" +
      "<th>grade_no</th><th>break_no</th><th>mpa</th><th>status</th><th>note</th><th>row_key</th>" +
      "</tr></thead><tbody>" +
      rows.map((r) => "<tr>" +
        "<td>" + esc(r.grade_no) + "</td>" +
        "<td>" + esc(r.break_no) + "</td>" +
        "<td>" + esc(r.mpa) + "</td>" +
        "<td>" + esc(r.status) + "</td>" +
        "<td>" + esc(r.note) + "</td>" +
        "<td class='muted'>" + esc(r.row_key || "") + "</td>" +
        "</tr>").join("") + "</tbody></table>" +
      '<p class="muted">以上为冻结时点快照副本（共 ' + rows.length + " 行）；冻结后的活表修改不会反映到本表。</p>";
  }

  async function refreshRosterLight() {
    const no = ($("grade-report-no").value || "").trim();
    const ref = ($("grade-ref").value || "").trim();
    const qs = [];
    if (no) qs.push("report_no=" + encodeURIComponent(no));
    if (ref) qs.push("ref=" + encodeURIComponent(ref));
    const url = "/api/grades/issuance-light" + (qs.length ? "?" + qs.join("&") : "");
    const data = await CU.get(url);
    renderGradeLight(data);
    renderFrozenGrades(data.grades || []);
    return data;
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
    $("btn-grade-light").onclick = () => refreshRosterLight().catch((e) => CU.flash(e, true));
    for (const id of ["grade-report-no", "grade-ref"]) {
      const el = $(id);
      if (el) el.addEventListener("keydown", (e) => {
        if (e.key === "Enter") { e.preventDefault(); refreshRosterLight().catch((ex) => CU.flash(ex, true)); }
      });
    }
  }

  async function autoSelectAndLight() {
    // 首载：若页面未填号，借名册板第一条报告作为作用域（残册种子也会直接挂红）
    if (!($("grade-report-no").value || "").trim() && !($("grade-ref").value || "").trim()) {
      try {
        const board = await CU.get("/api/reports/roster-board");
        if (board && board.items && board.items.length) {
          $("grade-report-no").value = board.items[0].report_no;
        }
      } catch (_) { /* 板接口失败时保持空作用域红灯 */ }
    }
    await refreshRosterLight();
  }

  async function start() {
    bind();
    try {
      await CU.boot(title);
      await refresh();
      await autoSelectAndLight();
    } catch (e) { CU.flash(e, true); }
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
