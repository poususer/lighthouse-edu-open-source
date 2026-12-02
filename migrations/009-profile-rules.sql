-- Deterministic customer-profile scoring seeds for the employee assistant demo.
-- Re-running this file updates the same three named rules instead of adding copies.

SET NAMES utf8mb4;

START TRANSACTION;

DELETE FROM profile_rule
WHERE product_line IN (
  '新加坡就业大专项目',
  '新加坡国际本硕升学计划',
  '中德精英人才共建计划'
)
OR rule_name IN (
  '新加坡就业大专项目',
  '新加坡国际本硕升学计划',
  '中德精英人才共建计划'
);

INSERT INTO profile_rule (product_line, rule_name, rule_content, priority, status)
VALUES (
  '新加坡就业大专项目',
  '新加坡就业大专项目',
  JSON_OBJECT(
    'conditions', JSON_ARRAY(
      JSON_OBJECT('field', 'intended_country', 'op', 'contains', 'value', '新加坡',
                  'weight', 30, 'label', '意向国家为新加坡'),
      JSON_OBJECT('field', 'intended_major', 'op', 'exists',
                  'weight', 40, 'label', '已有意向专业'),
      JSON_OBJECT('field', 'education_level', 'op', 'exists',
                  'weight', 20, 'label', '已有学历背景'),
      JSON_OBJECT('field', 'age', 'op', 'between', 'value', JSON_ARRAY(17, 35),
                  'weight', 5, 'label', '年龄 17-35 岁'),
      JSON_OBJECT('field', 'language_score', 'op', 'exists',
                  'weight', 5, 'label', '已有语言成绩')
    ),
    'veto', JSON_ARRAY(
      JSON_OBJECT('field', 'intended_country', 'op', 'contains', 'value', '德国',
                  'label', '意向国家为德国')
    )
  ),
  30,
  1
);

INSERT INTO profile_rule (product_line, rule_name, rule_content, priority, status)
VALUES (
  '新加坡国际本硕升学计划',
  '新加坡国际本硕升学计划',
  JSON_OBJECT(
    'conditions', JSON_ARRAY(
      JSON_OBJECT('field', 'intended_country', 'op', 'contains', 'value', '新加坡',
                  'weight', 35, 'label', '意向国家为新加坡'),
      JSON_OBJECT('field', 'age', 'op', 'between', 'value', JSON_ARRAY(14, 22),
                  'weight', 20, 'label', '年龄 14-22 岁'),
      JSON_OBJECT('field', 'education_level', 'op', 'exists',
                  'weight', 20, 'label', '已有学历背景'),
      JSON_OBJECT('field', 'language_score', 'op', 'exists',
                  'weight', 10, 'label', '已有语言成绩'),
      JSON_OBJECT('field', 'intended_major', 'op', 'exists',
                  'weight', 15, 'label', '已有意向专业')
    ),
    'veto', JSON_ARRAY(
      JSON_OBJECT('field', 'intended_country', 'op', 'contains', 'value', '德国',
                  'label', '意向国家为德国')
    )
  ),
  20,
  1
);

INSERT INTO profile_rule (product_line, rule_name, rule_content, priority, status)
VALUES (
  '中德精英人才共建计划',
  '中德精英人才共建计划',
  JSON_OBJECT(
    'conditions', JSON_ARRAY(
      JSON_OBJECT('field', 'intended_country', 'op', 'contains', 'value', '德国',
                  'weight', 35, 'label', '意向国家为德国'),
      JSON_OBJECT('field', 'age', 'op', 'between', 'value', JSON_ARRAY(18, 35),
                  'weight', 20, 'label', '年龄 18-35 岁'),
      JSON_OBJECT('field', 'education_level', 'op', 'exists',
                  'weight', 20, 'label', '已有学历背景'),
      JSON_OBJECT('field', 'language_score', 'op', 'exists',
                  'weight', 15, 'label', '已有语言成绩'),
      JSON_OBJECT('field', 'intended_major', 'op', 'exists',
                  'weight', 10, 'label', '已有意向专业')
    ),
    'veto', JSON_ARRAY(
      JSON_OBJECT('field', 'intended_country', 'op', 'contains', 'value', '新加坡',
                  'label', '意向国家为新加坡')
    )
  ),
  10,
  1
);

COMMIT;
