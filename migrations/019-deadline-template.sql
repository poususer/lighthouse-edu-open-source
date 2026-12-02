USE education_service;

-- 学业节点模板：保存可复用的节点清单，不保存固定年份的绝对日期。
CREATE TABLE IF NOT EXISTS deadline_template (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
    name VARCHAR(200) NOT NULL COMMENT '模板名称',
    description VARCHAR(1000) NULL COMMENT '模板说明',
    school VARCHAR(128) NULL COMMENT '适用院校，可空',
    country VARCHAR(64) NULL COMMENT '适用国家，可空',
    source_file_id BIGINT UNSIGNED NULL COMMENT '来源文档 uploaded_file.id，可空',
    ai_raw_output JSON NULL COMMENT 'AI 抽取原始输出，可空',
    creator_id BIGINT UNSIGNED NOT NULL COMMENT '创建人ID',
    status VARCHAR(16) NOT NULL DEFAULT 'active' COMMENT '状态：active/disabled',
    create_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    update_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    PRIMARY KEY (id),
    KEY idx_deadline_template_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='学业节点模板';

-- 模板条目：套用时按基准日期 + offset_days 生成学生个人节点。
CREATE TABLE IF NOT EXISTS deadline_template_item (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
    template_id BIGINT UNSIGNED NOT NULL COMMENT 'deadline_template.id',
    title VARCHAR(255) NOT NULL COMMENT '节点名称',
    deadline_type VARCHAR(16) NOT NULL DEFAULT 'other' COMMENT '节点类型',
    description VARCHAR(1000) NULL COMMENT '说明',
    offset_days INT NOT NULL DEFAULT 0 COMMENT '相对基准日期的天数，可为负数',
    reminder_enabled TINYINT NOT NULL DEFAULT 1 COMMENT '是否提醒',
    reminder_days JSON NULL COMMENT '提前提醒天数数组',
    sort_order INT NOT NULL DEFAULT 0 COMMENT '排序',
    PRIMARY KEY (id),
    KEY idx_deadline_template_item_template (template_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='学业节点模板条目';

-- 记录节点来源模板；可空，旧数据无需回填。
SET @ddl = IF(EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = DATABASE() AND table_name = 'academic_deadline'
      AND column_name = 'template_id'
), 'DO 0', 'ALTER TABLE academic_deadline ADD COLUMN template_id BIGINT UNSIGNED NULL COMMENT ''来源节点模板ID，可空''');
PREPARE migration FROM @ddl;
EXECUTE migration;
DEALLOCATE PREPARE migration;
