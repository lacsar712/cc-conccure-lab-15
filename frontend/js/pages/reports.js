/* 混凝土试块养护台 · 报告签发
 * conccure-15：报告签发页 = 名册冻结与签章控制台。
 * 口径：灯只认 roster_svc.seal_state（完整哈希自洽正式册 + 有效签发键）；
 * 附页只读冻结快照集合，无册显式为空，绝不回退活表。
 */
(function () {
  const api = "/api/reports";
  const title = "报告签发";

  const $ = (id) => document.getElementById(id);
  let role = null; // /api/me 的角色；非 dispatcher 禁用动态写按钮

  function esc(v) {
    return String(v == null ? "" : v)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  // -------------------------------------------------------------------------
  // 签章灯
  // -------------------------------------------------------------------------
  function lampClass(st) {
    if (st && st.lit) return "green";
    if (st && st.state === "frozen") return "amber";
    if (st && (st.state === "incomplete" || st.state === "broken_binding")) return "red";
    return "off";
  }

  function lampText(st) {
    if (st && st.lit) return "签章已亮 · " + (st.seal_key || "已出证");
    if (st && st.state === "frozen") return "名册已冻结 · 待签发";
    if (st && st.state === "incomplete") return "名册残缺 · 签章不亮";
    if (st && st.state === "broken_binding") return "签发键断链 · 签章不亮";
    return "签章未亮 · 缺名册快照";
  }

  function stateDescription(st) {
    if (!st) return "尚未查询名册灯态。";
    const parts = [];
    if (st.code) parts.push("code=" + st.code);
    if (st.reason) parts.push(st.reason);
    if (st.snapshot_no) parts.push("快照号 " + st.snapshot_no);
    if (st.seal_key) parts.push("签发键 " + st.seal_key);
    const missing = st.missing || (st.snapshot && st.snapshot.missing) || [];
    if (Array.isArray(missing) && missing.length) {
      parts.push("断环 " + missing.map((m) => (m.stage || m.section || "?") + ":" + (m.key || "")).join("；"));
    }
    return parts.join(" · ") || "已查询。";
  }

  function renderLamp(st) {
    const lamp = $("seal-lamp");
    const line = $("roster-state-text");
    if (lamp) {
      lamp.className = "lamp " + lampClass(st);
      lamp.textContent = lampText(st);
    }
    if (line) {
      line.textContent = stateDescription(st);
      line.className = "roster-state-line " + ((st && st.lit) ? "roster-ok"
        : (st && st.state === "missing") ? "muted" : "roster-missing");
    }
  }

  // -------------------------------------------------------------------------
  // 名册附页：把只读快照集合渲染成整本名册清单（七段 + 断环）
  // -------------------------------------------------------------------------
  const SECTION_LABELS = {
    ages: "龄期台账", grades: "强度评定", breaks: "抗压破型", fields: "同条件养护",
    pools: "标养入池", demolds: "拆模编号", casts: "试块浇筑"
  };

  function manifestText(appx) {
    if (!appx || !appx.exists) {
      return "【名册附页】名册快照未落（exists=false）。\n" +
        "此处显式为空：签发列表 / 名册附页 / 评定源页 / 龄期台账同缺，\n" +
        "不得用活表行数或局部刷新冒充整本名册。\n" +
        ((appx && appx.missing && appx.missing.length)
          ? "原因：" + appx.missing.map((m) => m.reason || JSON.stringify(m)).join("；")
          : "");
    }
    const lines = [];
    lines.push("【名册附页 · 只读快照集合】");
    lines.push("报告号: " + (appx.report_no || "") + "    轨道: " + appx.track +
      "    齐套: " + (appx.complete ? "是" : "否"));
    lines.push("快照号: " + appx.snapshot_no + "    snapshot_id: " + appx.snapshot_id);
    lines.push("内容哈希: " + (appx.content_hash || ""));
    lines.push("冻结时间: " + (appx.frozen_at || ""));
    lines.push("条目总数: " + (appx.items ? appx.items.length : 0));
    lines.push("");
    const order = ["ages", "grades", "breaks", "fields", "pools", "demolds", "casts"];
    for (const sec of order) {
      const rows = (appx.sections && appx.sections[sec]) || [];
      lines.push("[" + sec + " / " + (SECTION_LABELS[sec] || sec) + "] " + rows.length + " 行");
      for (const r of rows) {
        const key = r.age_no || r.grade_no || r.break_no || r.field_no ||
          r.pool_no || r.demold_no || r.cast_no || r.row_key || "";
        const extra = [];
        if (r.mpa != null) extra.push("mpa=" + r.mpa);
        if (r.days != null) extra.push("days=" + r.days);
        if (r.kn != null) extra.push("kn=" + r.kn);
        if (r.status != null) extra.push("status=" + r.status);
        if (r.cubes != null) extra.push("cubes=" + r.cubes);
        lines.push("  - " + key + (extra.length ? "  (" + extra.join(", ") + ")" : ""));
      }
    }
    const missing = appx.missing || [];
    if (missing.length) {
      lines.push("");
      lines.push("【断环 / 残缺】" + missing.length + " 处（整册不齐，签章不亮）:");
      for (const m of missing) {
        lines.push("  * " + (m.stage || m.section || "?") + " " + (m.key || "") +
          " — " + (m.reason || ""));
      }
    } else {
      lines.push("");
      lines.push("【断环】无：七段主链逐环对齐，整本名册齐套。");
    }
    return lines.join("\n");
  }

  function renderAppendix(appx) {
    const pre = $("roster-appendix");
    if (pre) pre.textContent = manifestText(appx);
  }

  async function refreshSeal(reportNo) {
    const no = (reportNo != null ? reportNo : $("roster-report-no").value || "").trim();
    if (!no) {
      renderLamp(null);
      renderAppendix(null);
      return;
    }
    $("roster-report-no").value = no;
    const [st, appx] = await Promise.all([
      CU.get("/api/roster/seal-state?report_no=" + encodeURIComponent(no)),
      CU.get("/api/roster/appendix?report_no=" + encodeURIComponent(no))
    ]);
    renderLamp(st);
    renderAppendix(appx);
    return st;
  }

  // -------------------------------------------------------------------------
  // 签发列表 · 名册同口径板
  // -------------------------------------------------------------------------
  const STATE_CHIP = {
    issued: ["green", "已签章"],
    frozen: ["warn", "已冻结待签"],
    incomplete: ["red", "名册残缺"],
    broken_binding: ["red", "签发键断链"],
    missing: ["red", "缺名册快照"]
  };

  function renderBoard(board) {
    const box = $("roster-board-table");
    if (!box) return;
    const items = (board && board.items) || [];
    if (!items.length) {
      box.innerHTML = '<p class="muted">签发列表暂无报告。</p>';
      return;
    }
    const canWrite = role === "dispatcher";
    const rows = items.map((r) => {
      const [cls, label] = STATE_CHIP[r.roster_state] || ["red", r.roster_state || "未知"];
      const lamp = r.seal_lit
        ? '<span class="chip green">灯亮</span>'
        : (r.roster_state === "frozen" ? '<span class="chip warn">灯未盖</span>' : '<span class="chip red">灯不亮</span>');
      const snap = r.snapshot_id
        ? esc(r.snapshot_no || ("#" + r.snapshot_id))
        : '<span class="muted">—</span>';
      return "<tr>" +
        "<td>" + esc(r.report_no) + "</td>" +
        "<td>" + esc(r.status || "") + "</td>" +
        '<td><span class="chip ' + cls + '">' + label + "</span></td>" +
        "<td>" + lamp + "</td>" +
        "<td>" + snap + "</td>" +
        '<td class="roster-board-actions">' +
          '<button type="button" class="ghost" data-act="state" data-no="' + esc(r.report_no) + '">灯态/附页</button>' +
          '<button type="button" data-act="freeze" data-no="' + esc(r.report_no) + '"' +
            (canWrite ? "" : " disabled") + ">冻结名册</button>" +
          '<button type="button" data-act="issue" data-no="' + esc(r.report_no) + '"' +
            (canWrite ? "" : " disabled") + ">签发挂键</button>" +
        "</td>" +
      "</tr>";
    }).join("");
    box.innerHTML =
      '<p class="muted">共 ' + board.total + " 条 · 已签发 " + board.issued_count +
      " · 已冻结 " + (board.by_state && board.by_state.frozen || 0) +
      " · 缺册 " + ((board.by_state && board.by_state.missing) || 0) +
      " · 残缺 " + ((board.by_state && board.by_state.incomplete) || 0) + "</p>" +
      "<table><thead><tr><th>报告号</th><th>报告活表状态</th><th>名册口径</th>" +
      "<th>签章灯</th><th>快照</th><th>操作</th></tr></thead><tbody>" +
      rows + "</tbody></table>";
  }

  async function refreshBoard() {
    const board = await CU.get("/api/reports/roster-board");
    renderBoard(board);
    return board;
  }

  // -------------------------------------------------------------------------
  // 旧有：在仓数据活表 + 工序汇总 + 联读 + 阻断队列（CU.boot 已挂 triage）
  // -------------------------------------------------------------------------
  async function refreshLive() {
    const rows = await CU.get(api);
    CU.renderTable($("data-table"), rows.items || [], ["id", "status", "note"]);
    const sum = await CU.get(api + "/summary");
    $("summary-box").textContent = JSON.stringify(sum, null, 2);
  }

  async function refreshAll(selectNo) {
    await refreshLive().catch((e) => CU.flash(e, true));
    const board = await refreshBoard().catch((e) => { CU.flash(e, true); return null; });
    const no = (selectNo != null ? selectNo : ($("roster-report-no").value || "").trim());
    if (no) {
      await refreshSeal(no).catch((e) => { renderLamp(null); CU.flash(e, true); });
    } else if (board && board.items && board.items.length) {
      // 首次进入：自动选中第一条报告，把灯态/附页拉出来（无册即显红/空）
      const first = board.items[0].report_no;
      $("roster-report-no").value = first;
      await refreshSeal(first).catch((e) => CU.flash(e, true));
    }
  }

  // -------------------------------------------------------------------------
  // 控制台动作
  // -------------------------------------------------------------------------
  async function actFreeze(track) {
    const no = $("roster-report-no").value.trim();
    if (!no) { CU.flash("请先填写或选择报告号", true); return; }
    const label = track === "shadow" ? "影子名册（乙路径旁路双写）" : "正式名册（甲路径）";
    const data = await CU.post("/api/roster/freeze", { report_no: no, track: track, note: "reports.html 点冻结" });
    const snap = data.snapshot || {};
    if (snap.complete) {
      CU.flash(label + "已冻结：" + (snap.snapshot_no || snap.id) +
        "，七段条目 " + (snap.item_count || "?") + "，哈希 " + String(snap.content_hash || "").slice(0, 12) + "…", false);
    } else {
      CU.flash(label + "已落账但名册残缺（" + (snap.missing || []).length + " 处断环），签章不亮、不得签发", true);
    }
    await refreshAll(no);
  }

  async function actPromote() {
    const no = $("roster-report-no").value.trim();
    if (!no) { CU.flash("请先填写要升正的影子名册对应报告号", true); return; }
    const data = await CU.post("/api/roster/promote", { freeze_key: "report:" + no });
    const snap = data.snapshot || {};
    CU.flash("影子名册已升正：" + (snap.snapshot_no || snap.id) + "，哈希与影子包一致 " +
      String(snap.content_hash || "").slice(0, 12) + "…", false);
    await refreshAll(no);
  }

  async function actIssue() {
    const no = $("roster-report-no").value.trim();
    if (!no) { CU.flash("请先填写或选择要签发的报告号", true); return; }
    const data = await CU.post("/api/reports/issue", { report_no: no });
    const out = data || {};
    const binding = out.binding || {};
    CU.flash("签发成立：" + no + " → " + (binding.seal_key || "已挂签发键") +
      "；签发条数不新增，只翻状态并同事务绑定只读名册", false);
    await refreshAll(no);
  }

  async function actReconcile() {
    const out = $("reconcile-out");
    const data = await CU.get("/api/roster/reconcile");
    if (out) out.textContent = JSON.stringify(data, null, 2);
    if (data.integrity_ok) {
      CU.flash("账实对账通过：账册↔名册↔签发键全部自洽（快照 " +
        (data.snapshots || []).length + " 本，漂移 " + (data.live_drift || []).length + " 处已列示）", false);
    } else {
      CU.flash("账实对账发现不一致：详见对账输出", true);
    }
  }

  function bind() {
    CU.wireChrome();

    $("btn-refresh").onclick = () => refreshLive().then(() => CU.flash("活表已刷新", false))
      .catch((e) => CU.flash(e, true));
    $("btn-refresh-board").onclick = () => refreshAll().catch((e) => CU.flash(e, true));

    $("action-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const fd = new FormData(e.target);
        const body = {};
        fd.forEach((v, k) => { body[k] = v; });
        await CU.post(api, body);
        CU.flash(title + "已写入活表", false);
        e.target.reset();
        await refreshLive();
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

    // 名册控制台
    $("btn-freeze-formal").onclick = () => actFreeze("formal").catch((e) => CU.flash(e, true));
    $("btn-freeze-shadow").onclick = () => actFreeze("shadow").catch((e) => CU.flash(e, true));
    $("btn-promote").onclick = () => actPromote().catch((e) => CU.flash(e, true));
    $("btn-issue").onclick = () => actIssue().catch((e) => CU.flash(e, true));
    $("btn-roster-state").onclick = () => refreshSeal().catch((e) => CU.flash(e, true));
    $("btn-reconcile").onclick = () => actReconcile().catch((e) => CU.flash(e, true));
    $("roster-report-no").addEventListener("keydown", (e) => {
      if (e.key === "Enter") { e.preventDefault(); refreshSeal().catch((ex) => CU.flash(ex, true)); }
    });

    // 名册板逐行操作（事件委托，动态渲染也生效）
    $("roster-board-table").addEventListener("click", (e) => {
      const btn = e.target.closest("button[data-act]");
      if (!btn) return;
      const no = btn.dataset.no;
      $("roster-report-no").value = no;
      const act = btn.dataset.act;
      if (act === "state") {
        refreshSeal(no).catch((ex) => CU.flash(ex, true));
      } else if (act === "freeze") {
        actFreeze("formal").catch((ex) => CU.flash(ex, true));
      } else if (act === "issue") {
        actIssue().catch((ex) => CU.flash(ex, true));
      }
    });
  }

  async function start() {
    bind();
    try {
      await CU.boot(title);
      const me = await CU.get("/api/me").catch(() => null);
      role = me && me.user ? me.user.role : null;
      await refreshAll();
    } catch (e) { CU.flash(e, true); }
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
