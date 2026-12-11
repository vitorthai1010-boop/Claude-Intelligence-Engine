"""Transparent, deterministic rubric evaluation for generated responses.

Scores measure rubric coverage only; they are not truth, safety, or reasoning proofs.
"""
from cie.core import terms

def evaluate_response(output: str, rubric: dict) -> dict:
    if not isinstance(output, str) or not output.strip():
        raise ValueError("output cannot be empty")
    if not isinstance(rubric, dict):
        raise ValueError("rubric must be an object")
    criteria = rubric.get("criteria")
    if not isinstance(criteria, list) or not criteria:
        raise ValueError("rubric.criteria must be a non-empty list")

    actual = terms(output)
    checks = []
    total_weight = 0.0
    weighted_score = 0.0
    for index, criterion in enumerate(criteria):
        if not isinstance(criterion, dict):
            raise ValueError("each criterion must be an object")
        description = str(criterion.get("description", "")).strip()
        required = criterion.get("required_terms", [])
        forbidden = criterion.get("forbidden_terms", [])
        weight = criterion.get("weight", 1.0)
        threshold = criterion.get("min_coverage", 1.0)
        if not isinstance(required, list) or not all(isinstance(x, str) and x.strip() for x in required):
            raise ValueError("required_terms must be a list of non-empty strings")
        if not isinstance(forbidden, list) or not all(isinstance(x, str) and x.strip() for x in forbidden):
            raise ValueError("forbidden_terms must be a list of non-empty strings")
        if not required:
            raise ValueError("each criterion needs at least one required term")
        if isinstance(weight, bool) or not isinstance(weight, (int, float)) or weight <= 0:
            raise ValueError("criterion weight must be positive")
        if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or not 0 <= threshold <= 1:
            raise ValueError("min_coverage must be between 0 and 1")

        required_set = set().union(*(terms(item) for item in required))
        forbidden_set = set().union(*(terms(item) for item in forbidden)) if forbidden else set()
        matched = sorted(required_set & actual)
        prohibited = sorted(forbidden_set & actual)
        coverage = round(len(matched) / max(1, len(required_set)), 3)
        passed = coverage >= threshold and not prohibited
        checks.append({
            "criterion_id": str(criterion.get("id", index + 1)),
            "description": description,
            "matched_terms": matched,
            "missing_terms": sorted(required_set - actual),
            "forbidden_matches": prohibited,
            "coverage": coverage,
            "weight": float(weight),
            "passed": passed,
        })
        total_weight += float(weight)
        weighted_score += coverage * float(weight)

    score = round(weighted_score / total_weight, 3)
    return {
        "evaluation_version": "1",
        "score": score,
        "score_percent": round(score * 100, 1),
        "passed": all(item["passed"] for item in checks),
        "criteria_count": len(checks),
        "criteria_passed": sum(item["passed"] for item in checks),
        "checks": checks,
        "limitations": [
            "Scores measure literal keyword coverage, not semantic understanding or factual correctness.",
            "A passing result does not prove truth, completeness, safety, or overall answer quality.",
            "Choose explicit, task-specific rubric terms and review important outputs with a person.",
        ],
    }
