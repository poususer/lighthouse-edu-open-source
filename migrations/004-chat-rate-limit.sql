USE education_service;

SET @ddl = IF(EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = DATABASE() AND table_name = 'chat_session' AND column_name = 'channel'
), 'DO 0', 'ALTER TABLE chat_session ADD COLUMN channel VARCHAR(16) NULL');
PREPARE migration FROM @ddl;
EXECUTE migration;
DEALLOCATE PREPARE migration;

SET @ddl = IF(EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = DATABASE() AND table_name = 'chat_session' AND column_name = 'visitor_key'
), 'DO 0', 'ALTER TABLE chat_session ADD COLUMN visitor_key CHAR(64) NULL');
PREPARE migration FROM @ddl;
EXECUTE migration;
DEALLOCATE PREPARE migration;

SET @ddl = IF(EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = DATABASE() AND table_name = 'chat_session' AND column_name = 'user_turn_count'
), 'DO 0', 'ALTER TABLE chat_session ADD COLUMN user_turn_count INT UNSIGNED NOT NULL DEFAULT 0');
PREPARE migration FROM @ddl;
EXECUTE migration;
DEALLOCATE PREPARE migration;

SET @ddl = IF(EXISTS (
    SELECT 1 FROM information_schema.statistics
    WHERE table_schema = DATABASE() AND table_name = 'chat_session' AND index_name = 'idx_chat_visitor_recent'
), 'DO 0', 'ALTER TABLE chat_session ADD INDEX idx_chat_visitor_recent (visitor_key, last_message_time)');
PREPARE migration FROM @ddl;
EXECUTE migration;
DEALLOCATE PREPARE migration;

SET @ddl = IF(EXISTS (
    SELECT 1 FROM information_schema.statistics
    WHERE table_schema = DATABASE() AND table_name = 'chat_session' AND index_name = 'idx_chat_create_time'
), 'DO 0', 'ALTER TABLE chat_session ADD INDEX idx_chat_create_time (create_time)');
PREPARE migration FROM @ddl;
EXECUTE migration;
DEALLOCATE PREPARE migration;

CREATE TABLE IF NOT EXISTS chat_visitor_daily_quota (
    id                  BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    visitor_key         CHAR(64)        NOT NULL COMMENT '访客身份哈希',
    quota_date          DATE            NOT NULL COMMENT '自然日',
    sessions_started    INT UNSIGNED    NOT NULL DEFAULT 0 COMMENT '当天已创建会话数',
    create_time         DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,
    update_time         DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uk_chat_visitor_quota_day (visitor_key, quota_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='访客每日对话会话额度';
