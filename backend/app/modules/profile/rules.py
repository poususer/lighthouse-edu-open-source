"""Deterministic gates and hybrid scoring for customer profile evaluation."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


RULE_WEIGHT = Decimal("0.35")
LLM_WEIGHT = Decimal("0.65")
LOW_CONFIDENCE = Decimal("0.65")
REVIEW_SCORE_GAP = Decimal("25")


def number(value):
    if isinstance(value, bool):
        raise ValueError("boolean is not a number")
    result = Decimal(str(value))
    if not result.is_finite():
        raise ValueError("non-finite number")
    return result


def matches(fields, condition):
    actual = fields.get(condition["field"])
    if actual is None or actual == "" or actual == []:
        return False
    op = condition["op"]
    expected = condition.get("value")
    if op == "exists":
        return True
    if op in ("eq", "ne"):
        return (actual == expected) == (op == "eq")
    if op in ("in", "not_in"):
        values = actual if isinstance(actual, list) else [actual]
        present = any(v in expected for v in values)
        return present == (op == "in")
    if op == "contains":
        return isinstance(actual, (str, list)) and isinstance(expected, str) and expected in actual
    try:
        if op == "between":
            return number(expected[0]) <= number(actual) <= number(expected[1])
        if op == "gte":
            return number(actual) >= number(expected)
        if op == "lte":
            return number(actual) <= number(expected)
    except (InvalidOperation, ValueError):
        return False
    raise ValueError(f"未知研判操作 {op}")


def _conditions(fields, conditions, reasons):
    total = earned = Decimal(0)
    for condition in conditions:
        weight = number(condition["weight"])
        hit = matches(fields, condition)
        earned += weight if hit else 0
        total += weight
        reasons.append(
            f"{'命中' if hit else '未命中'} {condition['label']}（权重 {weight}）"
        )
    return earned, total


def assess(fields, rules):
    """Evaluate every candidate rule without discarding lower-priority products."""
    candidates = []
    for rule in rules:
        content = rule["rule_content"]
        reasons = [rule["rule_name"]]
        earned, total = _conditions(fields, content["conditions"], reasons)
        points = (
            (earned * 100 / total).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if total
            else Decimal(0)
        )

        gate_reasons = []
        gates = content.get("gates", [])
        gates_passed = all(matches(fields, gate) for gate in gates)
        for gate in gates:
            hit = matches(fields, gate)
            gate_reasons.append(f"门槛{'通过' if hit else '未通过'} {gate['label']}")

        veto_reasons = []
        vetoed = False
        for veto in content.get("veto", []):
            hit = matches(fields, veto)
            vetoed |= hit
            veto_reasons.append(f"否决{'触发' if hit else '未触发'} {veto['label']}")

        candidates.append(
            {
                "product_line": rule["product_line"],
                "rule_name": rule["rule_name"],
                "rule_priority": rule["priority"],
                "rule_score": points,
                "eligible": gates_passed and not vetoed,
                "gates_passed": gates_passed,
                "vetoed": vetoed,
                "allowed_programs": content.get("allowed_programs", []),
                "reason": "\n".join(reasons + gate_reasons + veto_reasons),
            }
        )

    return sorted(
        candidates,
        key=lambda candidate: (-candidate["rule_priority"], candidate["rule_name"]),
    )


def score(fields, rules):
    candidates = assess(fields, rules)
    best = max((candidate["rule_score"] for candidate in candidates), default=Decimal(0))
    for candidate in candidates:
        if candidate["eligible"] and candidate["rule_score"] >= 50:
            return dict(
                match_result="matched" if candidate["rule_score"] >= 80 else "partial",
                matched_product=candidate["product_line"],
                match_score=candidate["rule_score"],
                match_reason=candidate["reason"],
                matched_rules=[candidate["rule_name"]],
            )
    reasons = "\n".join(candidate["reason"] for candidate in candidates)
    return dict(
        match_result="not_matched",
        matched_product=None,
        match_score=best,
        match_reason=reasons or "没有启用的候选规则",
        matched_rules=[],
    )


def _text_list(value, limit=6, max_length=300):
    if not isinstance(value, list):
        return []
    result = []
    for item in value:
        if not isinstance(item, str):
            continue
        text = " ".join(item.split()).strip()
        if text and text not in result:
            result.append(text[:max_length])
        if len(result) >= limit:
            break
    return result


def normalize_judgments(payload, candidates):
    """Validate model output against active products and their program catalogs."""
    if isinstance(payload, dict):
        payload = payload.get("judgments")
    if not isinstance(payload, list):
        return []

    products = {}
    for candidate in candidates:
        catalog = candidate["allowed_programs"]
        products[candidate["product_line"]] = (
            set(catalog) if isinstance(catalog, list) else set()
        )
    normalized = []
    seen = set()
    for item in payload:
        if not isinstance(item, dict):
            continue
        product = item.get("product_line")
        if product not in products or product in seen:
            continue
        try:
            score_value = number(item.get("score"))
            confidence = number(item.get("confidence"))
        except (InvalidOperation, ValueError, TypeError):
            continue
        if not 0 <= score_value <= 100 or not 0 <= confidence <= 1:
            continue
        programs = [
            name
            for name in _text_list(item.get("recommended_programs"), limit=5)
            if name in products[product]
        ]
        seen.add(product)
        normalized.append(
            {
                "product_line": product,
                "score": score_value.quantize(Decimal("0.01")),
                "confidence": confidence.quantize(Decimal("0.01")),
                "recommended_programs": programs,
                "evidence": _text_list(item.get("evidence")),
                "risks": _text_list(item.get("risks"), limit=4),
                "reason": str(item.get("reason") or "").strip()[:1000],
            }
        )
    return normalized


def _result_for(score_value, review):
    if score_value < 50:
        return "not_matched"
    if score_value < 80 or review:
        return "partial"
    return "matched"


def hybrid(fields, rules, llm_payload):
    """Fuse deterministic eligibility with the model's grounded fit score."""
    candidates = assess(fields, rules)
    judgments = normalize_judgments(llm_payload, candidates)
    judgment_by_product = {
        judgment["product_line"]: judgment for judgment in judgments
    }

    if not judgments:
        result = score(fields, rules)
        selected = next(
            (
                candidate
                for candidate in candidates
                if candidate["product_line"] == result["matched_product"]
            ),
            None,
        )
        result.update(
            {
                "rule_score": (
                    float(selected["rule_score"]) if selected else None
                ),
                "llm_score": None,
                "llm_confidence": None,
                "decision_source": "rule_fallback",
                "requires_human_review": True,
                "evidence": [],
                "risks": ["AI 综合研判不可用，当前为规则保底结果"],
                "recommended_programs": [],
                "candidates": [
                    _candidate_output(candidate, None, candidate["rule_score"])
                    for candidate in candidates
                ],
            }
        )
        return result

    fused = []
    for candidate in candidates:
        judgment = judgment_by_product.get(candidate["product_line"])
        if judgment is None:
            final_score = candidate["rule_score"]
            review = True
        else:
            final_score = (
                candidate["rule_score"] * RULE_WEIGHT
                + judgment["score"] * LLM_WEIGHT
            ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            review = (
                abs(candidate["rule_score"] - judgment["score"]) > REVIEW_SCORE_GAP
                or judgment["confidence"] < LOW_CONFIDENCE
            )
        result = (
            "not_matched"
            if not candidate["eligible"]
            else _result_for(final_score, review)
        )
        fused.append(
            {
                **candidate,
                "judgment": judgment,
                "final_score": final_score,
                "match_result": result,
                "requires_human_review": review,
            }
        )

    fused.sort(
        key=lambda item: (
            not item["eligible"],
            -item["final_score"],
            -item["rule_priority"],
            item["rule_name"],
        )
    )
    selected = fused[0]
    matched = selected["eligible"] and selected["final_score"] >= 50
    judgment = selected["judgment"]

    reason_parts = [
        f"规则得分 {selected['rule_score']}，AI 得分 "
        f"{judgment['score'] if judgment else '—'}，最终得分 {selected['final_score']}。"
    ]
    if judgment and judgment["reason"]:
        reason_parts.append(f"AI 研判依据：{judgment['reason']}")
    reason_parts.append(selected["reason"])
    review_reasons = []
    if selected["requires_human_review"]:
        if judgment is None:
            review_reasons.append("候选产品缺少 AI 结果")
        else:
            if abs(selected["rule_score"] - judgment["score"]) > REVIEW_SCORE_GAP:
                review_reasons.append("规则与 AI 分差超过 25 分")
            if judgment["confidence"] < LOW_CONFIDENCE:
                review_reasons.append("AI 置信度低于 0.65")
        reason_parts.append("需人工复核：" + "、".join(review_reasons))

    return {
        "match_result": selected["match_result"] if matched else "not_matched",
        "matched_product": selected["product_line"] if matched else None,
        "match_score": selected["final_score"],
        "match_reason": "\n".join(reason_parts),
        "matched_rules": [selected["rule_name"]] if matched else [],
        "recommended_programs": (
            judgment["recommended_programs"] if matched and judgment else []
        ),
        "rule_score": float(selected["rule_score"]),
        "llm_score": float(judgment["score"]) if judgment else None,
        "llm_confidence": float(judgment["confidence"]) if judgment else None,
        "decision_source": "hybrid" if judgment else "rule_fallback",
        "requires_human_review": selected["requires_human_review"],
        "evidence": judgment["evidence"] if judgment else [],
        "risks": judgment["risks"] if judgment else [],
        "candidates": [
            _candidate_output(
                candidate,
                judgment_by_product.get(candidate["product_line"]),
                next(
                    item["final_score"]
                    for item in fused
                    if item["product_line"] == candidate["product_line"]
                ),
            )
            for candidate in candidates
        ],
    }


def _candidate_output(candidate, judgment, final_score):
    return {
        "product_line": candidate["product_line"],
        "rule_name": candidate["rule_name"],
        "rule_score": float(candidate["rule_score"]),
        "llm_score": float(judgment["score"]) if judgment else None,
        "final_score": float(final_score),
        "eligible": candidate["eligible"],
        "vetoed": candidate["vetoed"],
        "gates_passed": candidate["gates_passed"],
        "requires_human_review": (
            judgment is None
            or judgment["confidence"] < LOW_CONFIDENCE
            or abs(candidate["rule_score"] - judgment["score"]) > REVIEW_SCORE_GAP
        ),
    }
