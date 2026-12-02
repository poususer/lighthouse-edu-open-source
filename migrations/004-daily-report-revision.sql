USE education_service;

SET @ddl = IF(EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = DATABASE() AND table_name = 'employee_daily_report'
      AND column_name = 'first_submitted_time'
), 'DO 0', 'ALTER TABLE employee_daily_report ADD COLUMN first_submitted_time DATETIME NULL');
PREPARE migration FROM @ddl;
EXECUTE migration;
DEALLOCATE PREPARE migration;

SET @ddl = IF(EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = DATABASE() AND table_name = 'employee_daily_report'
      AND column_name = 'revision_deadline'
), 'DO 0', 'ALTER TABLE employee_daily_report ADD COLUMN revision_deadline DATETIME NULL');
PREPARE migration FROM @ddl;
EXECUTE migration;
DEALLOCATE PREPARE migration;

SET @ddl = IF(EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = DATABASE() AND table_name = 'employee_daily_report'
      AND column_name = 'version_count'
), 'DO 0', 'ALTER TABLE employee_daily_report ADD COLUMN version_count INT NOT NULL DEFAULT 0');
PREPARE migration FROM @ddl;
EXECUTE migration;
DEALLOCATE PREPARE migration;

SET @ddl = IF(EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = DATABASE() AND table_name = 'employee_daily_report'
      AND column_name = 'last_modified_time'
), 'DO 0', 'ALTER TABLE employee_daily_report ADD COLUMN last_modified_time DATETIME NULL');
PREPARE migration FROM @ddl;
EXECUTE migration;
DEALLOCATE PREPARE migration;

CREATE TABLE IF NOT EXISTS `employee_daily_report_history` (
    `id`                  BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
    `report_id`           BIGINT UNSIGNED NOT NULL              COMMENT '日报ID',
    `version_no`          INT             DEFAULT NULL           COMMENT '内容版本号，退回事件为空',
    `action`              ENUM('legacy','submitted','revised','reopened') NOT NULL COMMENT '事件类型',
    `raw_content`         TEXT            DEFAULT NULL           COMMENT '原始内容快照',
    `content`             TEXT            DEFAULT NULL           COMMENT '正文快照',
    `key_progress`        JSON            DEFAULT NULL           COMMENT '关键进展快照',
    `risks`               JSON            DEFAULT NULL           COMMENT '风险快照',
    `next_plan`           TEXT            DEFAULT NULL           COMMENT '明日计划快照',
    `actor_employee_id`   BIGINT UNSIGNED NOT NULL              COMMENT '操作人ID',
    `reopen_until`        DATETIME        DEFAULT NULL           COMMENT '退回后的修改截止时间',
    `create_time`         DATETIME        NOT NULL               COMMENT '事件时间',
    PRIMARY KEY (`id`),
    UNIQUE KEY `uk_report_version` (`report_id`,`version_no`),
    KEY `idx_report_history` (`report_id`,`create_time`,`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='员工日报版本与操作历史';

INSERT INTO `employee_daily_report_history` (
    `report_id`, `version_no`, `action`, `raw_content`, `content`,
    `key_progress`, `risks`, `next_plan`, `actor_employee_id`, `create_time`
)
SELECT
    report.`id`, 1, 'legacy', report.`raw_content`, report.`content`,
    report.`key_progress`, report.`risks`, report.`next_plan`,
    report.`employee_id`, report.`create_time`
FROM `employee_daily_report` AS report
WHERE report.`status` = 'submitted'
  AND NOT EXISTS (
      SELECT 1
      FROM `employee_daily_report_history` AS history
      WHERE history.`report_id` = report.`id`
  );

UPDATE `employee_daily_report`
SET `version_count` = 1
WHERE `status` = 'submitted' AND `version_count` < 1;
