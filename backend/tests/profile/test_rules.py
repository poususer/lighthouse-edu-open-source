from decimal import Decimal

import pytest

from app.modules.profile.rules import assess, hybrid, matches, score


@pytest.mark.parametrize('op,actual,target,hit', [
    ('eq', '高中', '高中', True), ('ne', '高中', '本科', True), ('in', ['SG'], ['SG'], True),
    ('not_in', ['DE'], ['SG'], True), ('not_in', None, ['SG'], False), ('gte', '20', 20, True),
    ('lte', 20, 20, True), ('between', 22, [16, 22], True), ('between', 23, [16, 22], False),
    ('contains', '新加坡、德国', '德国', True), ('exists', 0, None, True), ('exists', '', None, False),
    ('gte', '未知', 20, False), ('ne', None, 3, False),
])
def test_operator(op, actual, target, hit):
    assert matches({'a': actual}, {'field': 'a', 'op': op, 'value': target}) is hit


def rule(weight, priority=1, allowed_programs=None, gates=None):
    return {
        'id': priority,
        'priority': priority,
        'product_line': f'P{priority}',
        'rule_name': f'R{priority}',
        'rule_content': {
            'conditions': [
                {'field': 'age', 'op': 'gte', 'value': 18, 'weight': weight, 'label': '成年'},
                {'field': 'absent', 'op': 'exists', 'weight': 100-weight, 'label': '补充资料'},
            ],
            'gates': gates or [],
            'veto': [{'field': 'destination', 'op': 'eq', 'value': '其他', 'label': '地区不符'}],
            'allowed_programs': allowed_programs or [],
        },
    }


@pytest.mark.parametrize('weight,expected', [(49.99, 'not_matched'), (50, 'partial'),
                                            (79.99, 'partial'), (80, 'matched')])
def test_threshold(weight, expected):
    assert score({'age': 18}, [rule(weight)])['match_result'] == expected


def test_priority_veto_and_repeatability():
    rules = [rule(100), rule(80, 2)]
    result = score({'age': 19}, rules)
    assert result['matched_product'] == 'P2' and result['match_score'] == Decimal('80.00')
    assert [score({'age': 19}, rules) for _ in range(10)] == [result] * 10
    failed = score({'age': 19, 'destination': '其他'}, rules)
    assert failed['matched_product'] is None and failed['match_score'] == 100
    assert failed['match_result'] == 'not_matched' and '否决触发' in failed['match_reason']


def test_assess_keeps_every_candidate_and_applies_hard_gates():
    rules = [
        rule(90, 1),
        rule(
            100,
            2,
            gates=[
                {
                    'field': 'visa',
                    'op': 'eq',
                    'value': 'yes',
                    'label': '签证资格',
                }
            ],
        ),
    ]
    candidates = assess({'age': 20}, rules)
    assert [item['product_line'] for item in candidates] == ['P2', 'P1']
    assert candidates[0]['eligible'] is False and candidates[0]['gates_passed'] is False
    assert candidates[1]['eligible'] is True


def test_hybrid_fuses_scores_and_filters_program_catalog():
    rules = [rule(80, allowed_programs=['应用软件开发'])]
    result = hybrid(
        {'age': 20},
        rules,
        {
            'judgments': [
                {
                    'product_line': 'P1',
                    'score': 91,
                    'confidence': 0.91,
                    'recommended_programs': ['应用软件开发', '不存在的专业'],
                    'evidence': ['本科计算机专业'],
                    'risks': [],
                    'reason': '专业与项目方向一致',
                }
            ]
        },
    )
    assert result['match_result'] == 'matched'
    assert result['match_score'] == Decimal('87.15')
    assert result['decision_source'] == 'hybrid'
    assert result['recommended_programs'] == ['应用软件开发']
    assert result['evidence'] == ['本科计算机专业']
    assert result['requires_human_review'] is False


def test_hybrid_hard_veto_cannot_be_overridden_by_model():
    result = hybrid(
        {'age': 20, 'destination': '其他'},
        [rule(100)],
        {
            'judgments': [
                {
                    'product_line': 'P1',
                    'score': 100,
                    'confidence': 1,
                    'recommended_programs': [],
                    'evidence': [],
                    'risks': [],
                    'reason': '模型认为匹配',
                }
            ]
        },
    )
    assert result['match_result'] == 'not_matched'
    assert result['matched_product'] is None


def test_hybrid_marks_large_disagreement_for_review():
    result = hybrid(
        {'age': 20},
        [rule(90)],
        {
            'judgments': [
                {
                    'product_line': 'P1',
                    'score': 50,
                    'confidence': 0.9,
                    'recommended_programs': [],
                    'evidence': [],
                    'risks': ['经历与项目方向弱相关'],
                    'reason': '匹配有限',
                }
            ]
        },
    )
    assert result['match_result'] == 'partial'
    assert result['match_score'] == Decimal('64.00')
    assert result['requires_human_review'] is True
    assert '分差超过 25 分' in result['match_reason']
