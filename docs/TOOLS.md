# MCP Tools

- Projects: `cie_create_project`, `cie_list_projects`, `cie_get_project_context`
- Memory capture: `cie_save_note`, `cie_add_decision`, `cie_add_task`, `cie_update_task_status`
- Memory retrieval and relationships: `cie_search_memory`, `cie_index_memory_embeddings`, `cie_search_memory_semantic`, `cie_link_memory`, `cie_get_memory_context`
- Conflict review: `cie_detect_memory_conflicts`, `cie_list_memory_conflicts`, `cie_review_memory_conflict`
- Memory consolidation: `cie_detect_memory_duplicates`, `cie_list_memory_duplicates`, `cie_review_memory_duplicate`
- Memory lifecycle: `cie_archive_memory_record`, `cie_restore_memory_record`, `cie_delete_memory_record`
- Project backup: `cie_export_project`, `cie_import_project`
- Planning and knowledge: `cie_plan_task`, `cie_search_knowledge`
- Research: `cie_add_source`, `cie_record_claim`, `cie_link_claim_source`, `cie_get_claim_evidence`, `cie_get_evidence_graph`, `cie_review_claim_source`, `cie_review_evidence`, `cie_audit_sources`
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


## Memory consolidation

Run `cie_detect_memory_duplicates(project_id)` to compare active, non-archived and non-superseded records using token Jaccard similarity. The default threshold is 0.78; up to 500 recent documents are considered and up to 500 candidate pairs can be returned. This is lexical near-duplicate detection, not semantic equivalence or truth verification.

Use `cie_list_memory_duplicates` to inspect candidates and `cie_review_memory_duplicate` to classify each as `duplicate`, `distinct` or `obsolete`, optionally recording a note. Review only records the human decision. It never merges, edits, archives, supersedes or deletes source records. Apply any follow-up manually with the existing relationship and archive tools after checking the original context.


## Evidence graph

Use `cie_add_source` and `cie_record_claim` to capture source and claim records. `cie_record_claim` can attach existing same-project source IDs as legacy `mentions` links. Use `cie_link_claim_source` to create explicit edges: `supports`, `contradicts`, `contextualizes` or `mentions`, with evidence type `primary`, `secondary`, `dataset`, `documentation` or `other`.

Retrieve one claim's provenance with `cie_get_claim_evidence`, or the bounded project graph with `cie_get_evidence_graph`. Review each edge as `relevant`, `insufficient` or `not_relevant` using `cie_review_claim_source`. Assessments and links are audited. They record provenance and human judgment; they do not authenticate sources or prove claims. Project backups include evidence links and imports remap their record IDs.
\n\n## Source provenance and freshness\n\nUse `cie_update_source_metadata(project_id, source_id, metadata_json)` to update only supplied fields. Allowed keys are `title`, `url`, `publisher`, `published_date`, `evidence_note` and `freshness_days` (1–3650). Each update stores before/after snapshots in source history.\n\nUse `cie_mark_source_checked` after a person has actually reviewed a source. Outcomes are `reviewed_current`, `updated`, `unavailable` and `needs_follow_up`; the optional review interval defaults to the source's existing interval (90 days for new sources). `cie_get_source_freshness` classifies sources as `fresh`, `stale`, `never_checked` or `invalid_check_date`, optionally filtered by status. `cie_get_source_history` returns metadata and review history. All operations are project-scoped and audited.\n\nFreshness is a reminder based on the timestamp recorded by a human and the configured interval. CIE does not automatically fetch URLs, detect live page changes, validate publication dates or authenticate publishers. A `fresh` status means recently reviewed according to the configured policy, not that the source is true or still online.\n

## Reproducible research reports

Use `cie_create_research_report(project_id, specification_json)` to capture a frozen report. The JSON object accepts `title` and `question` (required), plus `objective`, `methodology`, `claim_ids`, `notes` and `limitations`. Each selected claim is captured with its linked source metadata, evidence relation/type, human assessment, review notes and source freshness status at capture time.

The result includes a JSON snapshot, a generated Markdown rendering and a SHA-256 hash of the canonical snapshot. Use `cie_get_research_report` to retrieve the stored snapshot and check `integrity_ok`; use `cie_list_research_reports` to list reports. Reports are immutable snapshots: changes to live claims or sources do not silently rewrite an existing report. Create a new report to capture a later state.

Project export/import includes report snapshots and validates their hashes. Imported reports preserve their original captured content and source/claim IDs as historical references; they are not silently relinked to the destination project's new record IDs.

The report is a traceable record, not an automated research conclusion. CIE does not infer truth, confidence scores or completeness. Freshness is the recorded human-review status at capture time, not automatic URL verification.
