# 日报提交后修改 · 设计文档

- 日期：2026-11-30
- 状态：已批准
- 需求依据：`docs/12-daily-report-revision.md`
- 目标仓库：`lighthouse-edu`
- 任务分支：`feat/daily-report-revision`

## 1. 意图与原因

员工日报提交后目前完全锁死。员工发现错字、遗漏或 AI 整理不准确时，只能私下说明，
系统无法保留改正过程，也无法让主管确认考核口径发生了什么变化。

本次要提供一条正式纠错路径：

- 提交后 24 小时内，本人可直接修改，修改立即生效。
- 首版永久保留，后续每次修改都保留完整快照、修改人和修改时间。
- 列表和汇总继续使用最新版。
- 超过 24 小时后，主管可退回给本人再次修改，主管不直接改正文。
- 草稿创建、覆盖和提交体验保持不变。

## 2. 目标与非目标

### 2.1 目标

1. 本人可在首次提交后 24 小时内修改已提交日报。
2. 首版和每次后续版本都能查询，且可看出修改人、修改时间和正文差异。
3. 汇总和考核读取最新版，不产生额外口径。
4. 超时后主管可退回，员工获得新的 24 小时修改窗口。
5. 每次提交后修改都通知同部门在职主管，日报列表标记“已修改”。
6. 主管和管理员仍不能直接修改员工日报正文。
7. 存量已提交日报迁移后默认锁定，并由主管退回作为例外通道。

### 2.2 非目标

- 不做审批流，员工在可用窗口内的修改立即生效。
- 不增加邮件、短信、企业微信通知。
- 不允许主管或管理员代改、代提交正文。
- 不允许选择任意历史日期重新补写日报。
- 不增加版本回滚功能。
- 不改变普通员工、主管、管理员的现有可见范围。

### 2.3 反目标

- 不能把历史版本覆盖掉，只保留当前正文。
- 不能在没有版本记录或“已修改”标记的情况下改变统计口径。
- 不能因为增加修改能力而破坏草稿阶段的重复保存、覆盖和提交。
- 不能修改或移动 `db/db_init.sql`。

## 3. 已确认的业务决策

1. 修改窗口从首次提交时刻起算 24 小时。
2. 窗口内本人修改直接生效，最新版用于列表和汇总。
3. 超时后本人不能改；主管或管理员可执行“退回修改”。
4. 每次退回重新开放 24 小时，可再次退回，所有操作留痕。
5. 主管不直接修改日报正文。
6. 历史版本可见范围与当前日报详情完全一致：
   本人看自己的，主管看本部门，管理员看全部。
7. 每次提交后修改都通知日报员工同部门的在职主管，并在列表显示“已修改”。
8. 存量已提交日报没有真实提交时间，迁移后默认锁定；可经主管退回后修改。

## 4. 方案与取舍

### 4.1 选用方案：完整历史表，主表保存最新版

新增一张追加式历史表保存每次内容快照和主管退回事件；现有日报表保留最新版，
继续作为列表、详情和汇总的读取来源。

优点：

- 首版、每次修改和每次退回都有明确记录。
- 列表和汇总继续读主表，现有查询路径基本不变。
- 每次写入新版本，不依赖 diff 重建历史内容。
- 主管退回也能进入同一条操作历史，避免只保留最后一次退回。

代价：

- 新增一张表和一个历史查询接口。
- 首次提交、修改和退回的状态处理比现在复杂。

### 4.2 未选方案

- 只保留首版和最新版：改动更少，但无法回答多次修改分别改了什么。
- 在主表 JSON 字段中保存历史：不新增表，但历史膨胀、约束弱，后续查询和迁移困难。

## 5. 数据模型

### 5.1 现有表 `employee_daily_report`

保留现有字段和唯一约束 `uk_employee_date`，增加以下字段：

| 字段 | 类型 | 说明 |
|---|---|---|
| `first_submitted_time` | DATETIME NULL | 新日报首次提交时间；存量数据为 NULL |
| `revision_deadline` | DATETIME NULL | 当前允许本人修改的截止时间 |
| `version_count` | INT NOT NULL DEFAULT 0 | 内容快照数量；用于列表“已修改”标记 |
| `last_modified_time` | DATETIME NULL | 最近一次提交或修改正文的时间 |

