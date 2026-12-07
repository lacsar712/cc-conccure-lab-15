# 混凝土试块养护台 · cc-conccure-lab

其他垂类 · 混凝土试块养护台（从零新建，禁同皮换骨）。

- 端口：**14200**
- 栈：sanic
- 导航壳：right / 主题 slate
- 主链：试块浇筑 → 拆模编号 → 标养入池 → 同条件养护 → 抗压破型 → 强度评定 → 龄期台账 → 报告签发
- 登录：`dispatcher` / `conccure`；`observer` / `conccure`
- 禁同骨：入窑/釉系/适航/测厚/溶样/扣留匣
- 15 切口：`题库/conccure_15切口规划_20261204.md`

```powershell
cd claude-workspace/scripts
python _smoke_lab_access.py --dir ..\cc-conccure-lab --keep-up
```

## conccure-15 评定名册快照（出证冻册）

出证前必须冻住一份**整本名册快照**：沿主链业务键把
龄期台账 → 强度评定 → 抗压破型 → 同条件养护 → 标养入池 → 拆模编号 → 试块浇筑
七段一次装配成只读副本（`roster_snapshot` + `roster_snapshot_item`，SHA-256 内容哈希，
库级触发器禁止 UPDATE/DELETE）。活表事后修改不进快照，出证口径只读名册集合。

- **甲路径（formal）**：`POST /api/roster/freeze {report_no, track:"formal"}` 冻结；
  残册整笔回滚并返回 409（点名断环）。正式签发 `POST /api/reports/issue`
  在**同一事务**内写名册条目 + `roster_issue_binding` 签发键（`SEAL-<报告号>-<快照号>`）
  + 翻 `report_issue.status=已签发`；缺快照/残册时整笔回滚，签发条数不涨。
  通用 `POST /api/reports` 禁止直接写 `status=已签发`（反走私，400）。
- **乙路径（shadow）**：`track:"shadow"` 冻结意图进只增旁路账册
  `roster_freeze_ledger` 并双写影子名册包；正式 `report_issue` 零改、正式灯不亮。
  `POST /api/roster/promote {freeze_key}` 把齐套影子包复制为 formal 册
  （哈希一致、留 `origin_snapshot_id`），升正后签发改读名册快照集合。
- **防假绿**：签章灯唯一裁判 `GET /api/roster/seal-state` 只认
  “完整 + 哈希自洽 formal 册 + 有效绑定”；missing / incomplete / broken_binding 全红。
  `reports_svc.roster_board`、`grades_svc.issuance_light`、
  `ages_svc.roster_age_view`、`cure_gate.roster_gate` 四个模块共用同一裁判，
  只挂签发键的半修仍红。
- 页面：`frontend/reports.html`（冻结/升正/签发控制台 + 名册板 + 附页 + 对账）、
  `grades.html`（出证灯 + 冻结评定行）、`ages.html`（名册龄期读口，无册显式空）。
- 测试（TDD 先红后绿，共 18 项）：
  `tests/test_cure_roster_alpha.py`（甲路径/残册/半修/只读/板）、
  `tests/test_cure_roster_beta.py`（乙路径 + 四模块防假绿 + 漂移）、
  `tests/test_cure_roster_race.py`（线程/HTTP 争用双冻结不双册），
  共用夹具 `tests/_roster_kit.py`、引导 `tests/conftest.py`。

### 交付脚本（仅标准库，可独立运行）

```bash
# 1) 名册冻结并发双请求（默认 2 并发，可 --requests N；自带对齐全链夹具并库内核验）
python3 scripts/roster_freeze_race.py \
  --base-url http://127.0.0.1:14200 \
  --db-path /data/conccure.sqlite3 --requests 4 \
  --out /tmp/roster-evidence/race.json

# 2) 名册快照 × 旁路账册 × 签发键 × 活表 跨表双写联查账实对账
CONCCURE_DATA=/data python3 scripts/roster_reconcile.py \
  [--out /tmp/roster-evidence/reconcile.json] [--strict-drift]
# integrity_ok=false（孤儿账册/坏绑定/状态不一致/哈希不符）时退出码 1
```

本地起服务：

```bash
CONCCURE_DATA=/tmp/cc-e2e-data CONCCURE_PORT=14214 \
LAB_FRONTEND=/workspace/frontend \
  /tmp/ccvenv/bin/python /workspace/backend/main.py
```
