# MCP Tools

- Projects: `cie_create_project`, `cie_list_projects`, `cie_get_project_context`
- Memory capture: `cie_save_note`, `cie_add_decision`, `cie_add_task`, `cie_update_task_status`
- Memory retrieval and relationships: `cie_search_memory`, `cie_link_memory`, `cie_get_memory_context`
- Memory lifecycle: `cie_archive_memory_record`, `cie_restore_memory_record`, `cie_delete_memory_record`
- Project backup: `cie_export_project`, `cie_import_project`
- Planning and knowledge: `cie_plan_task`, `cie_search_knowledge`
- Research: `cie_add_source`, `cie_record_claim`, `cie_review_evidence`, `cie_audit_sources`
- Quality and code: `cie_evaluate_output`, `cie_inspect_codebase`

## Lifecycle behavior

Archiving keeps a record and its relationships but excludes it from default memory search. Restore makes it searchable again. Permanent deletion removes the record, its FTS entry, archive marker and relationships; it is audited. Use deletion only after explicit confirmation.

Project export returns versioned JSON (schema version 1), including project records, typed relationships and archive state. Import validates the schema, requires an unused destination project ID, remaps record IDs to avoid collisions, and rebuilds the search index. Import runs transactionally: invalid backups do not leave a partial project.

Array inputs are JSON strings to keep contracts explicit. Tools use the configured local database and read-only directories. They do not browse the internet, execute arbitrary commands or edit inspected source files.
