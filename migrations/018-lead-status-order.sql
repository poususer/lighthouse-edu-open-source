USE education_service;

-- 线索状态顺序改为：new（新线索）→ qualified（已研判）→ contacting（沟通中）→ signed（已签约）。
-- 存量数据按旧语义映射：旧 qualified 一定联系过 → contacting；旧 contacting 一定没研判 → new；
-- signed / lost 不动。up.ps1 每次启动都会重跑全部迁移，因此用 _data_migrations 守门，只执行一次。

CREATE TABLE IF NOT EXISTS `_data_migrations` (
    `name`       VARCHAR(128) NOT NULL COMMENT '迁移标识',
    `applied_at` DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (`name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='一次性数据迁移记录';

START TRANSACTION;

INSERT IGNORE INTO `_data_migrations` (`name`) VALUES ('018-lead-status-order');

SET @pending = IF(ROW_COUNT() = 1,
    'UPDATE crm_lead SET status = CASE status WHEN ''qualified'' THEN ''contacting'' WHEN ''contacting'' THEN ''new'' ELSE status END WHERE status IN (''qualified'', ''contacting'')',
    'DO 0');
PREPARE migration FROM @pending;
EXECUTE migration;
DEALLOCATE PREPARE migration;
COMMIT;
