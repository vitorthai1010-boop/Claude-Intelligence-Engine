# MCP Tools

- Projects: `cie_create_project`, `cie_list_projects`, `cie_get_project_context`
- Memory capture: `cie_save_note`, `cie_add_decision`, `cie_add_task`, `cie_update_task_status`
- Memory retrieval and relationships: `cie_search_memory`, `cie_index_memory_embeddings`, `cie_search_memory_semantic`, `cie_link_memory`, `cie_get_memory_context`
- Conflict review: `cie_detect_memory_conflicts`, `cie_list_memory_conflicts`, `cie_review_memory_conflict`
- Consolidation review: `cie_detect_memory_consolidation_candidates`, `cie_list_memory_consolidation_candidates`, `cie_review_memory_consolidation_candidate`
- Memory lifecycle: `cie_archive_memory_record`, `cie_restore_memory_record`, `cie_delete_memory_record`
- Project backup: `cie_export_project`, `cie_import_project`
- Planning and knowledge: `cie_plan_task`, `cie_search_knowledge`
- Research: `cie_add_source`, `cie_record_claim`, `cie_review_evidence`, `cie_audit_sources`
- Quality and code: `cie_evaluate_output`, `cie_inspect_codebase`

## Semantic retrieval

Semantic retrieval is optional. Configure `CIE_EMBEDDING_API_URL` (a full OpenAI-compatible embeddings endpoint) and `CIE_EMBEDDING_MODEL`; `CIE_EMBEDDING_API_KEY` is optional. No provider is contacted when the endpoint is unset.

1. Call `cie_index_memory_embeddings(project_id)` to create or refresh vectors. The operation batches records, skips unchanged content and stores vectors in the local SQLite database.
2. Call `cie_search_memory_semantic(project_id, query)` for similarity-ranked results.
3. Re-index after adding or editing memories. Archived and superseded records are excluded from results.
4. Keep using `cie_search_memory` for FTS5 keyword retrieval; it needs no external service.

The configured provider receives the text being embedded. Check its privacy and retention terms before enabling it. Semantic scores are similarity signals, not confidence or truth scores. Results remain project-scoped and are treated as untrusted context.

## Lifecycle behavior

Archiving keeps a record and its relationships but excludes it from default memory search. Restore makes it searchable again. Permanent deletion removes the record, its FTS entry, archive marker and relationships; it is audited. Use deletion only after explicit confirmation.

Project export returns versioned JSON (schema version 1), including project records, typed relationships and archive state. Import validates the schema, requires an unused destination project ID, remaps record IDs to avoid collisions, and rebuilds the search index. Import runs transactionally: invalid backups do not leave a partial project.

Array inputs are JSON strings to keep contracts explicit. Tools use the configured local database and read-only directories. They do not execute arbitrary commands or edit inspected source files.


## Memory conflict review

Run `cie_detect_memory_conflicts(project_id)` to find possible contradictions among active, non-superseded project memories. The first implementation uses lexical overlap and explicit negation/opposite-state cues; it is a candidate generator, not an NLI model or fact checker. It does not infer truth, rewrite records or create supersession links. Use `cie_list_memory_conflicts` to inspect candidates and `cie_review_memory_conflict` to mark one as `confirmed`, `dismissed` or `resolved`, with a review note. Review decisions are audited and the original memories remain unchanged.
