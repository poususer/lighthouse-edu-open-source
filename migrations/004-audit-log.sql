USE education_service;

CREATE TABLE IF NOT EXISTS audit_log (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    request_id VARCHAR(64) NOT NULL,
    operation_id VARCHAR(64) NOT NULL,
    action VARCHAR(32) NOT NULL,
    actor_kind VARCHAR(16) NOT NULL,
    actor_user_id BIGINT UNSIGNED NULL,
    actor_key VARCHAR(128) NULL,
    chat_session_id VARCHAR(64) NULL,
    source_ip VARCHAR(45) NULL,
    http_method VARCHAR(8) NOT NULL,
    path VARCHAR(512) NOT NULL,
    object_type VARCHAR(64) NULL,
    object_id VARCHAR(64) NULL,
    result VARCHAR(16) NOT NULL,
    error_code VARCHAR(64) NULL,
    duration_ms INT UNSIGNED NOT NULL DEFAULT 0,
    create_time DATETIME NOT NULL,
    PRIMARY KEY (id),
    KEY idx_audit_actor_time (actor_user_id, create_time),
    KEY idx_audit_object_time (object_type, object_id, create_time),
    KEY idx_audit_time (create_time)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='操作审计主记录，仅追加';

CREATE TABLE IF NOT EXISTS audit_change (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    audit_id BIGINT UNSIGNED NOT NULL,
    object_type VARCHAR(64) NOT NULL,
    object_id VARCHAR(64) NULL,
    row_action VARCHAR(16) NOT NULL,
    field_name VARCHAR(128) NOT NULL,
    old_value JSON NULL,
    new_value JSON NULL,
    value_redacted TINYINT NOT NULL DEFAULT 0,
    PRIMARY KEY (id),
    KEY idx_audit_change_audit (audit_id),
    KEY idx_audit_change_object (object_type, object_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='操作审计字段变更，仅追加';
