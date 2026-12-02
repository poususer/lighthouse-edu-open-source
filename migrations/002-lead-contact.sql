USE education_service;

SET @ddl = IF(EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = DATABASE() AND table_name = 'crm_lead' AND column_name = 'chat_session_id'
), 'DO 0', 'ALTER TABLE crm_lead ADD COLUMN chat_session_id VARCHAR(64) NULL');
PREPARE migration FROM @ddl;
EXECUTE migration;
DEALLOCATE PREPARE migration;

SET @ddl = IF(EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = DATABASE() AND table_name = 'crm_lead' AND column_name = 'contact_normalized'
), 'DO 0', 'ALTER TABLE crm_lead ADD COLUMN contact_normalized VARCHAR(128) COLLATE utf8mb4_bin GENERATED ALWAYS AS (NULLIF(REPLACE(REPLACE(contact_info, '' '', ''''), ''-'', ''''), '''')) VIRTUAL');
PREPARE migration FROM @ddl;
EXECUTE migration;
DEALLOCATE PREPARE migration;

SET @ddl = IF(EXISTS (
    SELECT 1 FROM information_schema.statistics
    WHERE table_schema = DATABASE() AND table_name = 'crm_lead' AND index_name = 'uk_lead_contact'
), 'DO 0', 'ALTER TABLE crm_lead ADD UNIQUE INDEX uk_lead_contact (contact_normalized)');
PREPARE migration FROM @ddl;
EXECUTE migration;
DEALLOCATE PREPARE migration;