字段语义：

- 草稿：`first_submitted_time`、`revision_deadline`、`last_modified_time` 为 NULL，
  `version_count = 0`。
- 新日报首次提交：记录首次提交时间，截止时间为首次提交后 24 小时，
  `version_count = 1`。
- 窗口内修改：更新正文和 `last_modified_time`，增加 `version_count`，
  不改变首次提交时间，也不延长截止时间。
- 主管退回：只更新 `revision_deadline` 为当前时间后 24 小时，不改变正文和版本数。
- 存量已提交：`first_submitted_time = NULL`、`revision_deadline = NULL`，
  并迁移一份基线快照，`version_count = 1`。

`status` 不增加新值。退回期间状态仍为 `submitted`，避免列表、汇总和现有前端状态判断出现
第三套语义；能否修改只由截止时间和权限判断。

### 5.2 新表 `employee_daily_report_history`

追加式内容快照与操作记录，不更新、不删除已有行，无外键。

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | BIGINT UNSIGNED PK | 主键 |
| `report_id` | BIGINT UNSIGNED NOT NULL | 对应 `employee_daily_report.id` |
| `version_no` | INT NULL | 内容版本号；退回事件为 NULL |
| `action` | ENUM('legacy','submitted','revised','reopened') | 事件类型 |
| `raw_content` | TEXT NULL | 版本快照 |
| `content` | TEXT NULL | 版本快照 |
| `key_progress` | JSON NULL | 版本快照 |
| `risks` | JSON NULL | 版本快照 |
| `next_plan` | TEXT NULL | 版本快照 |
| `actor_employee_id` | BIGINT UNSIGNED NOT NULL | 提交、修改或退回的操作人 |
| `reopen_until` | DATETIME NULL | 退回后新的截止时间，仅退回事件使用 |
| `create_time` | DATETIME NOT NULL | 事件发生时间 |

约束与索引：

- `UNIQUE KEY uk_report_version (report_id, version_no)`；MySQL 唯一索引允许多个 NULL，
  因而同一日报可以有多次退回事件。
- `KEY idx_report_history (report_id, create_time, id)`。

事件含义：

- `legacy`：迁移存量已提交日报时保存的原始基线。
- `submitted`：新日报首次提交。
- `revised`：24 小时窗口内或退回后的提交后修改。
- `reopened`：主管或管理员退回并重新开放修改窗口。

`legacy` 行的 `actor_employee_id` 记为日报所有者，但其 `action` 明确表示这是迁移原稿，
不表示所有者在迁移时刻提交过。

## 6. 状态与规则

### 6.1 状态流

```text
草稿
  └─ 本人提交 ─> 已提交，24 小时窗口开启
                    ├─ 本人修改 ─> 已提交，仍受同一截止时间约束
                    ├─ 窗口到期 ─> 已锁定
                    └─ 主管退回 ─> 已提交，新 24 小时窗口开启

已锁定
  └─ 主管退回 ─> 已提交，新 24 小时窗口开启
```

### 6.2 修改判定

- 只有日报所有者可以修改正文。
- 草稿仍按现有规则编辑和提交。
- 已提交日报仅在 `revision_deadline > 当前时间` 时允许所有者修改。
- `first_submitted_time` 或 `revision_deadline` 为 NULL 的存量已提交日报视为已锁定。
- 修改请求未产生实际字段变化时，不增加版本、不写通知。
- 判断“实际字段变化”前先做归一化：`NULL` 与空数组都视为空列表；
  `next_plan` 的 `NULL` 与空字符串都视为空文本；去掉可选字段首尾空白后再比较。
  `content` 去除首尾空白后比较，正文仍保留用户提交的原样内容。
- 已提交日报的修改不把状态改回草稿，也不要求再次点击“提交”。

### 6.3 退回判定

