# 对话入口限流设计

> 2026-12-02 起，本文件中的“30 分钟复用 + 单会话轮次”规则已由
> `2026-12-02-chat-window-quota-design.md` 取代。历史表
> `chat_visitor_daily_quota` 与 `chat_session.user_turn_count` 为兼容保留，不再参与限额判断。

日期：2026-11-30
分支：`feat/chat-rate-limit`

## 目标

为官网访客和登录用户建立可持久化的对话额度：

- 访客每个自然日最多新建 5 个会话。
- 访客单个会话最多 30 轮用户发言。
- 学生和员工单个会话最多 100 轮用户发言。
- 触顶后停止调用模型，并展示人工联系方式。
- 一个访客触顶不影响其他访客。

“每日”按 `Asia/Shanghai` 自然日计算。全站 token 预算仍由 Dify 控制台负责，不在本仓库实现。

## 方案

采用 MySQL 持久化配额，在 FastAPI 的对话内部接口强制校验：

- 访客身份取 Dify 的系统变量 `sys.user_id`，后端只保存其 SHA-256 哈希。
- Dify 每次工作流运行都会调用 `chat/init`。访客在 30 分钟内复用已有活动会话，只有真正新建会话时占用每日额度。
- `chat/log` 对 `role=user` 的消息原子增加会话轮次。触顶时返回 429，不写入被拒消息。
- Dify 对 `init` 和 `log_user` 的失败分支展示统一触顶文案和人工联系方式。

其他方案未采用：

- Redis：当前为单 API 实例，新增基础设施和故障模式不值得。
- Dify 预检接口：每轮多一次请求，检查和占用之间存在竞态，规则也会分散。

## 数据与接口

新增迁移 `migrations/004-chat-rate-limit.sql`：

- `chat_session.channel`：记录入口渠道。
- `chat_session.visitor_key`：访客哈希，登录用户为空。
- `chat_session.user_turn_count`：会话内已计入的用户轮次。
- `chat_visitor_daily_quota`：按访客哈希和自然日原子累计新会话数。

`ChatInitRequest` 增加可选 `visitor_key`。匿名官网会话必须提供，登录用户忽略该值。

`chat/init` 创建新会话前占用每日额度；`chat/log` 用条件更新占用轮次。超额统一返回 `RATE_LIMITED` 429，并通过 `details.reason` 区分 `visitor_daily_sessions` 和 `session_turns`。

增加管理员只读接口 `GET /api/v1/admin/chat/usage?date=YYYY-MM-DD`，返回当天会话数、消息数和已上报的 `tokens_used` 合计。`tokens_used` 仍取决于 Dify 是否上报，完整花费以 Dify 控制台为准。

## 配置

- `CHAT_VISITOR_DAILY_SESSIONS=5`
- `CHAT_VISITOR_MAX_TURNS=30`
- `CHAT_AUTH_MAX_TURNS=100`
- Dify 环境变量 `CHAT_HUMAN_CONTACT`：触顶文案直接展示的人工联系方式文本，默认填“官网公布的联系方式”。

## Dify 行为

三个应用都把 `sys.user_id` 作为访客标识传给官网助手。登录助手继续使用原有聊天令牌。

触顶分支只显示提示和人工联系方式，不收集个人信息、不创建 `crm_lead`、不发送通知。用户主动留资或报名时仍走原有业务路径；通知功能由并行分支负责。

## 非目标

- 不做后台联系方式编辑页面。
- 不增加 Redis 或多实例共享限流。
- 不在代码中伪造全站 token 预算。
- 不改变 nginx 对 `/api/v1/internal/**` 的 404 拦截。
- 不修改 `db/db_init.sql`。

## 已知限制

- 访客清空 Dify 浏览器会话后可获得新身份和新额度；本方案不使用 IP 或浏览器指纹。
- `tokens_used` 只汇总 Dify 实际上报的数据，不承诺覆盖所有模型、分类器和参数提取调用。

## 验证

- 访客每日第 6 个新会话被拒；不同访客互不影响；跨自然日恢复。
- 30 分钟内重复初始化复用会话且不重复占用每日额度。
- 访客第 31 轮、登录用户第 101 轮被拒；assistant/system 消息不计数。
- 并发创建新会话或并发提交用户消息不会突破上限。
- 管理员用量接口按上海自然日汇总。
- 相关测试、全量后端测试、MySQL 迁移、契约生成及 Dify YAML 解析通过。
