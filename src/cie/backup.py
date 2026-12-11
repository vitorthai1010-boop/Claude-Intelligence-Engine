"""Coordinated project backup import with compensating rollback across subsystems."""
import json


def import_project_bundle(store, evidence_graph, research_reports, backup_json, new_project_id=""):
    """Import all backup subsystems or remove the newly created project on failure.

    Each subsystem owns its SQLite connection, so this uses a compensating rollback:
    deleting the newly created project cascades through project-scoped tables.
    """
    result = store.import_project(backup_json, new_project_id)
    project_id = result["project_id"]
    try:
        payload = json.loads(backup_json)
        imported = evidence_graph.import_links(
            project_id, payload.get("evidence_links", []), result["id_maps"]
        )
        result["evidence_links_imported"] = imported
        result["research_reports_imported"] = research_reports.import_reports(
            project_id, payload.get("research_reports", [])
        )
        return result
    except Exception:
        store.delete_project(project_id)
        raise
