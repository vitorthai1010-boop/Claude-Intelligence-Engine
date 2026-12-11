# MCP Tools

- `cie_create_project`, `cie_list_projects`, `cie_get_project_context`
- `cie_save_note`, `cie_add_decision`
- `cie_add_task`, `cie_update_task_status`
- `cie_plan_task`, `cie_search_knowledge`, `cie_search_memory`, `cie_link_memory`, `cie_get_memory_context`
- `cie_add_source`, `cie_record_claim`, `cie_review_evidence`, `cie_audit_sources`
- `cie_evaluate_output`, `cie_inspect_codebase`

Array inputs are JSON strings to keep contracts explicit. Tools use the configured local database and read-only directories. They do not browse the internet, execute arbitrary commands or edit inspected source files.
