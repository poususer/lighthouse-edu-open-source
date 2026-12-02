USE education_service;

-- 两阶段退役：先保留归档表，不直接 DROP。确认稳定后再由后续迁移物理删除。
SET @ddl = IF(
    EXISTS (
        SELECT 1 FROM information_schema.tables
        WHERE table_schema = DATABASE() AND table_name = 'knowledge_base'
    ) AND NOT EXISTS (
        SELECT 1 FROM information_schema.tables
        WHERE table_schema = DATABASE() AND table_name = '_retired_knowledge_base_20261201'
    ),
    'RENAME TABLE `knowledge_base` TO `_retired_knowledge_base_20261201`',
    'DO 0'
);
PREPARE migration FROM @ddl;
EXECUTE migration;
DEALLOCATE PREPARE migration;

SET @ddl = IF(
    EXISTS (
        SELECT 1 FROM information_schema.tables
        WHERE table_schema = DATABASE() AND table_name = 'intent_config'
    ) AND NOT EXISTS (
        SELECT 1 FROM information_schema.tables
        WHERE table_schema = DATABASE() AND table_name = '_retired_intent_config_20261201'
    ),
    'RENAME TABLE `intent_config` TO `_retired_intent_config_20261201`',
    'DO 0'
);
PREPARE migration FROM @ddl;
EXECUTE migration;
DEALLOCATE PREPARE migration;

SET @ddl = IF(
    EXISTS (
        SELECT 1 FROM information_schema.tables
        WHERE table_schema = DATABASE() AND table_name = 'overseas_life_knowledge'
    ) AND NOT EXISTS (
        SELECT 1 FROM information_schema.tables
        WHERE table_schema = DATABASE() AND table_name = '_retired_overseas_life_knowledge_20261201'
    ),
    'RENAME TABLE `overseas_life_knowledge` TO `_retired_overseas_life_knowledge_20261201`',
    'DO 0'
);
PREPARE migration FROM @ddl;
EXECUTE migration;
DEALLOCATE PREPARE migration;

SET @ddl = IF(
    EXISTS (
        SELECT 1 FROM information_schema.tables
        WHERE table_schema = DATABASE() AND table_name = 'onboarding_guide'
    ) AND NOT EXISTS (
        SELECT 1 FROM information_schema.tables
        WHERE table_schema = DATABASE() AND table_name = '_retired_onboarding_guide_20261201'
    ),
    'RENAME TABLE `onboarding_guide` TO `_retired_onboarding_guide_20261201`',
    'DO 0'
);
PREPARE migration FROM @ddl;
EXECUTE migration;
DEALLOCATE PREPARE migration;

SET @ddl = IF(
    EXISTS (
        SELECT 1 FROM information_schema.tables
        WHERE table_schema = DATABASE() AND table_name = 'report_schedule'
    ) AND NOT EXISTS (
        SELECT 1 FROM information_schema.tables
        WHERE table_schema = DATABASE() AND table_name = '_retired_report_schedule_20261201'
    ),
    'RENAME TABLE `report_schedule` TO `_retired_report_schedule_20261201`',
    'DO 0'
);
PREPARE migration FROM @ddl;
EXECUTE migration;
DEALLOCATE PREPARE migration;
