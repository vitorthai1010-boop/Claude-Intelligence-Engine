# MCP Tools

- Projects: `cie_create_project`, `cie_list_projects`, `cie_get_project_context`
- Memory capture: `cie_save_note`, `cie_add_decision`, `cie_add_task`, `cie_update_task_status`
- Memory retrieval and relationships: `cie_search_memory`, `cie_index_memory_embeddings`, `cie_search_memory_semantic`, `cie_link_memory`, `cie_get_memory_context`
- Conflict review: `cie_detect_memory_conflicts`, `cie_list_memory_conflicts`, `cie_review_memory_conflict`
- Memory consolidation: `cie_detect_memory_duplicates`, `cie_list_memory_duplicates`, `cie_review_memory_duplicate`
- Memory lifecycle: `cie_archive_memory_record`, `cie_restore_memory_record`, `cie_delete_memory_record`
- Project backup: `cie_export_project`, `cie_import_project`
- Planning and knowledge: `cie_plan_task`, `cie_search_knowledge`
- Research: `cie_add_source`, `cie_record_claim`, `cie_link_claim_source`, `cie_get_claim_evidence`, `cie_get_evidence_graph`, `cie_review_claim_source`, `cie_review_evidence`, `cie_audit_sources`, `cie_create_research_report`, `cie_get_research_report`, `cie_list_research_reports`
- Quality and code: `cie_evaluate_output`, `cie_evaluate_response`, `cie_inspect_codebase`, `cie_analyze_dependency_map`

## Deterministic response evaluation

Use `cie_evaluate_response(output, rubric_json)` to score an answer against an explicit JSON rubric. Example:

```json
{
  "criteria": [
    {"id":"evidence","description":"Covers required evidence fields","required_terms":["source","evidence","date"],"forbidden_terms":["guaranteed"],"weight":2,"min_coverage":0.8},
    {"id":"format","description":"Includes a summary","required_terms":["summary"],"weight":1,"min_coverage":1}
  ]
}
```

Each criterion reports matched/missing terms, forbidden matches, coverage, weight and pass/fail. The overall score is a weighted average. The same input produces the same result; no model call or network request is made. This is a transparent lexical benchmark, not semantic evaluation, fact-checking, safety certification or proof of answer quality. Rubrics must be task-specific and important outputs still need human review.

## Existing capabilities

Semantic retrieval is opt-in and uses an explicitly configured OpenAI-compatible embeddings endpoint. FTS5 remains available without external services. Memory conflicts and duplicates are review candidates only. The evidence graph records claim/source links and human assessments. Source freshness reflects human-recorded checks, not automatic URL verification. Research reports are immutable snapshots with SHA-256 integrity checks.

## Project dependency maps

Use `cie_analyze_dependency_map(nodes_json, dependencies_json)` with arrays of node objects (`id`, optional `label`) and dependency objects (`from`, `to`). Each edge means the `from` node requires the `to` node. The tool returns prerequisite-first topological order when acyclic, cycle-affected nodes, direct relationships and transitive downstream impact. Duplicate edges are ignored. This analyzes only the supplied graph; it does not scan a repository or infer dependencies.
