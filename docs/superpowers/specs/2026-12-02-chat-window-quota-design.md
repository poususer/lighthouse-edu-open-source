# Dify 对话窗口与每日额度

日期：2026-12-02

## 目标

把聊天额度绑定到 Dify 对话窗口，并按北京时间限制每个身份每天的用户消息总量。

- 同一 `sys.conversation_id` 始终复用同一后端窗口，刷新页面不会重置。
- 用户点击 Dify“重置对话”后产生新 `conversation_id`，即新窗口；窗口数量不设硬上限。
- 每个窗口每天最多 6 条 `role=user` 消息。
- 每天最多：游客 12 条、学生 30 条、员工和管理员 60 条。
- `assistant`、`system` 消息、工具调用和模型内部步骤不计数。
- 北京时间内次日 00:00 自动使用新日期的计数行。

单窗口达到上限但当天仍有每日余额时提示“重置对话后继续”。每日总额耗尽时提示次日
00:00 后重试，或由管理员统一重置。

## 数据模型

迁移 `migrations/020-chat-window-quota.sql` 新增：

- `chat_session.dify_conversation_id`：Dify 窗口到后端会话的唯一映射。
- `chat_daily_usage`：身份、日期、渠道和当天已消费用户消息数。
- `chat_window_usage`：Dify 窗口、日期和该窗口当天已消费用户消息数。

游客身份仍为 `SHA-256(sys.user_id)`。登录用户身份为 JWT 中的 `user_id`。管理员使用
`channel=employee`，因此和员工共享 60 条每日额度。

旧 `chat_visitor_daily_quota` 和 `chat_session.user_turn_count` 保留以兼容已有数据，但新
接口不再读取或更新它们。旧会话没有 `dify_conversation_id` 时，后续请求按新窗口建立映射。

## 原子性

每个用户消息先条件更新 `chat_daily_usage`，再条件更新 `chat_window_usage`，最后写入
`chat_message`，三个操作在同一事务提交。任一层超额都会抛出 429，事务回滚，因此被拒绝的
消息不占用额度。日额度行先更新可保证并发请求不会把总额度超额占用。

批量重置先锁定当天对应组的日额度和窗口行，再一起清零；同一事务内写入结构化审计事件。

## 管理接口

- `GET /api/v1/admin/chat/limits/impact`：返回三类账号当天的受影响账号、窗口和已用消息数。
- `POST /api/v1/admin/chat/limits/reset-all`：按 `students`、`staff`、`visitors` 批量重置。

接口仅限管理员。重置只清零当天额度，不删除 `chat_message`、Dify 会话或任何历史记录。
审计动作名为 `reset_all_chat_quota`，对象类型为 `chat_quota_reset`。

## 配置迁移

部署时把旧变量替换为新变量：

| 旧配置 | 新配置 | 默认值 |
| --- | --- | --- |
| `CHAT_VISITOR_MAX_TURNS=30` | `CHAT_WINDOW_MAX_TURNS` | `6` |
| 无 | `CHAT_VISITOR_DAILY_TURNS` | `12` |
| 无 | `CHAT_STUDENT_DAILY_TURNS` | `30` |
| `CHAT_AUTH_MAX_TURNS=100` | `CHAT_STAFF_DAILY_TURNS` | `60` |
| `CHAT_VISITOR_DAILY_SESSIONS=5` | 删除 | 窗口数量不设硬上限 |

旧变量可暂时留在本机 `.env` 中，但新代码不会读取。部署容器的环境变量或 `.env` 需要提供
新变量后才能覆盖默认值。

## Dify

三份高级对话 DSL 的 `body_init` 都从 `sys.conversation_id` 读取
`dify_conversation_id` 并传给后端。`log_user` 的失败分支解析 429 原因，分别展示窗口上限、
每日上限和身份失效提示。
