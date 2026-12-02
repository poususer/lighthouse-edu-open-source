USE education_service;

-- 学生知悉：记录确认时的阶段、下一步、时间与确认人。
SET @ddl = IF(EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = DATABASE() AND table_name = 'application_progress'
      AND column_name = 'ack_stage'
), 'DO 0', 'ALTER TABLE application_progress ADD COLUMN ack_stage VARCHAR(32) NULL COMMENT ''学生确认时的阶段''');
PREPARE migration FROM @ddl;
EXECUTE migration;
DEALLOCATE PREPARE migration;

SET @ddl = IF(EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = DATABASE() AND table_name = 'application_progress'
      AND column_name = 'ack_next_action'
), 'DO 0', 'ALTER TABLE application_progress ADD COLUMN ack_next_action VARCHAR(255) NULL COMMENT ''学生确认时的下一步''');
PREPARE migration FROM @ddl;
EXECUTE migration;
DEALLOCATE PREPARE migration;

SET @ddl = IF(EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = DATABASE() AND table_name = 'application_progress'
      AND column_name = 'ack_time'
), 'DO 0', 'ALTER TABLE application_progress ADD COLUMN ack_time DATETIME NULL COMMENT ''学生确认时间''');
PREPARE migration FROM @ddl;
EXECUTE migration;
DEALLOCATE PREPARE migration;

SET @ddl = IF(EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = DATABASE() AND table_name = 'application_progress'
      AND column_name = 'ack_user_id'
), 'DO 0', 'ALTER TABLE application_progress ADD COLUMN ack_user_id BIGINT UNSIGNED NULL COMMENT ''确认的学生用户ID''');
PREPARE migration FROM @ddl;
EXECUTE migration;
DEALLOCATE PREPARE migration;

-- 每个学生独立的节点完成状态（通用 DDL 也按学生分别记录）。
CREATE TABLE IF NOT EXISTS academic_deadline_completion (
    id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    deadline_id BIGINT UNSIGNED NOT NULL,
    student_id  BIGINT UNSIGNED NOT NULL,
    done        TINYINT NOT NULL DEFAULT 0,
    done_by     BIGINT UNSIGNED NULL,
    done_time   DATETIME NULL,
    create_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    update_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uk_deadline_student (deadline_id, student_id),
    KEY idx_completion_student (student_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='学业节点每个学生的完成状态';

-- 提醒去重：同一节点、同一学生、同一档期只发一次，落库且重启不重发。
CREATE TABLE IF NOT EXISTS academic_deadline_reminder (
    id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    deadline_id BIGINT UNSIGNED NOT NULL,
    student_id  BIGINT UNSIGNED NOT NULL,
    days_before INT NOT NULL,
    status      VARCHAR(16) NOT NULL DEFAULT 'sent' COMMENT 'sent=已发送，skipped=被更近档期覆盖',
    create_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uk_deadline_student_days (deadline_id, student_id, days_before),
    KEY idx_reminder_student (student_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='学业节点提醒发送记录';

SET @ddl = IF(EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = DATABASE() AND table_name = 'academic_deadline_reminder'
      AND column_name = 'status'
), 'DO 0', 'ALTER TABLE academic_deadline_reminder ADD COLUMN status VARCHAR(16) NOT NULL DEFAULT ''sent'' COMMENT ''sent=已发送，skipped=被更近档期覆盖''');
PREPARE migration FROM @ddl;
EXECUTE migration;
DEALLOCATE PREPARE migration;
