USE education_service;

-- 材料模板：只保存清单条目，不保存空白表格文件。status 即生命周期：active/disabled。
CREATE TABLE IF NOT EXISTS material_template (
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
    KEY idx_template_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='材料模板';

-- 模板条目：套用时逐项复制进 student_material，之后互不影响。
CREATE TABLE IF NOT EXISTS material_template_item (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
    template_id BIGINT UNSIGNED NOT NULL COMMENT 'material_template.id',
    name VARCHAR(255) NOT NULL COMMENT '材料名称',
    description VARCHAR(500) NULL COMMENT '说明',
    `required` TINYINT NOT NULL DEFAULT 1 COMMENT '是否必需',
    format_hint VARCHAR(200) NULL COMMENT '格式要求',
    sort_order INT NOT NULL DEFAULT 0 COMMENT '排序',
    PRIMARY KEY (id),
    KEY idx_template_item_template (template_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='材料模板条目';

-- 15C 材料表增加条目出处；可空，旧数据无需回填。
SET @ddl = IF(EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = DATABASE() AND table_name = 'student_material'
      AND column_name = 'template_id'
), 'DO 0', 'ALTER TABLE student_material ADD COLUMN template_id BIGINT UNSIGNED NULL COMMENT ''来源模板ID，可空''');
PREPARE migration FROM @ddl;
EXECUTE migration;
DEALLOCATE PREPARE migration;
