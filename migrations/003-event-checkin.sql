USE education_service;

SET @ddl = IF(EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = DATABASE() AND table_name = 'event_lecture' AND column_name = 'checkin_code'
), 'DO 0', 'ALTER TABLE event_lecture ADD COLUMN checkin_code VARCHAR(32) NULL');
PREPARE migration FROM @ddl;
EXECUTE migration;
DEALLOCATE PREPARE migration;

SET @ddl = IF(EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = DATABASE() AND table_name = 'event_lecture' AND column_name = 'checkin_enabled'
), 'DO 0', 'ALTER TABLE event_lecture ADD COLUMN checkin_enabled TINYINT NOT NULL DEFAULT 0');
PREPARE migration FROM @ddl;
EXECUTE migration;
DEALLOCATE PREPARE migration;