- 仅 `manager` 和 `admin` 可退回。
- 主管只能退回本部门员工的日报；管理员可退回任意日报。
- 主管不能退回自己的日报；管理员可以处理自己的日报。
- 只有状态为 `submitted` 且当前修改窗口已关闭的日报才能退回。
- 已处于 24 小时修改窗口内时再次退回返回冲突。
- 如果日报没有内容快照，退回前先按当前正文补一条 `legacy` 基线，避免首版丢失。
- 每次退回把 `revision_deadline` 设置为当前时间后 24 小时，并写一条 `reopened` 事件。

## 7. 接口设计

`docs/04-api-contract.yaml` 是唯一真相源。先改契约，再重新生成前端类型和 Dify 工具定义。

### 7.1 `DailyReport` 增加字段

| 字段 | 类型 | 说明 |
|---|---|---|
| `first_submitted_time` | datetime NULL | 首次提交时间 |
| `revision_deadline` | datetime NULL | 当前修改截止时间 |
| `last_modified_time` | datetime NULL | 最近修改时间 |
| `version_count` | integer | 内容快照数量 |
| `can_revise` | boolean | 当前用户此刻能否修改已提交正文 |
| `can_reopen` | boolean | 当前用户此刻能否退回该日报 |

`can_revise` 和 `can_reopen` 由服务端基于当前用户、时间和权限计算，前端不自行推断。
所有新增时间字段与现有 `create_time` 一样，以 `+08:00` 返回。

### 7.2 修改日报：`PATCH /api/v1/daily-reports/{report_id}`

保留原 operationId `updateDailyReport`，扩展已提交日报行为：

- 草稿：行为不变。
- 已提交且窗口开放：更新正文，生成 `revised` 快照，更新主表，通知主管。
- 已提交且窗口关闭：返回 409 `REPORT_REVISION_EXPIRED`。
- 非所有者修改：返回 403。
- 已提交日报请求把状态改回 `draft`：返回 409 `REPORT_SUBMITTED`。

### 7.3 退回日报：`POST /api/v1/daily-reports/{report_id}/reopen`

- operationId：`reopenDailyReport`
- 请求体：无
- 成功：200，返回更新后的 `DailyReport`
- 未提交：409 `REPORT_NOT_SUBMITTED`
- 窗口仍开放：409 `REPORT_REVISION_ACTIVE`
- 无权限：403
- 不存在：404 `REPORT_NOT_FOUND`

该接口只开放修改窗口，不修改正文。

### 7.4 历史记录：`GET /api/v1/daily-reports/{report_id}/history`

- operationId：`listDailyReportHistory`
- 权限：与 `getDailyReport` 完全一致
- 返回：`DailyReportHistory`，包含按 `create_time, id` 升序排列的 `items`

`DailyReportHistoryItem` 字段：

- `id`
- `version_no`（退回事件为 null）
- `action`：`legacy | submitted | revised | reopened`
- `raw_content`、`content`、`key_progress`、`risks`、`next_plan`
- `actor_employee_id`
- `actor_name`（按 `sys_user.real_name` 当前值返回，停用账号仍有姓名）
- `reopen_until`
- `create_time`

退回事件的内容字段为 null；版本事件的内容字段为当时的完整快照。

## 8. 通知

- 新增通知类型常量 `REPORT_REVISED = "report_revised"`。
- 每次已提交日报产生真实修改时，向日报所有者同部门的在职 `manager` 账号写站内通知。
- 排除操作人本人，避免主管修改自己的日报时通知自己。
- 通过 `notification.service.notify(db=db)` 写入，与日报修改处于同一事务。
- 通知标题使用“日报修改提醒”，正文包含员工姓名和日报日期。
- `related_type = "daily_report"`，`related_id = report_id`。
- 首次提交、草稿保存和主管退回本身不发送这类修改通知。

## 9. 前端

### 9.1 列表

- `version_count > 1` 时显示“已修改”标记。
- 已提交日报继续显示“已提交”状态。
- 有历史记录的日报显示“版本记录”入口。

### 9.2 详情

