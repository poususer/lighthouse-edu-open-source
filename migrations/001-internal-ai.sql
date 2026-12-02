USE education_service;

CREATE TABLE IF NOT EXISTS nl2sql_audit (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    user_id BIGINT UNSIGNED NOT NULL,
    question TEXT NOT NULL,
    generated_sql TEXT NULL,
    row_count INT UNSIGNED NOT NULL DEFAULT 0,
    duration_ms INT UNSIGNED NOT NULL DEFAULT 0,
    status ENUM('success', 'failed') NOT NULL,
    error_message TEXT NULL,
    create_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY idx_user_time (user_id, create_time)
);

CREATE TABLE IF NOT EXISTS uploaded_file (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    file_key CHAR(36) NOT NULL,
    original_name VARCHAR(255) NOT NULL,
    content_type VARCHAR(128) NOT NULL,
    size BIGINT UNSIGNED NOT NULL,
    rel_path VARCHAR(512) NOT NULL,
    uploader_id BIGINT UNSIGNED NOT NULL,
    create_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uk_file_key (file_key)
);

SET @ddl = IF(EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = DATABASE() AND table_name = 'notification_log' AND column_name = 'read_time'
), 'DO 0', 'ALTER TABLE notification_log ADD COLUMN read_time DATETIME NULL');
PREPARE migration FROM @ddl;
EXECUTE migration;
DEALLOCATE PREPARE migration;

SET @ddl = IF(EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = DATABASE() AND table_name = 'event_registration' AND column_name = 'contact_hash'
), 'DO 0', 'ALTER TABLE event_registration ADD COLUMN contact_hash CHAR(64) NULL');
PREPARE migration FROM @ddl;
EXECUTE migration;
DEALLOCATE PREPARE migration;

SET @ddl = IF(EXISTS (
    SELECT 1 FROM information_schema.statistics
    WHERE table_schema = DATABASE() AND table_name = 'event_registration' AND index_name = 'uk_event_contact_hash'
), 'DO 0', 'ALTER TABLE event_registration ADD UNIQUE KEY uk_event_contact_hash (event_id, contact_hash)');
PREPARE migration FROM @ddl;
EXECUTE migration;
DEALLOCATE PREPARE migration;
