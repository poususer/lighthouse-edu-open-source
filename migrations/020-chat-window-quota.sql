USE education_service;

SET @ddl = IF(EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = DATABASE()
      AND table_name = 'chat_session'
      AND column_name = 'dify_conversation_id'
), 'DO 0', 'ALTER TABLE chat_session ADD COLUMN dify_conversation_id VARCHAR(128) NULL COMMENT ''Dify 对话窗口标识'' AFTER user_turn_count');
PREPARE migration FROM @ddl;
EXECUTE migration;
DEALLOCATE PREPARE migration;

SET @ddl = IF(EXISTS (
    SELECT 1 FROM information_schema.statistics
    WHERE table_schema = DATABASE()
      AND table_name = 'chat_session'
      AND index_name = 'uk_chat_session_conversation'
), 'DO 0', 'ALTER TABLE chat_session ADD UNIQUE KEY uk_chat_session_conversation (dify_conversation_id)');
PREPARE migration FROM @ddl;
EXECUTE migration;
DEALLOCATE PREPARE migration;

CREATE TABLE IF NOT EXISTS chat_daily_usage (
    id              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    identity_type   VARCHAR(16)     NOT NULL COMMENT 'user 或 visitor',
    identity_key    VARCHAR(64)     NOT NULL COMMENT '登录用户 ID 或访客 SHA-256',
    channel         VARCHAR(16)     NOT NULL COMMENT 'site/student/employee',
    quota_date      DATE            NOT NULL COMMENT '北京时间自然日',
    messages_used   INT UNSIGNED    NOT NULL DEFAULT 0 COMMENT '当天 user 消息数',
    create_time     DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,
    update_time     DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uk_chat_daily_identity_day (identity_type, identity_key, quota_date),
    KEY idx_chat_daily_group_day (channel, quota_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='聊天每日用户消息额度';

CREATE TABLE IF NOT EXISTS chat_window_usage (
    id              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    conversation_id VARCHAR(128)    NOT NULL COMMENT 'Dify sys.conversation_id；旧客户端使用 legacy 前缀',
    identity_type   VARCHAR(16)     NOT NULL COMMENT 'user 或 visitor',
    identity_key    VARCHAR(64)     NOT NULL COMMENT '登录用户 ID 或访客 SHA-256',
    channel         VARCHAR(16)     NOT NULL COMMENT 'site/student/employee',
    quota_date      DATE            NOT NULL COMMENT '北京时间自然日',
    messages_used   INT UNSIGNED    NOT NULL DEFAULT 0 COMMENT '该窗口当天 user 消息数',
    create_time     DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,
    update_time     DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uk_chat_window_conversation_day (conversation_id, quota_date),
    KEY idx_chat_window_identity_day (identity_type, identity_key, quota_date),
    KEY idx_chat_window_group_day (channel, quota_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='聊天窗口每日用户消息额度';
