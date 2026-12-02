-- Add the approved program catalog used to validate model recommendations.

UPDATE profile_rule
SET rule_content = JSON_SET(
  rule_content,
  '$.allowed_programs',
  JSON_ARRAY(
    '机电一体化技术',
    '工业机械师',
    '精密加工与数控技术',
    '自动化技术',
    '汽车机电一体化（乘用车）',
    '电动汽车与高压系统',
    '车身与车辆制造技术',
    '建筑工程与项目管理',
    '建筑设备与能源技术',
    '金属构造与焊接技术',
    '应用软件开发',
    'IT系统集成与网络安全',
    '综合护理与健康管理',
    '老年康养与康复治疗',
    '酒店与餐饮管理',
    '航空地勤与物流管理'
  )
)
WHERE product_line = '中德精英人才共建计划';
