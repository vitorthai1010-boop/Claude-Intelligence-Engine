import pytest
from cie.evaluation import evaluate_response

def test_weighted_rubric_passes_and_is_deterministic():
    rubric = {"criteria": [
        {"id": "facts", "required_terms": ["solar", "energy"], "weight": 2, "min_coverage": 1},
        {"id": "format", "required_terms": ["summary"], "weight": 1},
    ]}
    first = evaluate_response("A summary of solar energy.", rubric)
    second = evaluate_response("A summary of solar energy.", rubric)
    assert first == second
    assert first["passed"] is True
    assert first["score_percent"] == 100.0

def test_forbidden_terms_fail_criterion():
    result = evaluate_response("This is guaranteed and proven.", {"criteria": [
        {"required_terms": ["guaranteed"], "forbidden_terms": ["proven"]}
    ]})
    assert result["passed"] is False
    assert result["checks"][0]["forbidden_matches"] == ["proven"]

def test_missing_terms_reduce_score_and_fail():
    result = evaluate_response("A short answer.", {"criteria": [
        {"required_terms": ["source", "evidence"], "min_coverage": 0.5}
    ]})
    assert result["score"] == 0
    assert result["passed"] is False

@pytest.mark.parametrize("rubric", [
    {}, {"criteria": []}, {"criteria": [{"required_terms": []}]},
    {"criteria": [{"required_terms": ["x"], "weight": 0}]},
    {"criteria": [{"required_terms": ["x"], "min_coverage": 2}]},
])
def test_invalid_rubrics_are_rejected(rubric):
    with pytest.raises(ValueError):
        evaluate_response("some output", rubric)

def test_empty_output_is_rejected():
    with pytest.raises(ValueError):
        evaluate_response(" ", {"criteria": [{"required_terms": ["x"]}]})
