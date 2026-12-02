# 智能报告设计（需求5）

日期：2026-11-30
分支：`feat/smart-reports`

## 目标

员工门户由 manager/admin 手动生成五类报告，报告同时包含确定性统计数据与 AI 文字分析：

| 类型 | 内容 |
| --- | --- |
| `customer_ops` | 客户经营：新增/成交/流失、来源与国家分布、线索老化、成交画像、流失原因、同环比 |
| `daily_summary` | 员工日报汇总：按部门范围统计提交率、亮点与风险、未提交名单、个人明细 |
| `weekly_summary` | 周报汇总：每周已提交日报的汇总与对比 |
| `psych_weekly` | 学生心理周报：记录数、均分、情绪分布、环比、新增/未结预警、重点关注学生 |
| `complaint_weekly` | 投诉周报：按类型/分类统计、解决率与时长、满意度、未结与逾期工单 |

## 方案

统计与写作分离：

- 后端 `smart_report` 模块用 SQLAlchemy Core 直接查业务表，计算全部数值（含上一周期对比），作为 `content.metrics` 落库。
- 文字部分调用 Dify 工作流 `edu-report-writer`，输入为报告类型、周期和 metrics JSON，输出 `{"summary","key_points","risks","actions"}` 四段结构。
- 提示词硬性要求只使用给定数据、数据为空写「本期无数据」，避免模型编造。
- 生成过程先插入 `generating` 记录，成功后写 `completed`；AI 不可用返回 503，记录置 `failed` 并保留已算好的 metrics，便于重试和排查。

未采用的方案：

- 全交给 Dify 工作流直接查库/算数：Dify 无数据库节点，且数值口径需要可测试、可复现。
- 后端拼接模板文案：无法提供「分析与建议」，达不到需求。

## 数据与接口

复用现有表 `report_generation`，不新增表；`report_schedule` 已退役。数据源：`crm_lead`、`crm_follow_up`、`customer_profile`、`employee_daily_report`、`student_psych_record`、`student_psych_alert`、`student_feedback_ticket`。

接口（契约 §7.5）：

- `POST /api/v1/reports`：`{report_type, period_start?, period_end?}`，返回 201；周期缺省时按类型取近 N 天，日报汇总默认昨天。
- `GET /api/v1/reports?type=&page=&page_size=`：列表。
- `GET /api/v1/reports/{id}`：详情。

仅 `manager`、`admin` 可访问；员工范围按部门裁剪（manager 本部门，admin 全公司）。

统计口径：

- 新增按 `crm_lead.create_time`，成交按 `last_contact_time`，流失按 `update_time`（表内无状态变更时间，取近似口径并在 `metrics.basis` 说明）。
- 心理关注：本期均分 < 60，或学生个人均分较上期下降 ≥ 10。
- 投诉逾期：未结且创建超过 7 天。

## 配置

- `DIFY_APP_KEY_REPORT`：`edu-report-writer` 应用的 API Key，需同时写入 `.env` 与 compose 映射。

## 演示数据

`migrations/005-smart-report-demo.sql` 幂等注入两周的线索成交/流失、客户画像、跟进记录、日报、心理记录与工单，用于本地联调展示同环比；正式数据接入前可整体删除。

## 本期不做

- 定时生成与助手对话触发；实现时再新增调度表迁移。
- 报告导出与推送。
