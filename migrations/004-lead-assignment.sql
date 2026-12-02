USE education_service;

SET @ddl = IF(EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = DATABASE() AND table_name = 'crm_lead' AND column_name = 'pool_since'
), 'DO 0', 'ALTER TABLE crm_lead MODIFY owner_employee_id BIGINT UNSIGNED NULL COMMENT ''负责员工ID'', ADD pool_since DATETIME NULL, ADD INDEX idx_lead_pool (owner_employee_id, pool_since)');
PREPARE migration FROM @ddl;
EXECUTE migration;
DEALLOCATE PREPARE migration;

UPDATE crm_lead l JOIN sys_user u ON u.id = l.owner_employee_id
SET l.owner_employee_id = NULL, l.pool_since = NOW()
WHERE u.status = 'disabled' AND l.status IN ('new', 'contacting', 'qualified');
