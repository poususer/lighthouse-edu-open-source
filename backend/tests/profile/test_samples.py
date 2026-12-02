"""PROFILE_SAMPLES is the original JSON array in 用户信息数据示例.txt.
PROFILE_GOLD optionally maps sample IDs to independently approved product-line labels.
"""
import json
import os
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from app.db.session import get_engine
from app.modules.profile.extraction import workflow
from app.modules.profile.repository import active_rules
from app.modules.profile.rules import score


def sample_case(row):
    fields = {k: v for k, v in row.items() if k not in ('id', 'target_project', 'tag_weight')}
    return row['id'], json.dumps(fields, ensure_ascii=False), row['target_project']


def test_sample_input_excludes_answer():
    identifier, text, expected = sample_case({'id': 'U_001', 'age': 18, 'target_project': 'test',
                                              'tag_weight': {'demo': 1}})
    assert identifier == 'U_001' and expected == 'test'
    assert json.loads(text) == {'age': 18}


def test_official_samples():
    path = Path(os.getenv('PROFILE_SAMPLES', '用户研判规则/用户信息数据示例.txt'))
    if not path.is_file():
        pytest.skip('正式样例未挂载，未测匹配率')
    cases = [sample_case(row) for row in json.loads(path.read_text(encoding='utf-8-sig'))]
    ids = {identifier for identifier, _, _ in cases}
    assert len(cases) == len(ids) == 20
    labels = {identifier: expected for identifier, _, expected in cases}
    if gold_path := os.getenv('PROFILE_GOLD'):
        labels = json.loads(Path(gold_path).read_text(encoding='utf-8-sig'))
        assert set(labels) == ids
    with Session(get_engine()) as db:
        rules = active_rules(db, None)
    assert rules, '缺少启用的正式规则'
    correct = 0
    print('样例 | 预期 | 实际 | 命中')
    for identifier, text, _ in cases:
        fields = workflow('sample-evaluation', text=text)
        product = score(fields, rules)['matched_product']
        hit = product == labels[identifier]
        correct += hit
        print(f'{identifier} | {labels[identifier]} | {product} | {hit}')
    print(f'{correct}/20')
    assert correct >= 16
