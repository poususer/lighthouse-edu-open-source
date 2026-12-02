USE education_service;

SET @ddl = IF(EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = DATABASE() AND table_name = 'crm_lead' AND column_name = 'student_id'
), 'DO 0', 'ALTER TABLE crm_lead ADD COLUMN student_id BIGINT UNSIGNED NULL COMMENT ''关联学生ID''');
PREPARE migration FROM @ddl;
EXECUTE migration;
DEALLOCATE PREPARE migration;

SET @ddl = IF(EXISTS (
    SELECT 1 FROM information_schema.statistics
    WHERE table_schema = DATABASE() AND table_name = 'crm_lead' AND index_name = 'uk_lead_student'
), 'DO 0', 'ALTER TABLE crm_lead ADD UNIQUE INDEX uk_lead_student (student_id)');
PREPARE migration FROM @ddl;
EXECUTE migration;
DEALLOCATE PREPARE migration;