- 草稿编辑界面保持现状。
- 已提交且 `can_revise = true`：显示“修改”按钮，点击后进入修改表单。
- 修改表单明确提示“修改立即生效，并通知主管”；保存按钮为“保存修改”，不出现草稿语义。
- 已提交且 `can_reopen = true`：主管或管理员看到“退回修改”；操作成功后展示新的截止时间。
- 历史记录以展开面板显示：首版与当前版并排对比，下方列出全部版本和退回事件。
- `legacy` 事件标记为“迁移原稿”；存量数据首次提交时间未知时明确显示“未知”。
- 历史内容至少展示正文、关键进展、风险、明日计划；某个版本没有的字段明确显示为空。
- 通知中心继续使用通知标题和正文展示，不新增通知类型筛选。

## 10. 后端改动范围

- `migrations/004-daily-report-revision.sql`
- `backend/app/modules/report/repository.py`
- `backend/app/modules/report/service.py`
- `backend/app/modules/report/schemas.py`
- `backend/app/modules/report/router.py`
- `backend/app/modules/notification/service.py`
- `backend/tests/report/conftest.py`
- `backend/tests/report/test_reports.py`
- `docs/04-api-contract.yaml`
- `web/src/portals/employee/daily-reports.tsx`
- `web/src/shared/labels.ts`（仅增加列表“已修改”标签）
- 生成的 `web/src/shared/api-types.ts`、`web/src/shared/api-client.ts`

## 11. 迁移与存量数据

新增 `migrations/004-daily-report-revision.sql`，必须可重复执行：

1. 按现有迁移模式逐列检查并添加主表四个新字段。
2. 创建 `employee_daily_report_history` 和历史索引。
3. 为每个尚无基线快照的存量已提交日报插入 `legacy` 版本 1，
   `create_time` 取原日报 `create_time`，正文取当前内容。
4. 将存量已提交日报的 `version_count` 至少设为 1；
   首次提交时间和修改截止时间保持 NULL，确保默认锁定。
5. 草稿不生成历史。

不修改 `db/db_init.sql`。

## 12. 一致性与并发

- 修改、首次提交和退回都先对主表行执行 `SELECT ... FOR UPDATE`。
- 内容版本写入、主表更新和通知写入在同一事务中提交。
- 版本号在主表锁内分配；唯一索引作为最终防线。
- 同一日报的并发修改不会产生重复版本号。
- 版本历史只追加，不更新已有历史行。

## 13. 测试与验收

### 13.1 后端自动化测试

1. 草稿创建、覆盖、提交行为保持原样。
2. 首次提交生成版本 1，写入首次提交时间和 24 小时截止时间。
3. 窗口内修改生成版本 2，主表与汇总读取最新内容。
4. 修改后同部门主管收到 `report_revised` 通知，其他部门主管不收到。
5. 无实际变化的保存不增加版本、不发送通知。
6. 窗口关闭后本人修改返回 409 `REPORT_REVISION_EXPIRED`。
7. 主管可退回本部门日报；退回后窗口重新开放 24 小时并写 `reopened` 事件。
8. 主管不能退回自己的日报；管理员可以。
9. 窗口仍开放时不能重复退回。
10. 历史接口按现有详情权限返回；员工不能查看同事历史。
11. 存量已提交日报默认锁定，且存在 `legacy` 基线；主管退回后可修改。
12. 多次退回产生多条 `reopened` 事件，内容版本不丢失。

### 13.2 接口与前端验证

1. 重新生成 `api-types.ts`、`api-client.ts` 和 Dify 工具定义。
2. 前端构建通过。
3. 手工验证：
   - 09:00 提交，次日 08:00 仍可修改。
   - 次日 10:00 本人无法修改，主管可以退回。
   - 修改后列表显示“已修改”，主管收到通知。
   - 历史面板能看到首版、当前版和操作时间。
   - 草稿保存与提交行为无变化。

## 14. 留给实现者的决定

- 历史面板采用展开卡片还是抽屉，但必须同时提供首版/当前版对比和完整事件列表。
- 通知正文的具体措辞，但必须包含员工姓名、日报日期和可定位到日报的关联信息。
- 空字段在历史对比中的具体呈现样式，不得用空白让人误以为字段未加载。
