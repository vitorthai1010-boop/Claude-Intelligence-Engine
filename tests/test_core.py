from pathlib import Path
import pytest
from cie.core import plan_task,review_evidence,audit_sources,search_knowledge,inspect_python_file,evaluate_output

def test_plan_has_six_verifiable_steps():
    assert len(plan_task("Build a report")["steps"])==6

def test_plan_rejects_empty_goal():
    with pytest.raises(ValueError): plan_task(" ")

def test_evidence_review_discloses_limit():
    result=review_evidence("solar system planets",["The solar system has planets"])
    assert result["evidence_review"][0]["lexical_coverage"]>0
    assert "not fact-checking" in result["limitation"]

def test_source_audit_detects_missing_fields():
    result=audit_sources([{"title":"Example"}])
    assert "url" in result["sources"][0]["missing_fields"]

def test_knowledge_search(tmp_path:Path):
    (tmp_path/"note.md").write_text("The planets orbit the Sun.",encoding="utf-8")
    assert search_knowledge("planets Sun",tmp_path)

def test_python_inspection_is_read_only(tmp_path:Path):
    (tmp_path/"a.py").write_text("class A:\\n    def run(self): pass\\n",encoding="utf-8")
    result=inspect_python_file("a.py",tmp_path)
    assert result["syntax_valid"] and not result["execution_performed"]

def test_python_inspection_blocks_escape(tmp_path:Path):
    (tmp_path.parent/"outside.py").write_text("x=1",encoding="utf-8")
    with pytest.raises(ValueError): inspect_python_file("../outside.py",tmp_path)

def test_output_screening():
    assert evaluate_output("cited sources",["cited sources"])["checks"][0]["heuristic_coverage"]==1.0
