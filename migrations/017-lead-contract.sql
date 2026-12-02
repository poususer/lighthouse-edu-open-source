USE education_service;

-- 同一线索可以有多次签约材料提交（不通过后修改再交），因此用独立记录表。
CREATE TABLE IF NOT EXISTS `crm_lead_contract` (
    `id`              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
    `lead_id`         BIGINT UNSIGNED NOT NULL COMMENT '关联线索ID',
    `file_id`         VARCHAR(36)     NOT NULL COMMENT '合同文件（uploaded_file.file_key）',
    `file_name`       VARCHAR(255)    DEFAULT NULL COMMENT '合同文件名',
    `attachment_ids`  TEXT            DEFAULT NULL COMMENT '其他材料文件ID列表（JSON 数组）',
    `note`            VARCHAR(500)    DEFAULT NULL COMMENT '提交备注',
    `submitter_id`    BIGINT UNSIGNED NOT NULL COMMENT '提交人',
    `submit_time`     DATETIME        NOT NULL COMMENT '提交时间',
    `ai_state`        VARCHAR(16)     NOT NULL DEFAULT 'unavailable' COMMENT 'AI结论：passed/failed/uncertain/unavailable',
    `ai_issues`       TEXT            DEFAULT NULL COMMENT 'AI 列出的问题（JSON 数组）',
    `ai_key_facts`    TEXT            DEFAULT NULL COMMENT 'AI 抽取的关键项（JSON 对象）',
    `ai_raw`          TEXT            DEFAULT NULL COMMENT 'AI 原始输出',
    `status`          VARCHAR(16)     NOT NULL DEFAULT 'pending' COMMENT '审批状态：pending/auto_approved/approved/rejected',
    `reviewer_id`     BIGINT UNSIGNED DEFAULT NULL COMMENT '复核人',
    `review_time`     DATETIME        DEFAULT NULL COMMENT '复核时间',
    `review_comment`  VARCHAR(500)    DEFAULT NULL COMMENT '复核意见',
    `create_time`     DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `update_time`     DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (`id`),
    KEY `idx_lead` (`lead_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='线索签约材料与审核记录';
