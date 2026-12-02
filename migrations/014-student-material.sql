USE education_service;

-- 学生申请材料清单。status 即生命周期：pending/uploaded/received/returned/void。
-- 不预埋模板字段，模板与套用由 015 迁移负责。
CREATE TABLE IF NOT EXISTS student_material (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
    student_id BIGINT UNSIGNED NOT NULL COMMENT '学生ID',
    progress_id BIGINT UNSIGNED NULL COMMENT '关联申请进度ID，可空',
    name VARCHAR(255) NOT NULL COMMENT '材料名称',
    description VARCHAR(1000) NULL COMMENT '说明与要求',
    `required` TINYINT NOT NULL DEFAULT 1 COMMENT '是否必需',
    status VARCHAR(16) NOT NULL DEFAULT 'pending' COMMENT '状态：pending/uploaded/received/returned/void',
    file_id BIGINT UNSIGNED NULL COMMENT 'uploaded_file.id',
    file_key VARCHAR(64) NULL COMMENT 'uploaded_file.file_key',
    file_name VARCHAR(255) NULL COMMENT '上传时的原始文件名',
    upload_time DATETIME NULL COMMENT '学生上传时间',
    reviewer_id BIGINT UNSIGNED NULL COMMENT '审核人ID',
    review_time DATETIME NULL COMMENT '审核时间',
    review_comment VARCHAR(512) NULL COMMENT '审核备注',
    creator_id BIGINT UNSIGNED NOT NULL COMMENT '创建人ID',
    create_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    update_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    KEY idx_material_student (student_id),
    KEY idx_material_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='学生申请材料清单';
