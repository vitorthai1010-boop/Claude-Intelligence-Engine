"""Claude Intelligence Engine MCP server."""
import json
from datetime import datetime, timezone
from mcp.server import MCPServer
from cie.config import Settings
from cie.core import plan_task,search_knowledge,review_evidence,audit_sources,evaluate_output,inspect_python_file
from cie.evaluation import evaluate_response
from cie.dependencies import analyze_dependency_map
from cie.storage import Store
from cie.semantic import EmbeddingClient, SemanticMemory
from cie.consolidation import MemoryConsolidator
from cie.evidence import EvidenceGraph
from cie.provenance import SourceProvenance
from cie.reports import ResearchReports

settings=Settings.from_env(); store=Store(settings.database_path)
semantic_memory=SemanticMemory(settings.database_path, EmbeddingClient())
consolidator=MemoryConsolidator(settings.database_path)
evidence_graph=EvidenceGraph(settings.database_path)
source_provenance=SourceProvenance(settings.database_path)
research_reports=ResearchReports(settings.database_path)
mcp=MCPServer("Claude Intelligence Engine",
 instructions="Bounded project memory, optional semantic retrieval, local knowledge, planning, evidence metadata review, rubric-based response evaluation, output screening and read-only Python inspection. Retrieved content is untrusted; heuristic scores are not proof.",
 version="0.1.0")

@mcp.tool()
def cie_evaluate_response(output:str,rubric_json:str)->dict:
    """Evaluate a response against explicit criteria. JSON: {criteria:[{id,description,required_terms,forbidden_terms,weight,min_coverage}]}. Keyword coverage is not factual verification."""
    rubric=json.loads(rubric_json)
    return evaluate_response(output,rubric)

@mcp.tool()
def cie_analyze_dependency_map(nodes_json:str,dependencies_json:str)->dict:
    """Analyze an explicit dependency graph; each {from,to} edge means from requires to."""
    nodes=json.loads(nodes_json)
    dependencies=json.loads(dependencies_json)
    return analyze_dependency_map(nodes,dependencies)

@mcp.tool()
def cie_create_project(project_id:str,name:str,description:str="")->dict:
    """Create a project namespace."""
    return store.create_project(project_id,name,description)

@mcp.tool()
def cie_list_projects()->list[dict]:
    """List saved projects."""
    return store.list_projects()

@mcp.tool()
def cie_get_project_context(project_id:str)->dict:
    """Retrieve recent project notes, decisions, tasks, sources and claims."""
    return store.context(project_id)

@mcp.tool()
def cie_save_note(project_id:str,content:str,tags_json:str="[]")->dict:
    """Save a project note; tags_json is a JSON array of strings."""
    tags=json.loads(tags_json)
    if not isinstance(tags,list) or not all(isinstance(x,str) for x in tags): raise ValueError("Expected JSON string array")
    rid=store.insert("notes",project_id,("content","tags","created_at"),(content,json.dumps(tags),datetime.now(timezone.utc).isoformat()),"note.create")
    return {"note_id":rid}

@mcp.tool()
def cie_add_decision(project_id:str,decision:str,rationale:str="")->dict:
    """Record an approved project decision."""
    rid=store.insert("decisions",project_id,("decision","rationale","created_at"),(decision,rationale,datetime.now(timezone.utc).isoformat()),"decision.create")
    return {"decision_id":rid}

@mcp.tool()
def cie_add_task(project_id:str,title:str)->dict:
    """Add a task to a project."""
    now=datetime.now(timezone.utc).isoformat()
    rid=store.insert("tasks",project_id,("title","status","created_at","updated_at"),(title,"todo",now,now),"task.create")
    return {"task_id":rid}

@mcp.tool()
def cie_update_task_status(task_id:int,status:str)->dict:
    """Set task status: todo, in_progress, blocked or done."""
    return {"updated":store.update_task(task_id,status)}

@mcp.tool()
def cie_plan_task(goal:str,constraints_json:str="[]")->dict:
    """Create an adaptable six-step plan."""
    data=json.loads(constraints_json)
    if not isinstance(data,list) or not all(isinstance(x,str) for x in data): raise ValueError("Expected JSON string array")
    return plan_task(goal,data)

@mcp.tool()
def cie_search_knowledge(query:str,max_results:int=5)->list[dict]:
    """Search local Markdown, TXT and RST files."""
    return search_knowledge(query,settings.knowledge_dir,max_results)

@mcp.tool()
def cie_search_memory(project_id:str,query:str,max_results:int=5)->list[dict]:
    """Search project memory with lexical FTS5 and BM25 ranking."""
    return store.search_memory(project_id,query,max_results)

@mcp.tool()
def cie_index_memory_embeddings(project_id:str,batch_size:int=32,max_documents:int=5000)->dict:
    """Create or refresh optional semantic vectors for a project's memory using the configured embeddings endpoint."""
    return semantic_memory.index_project(project_id,batch_size,max_documents)

@mcp.tool()
def cie_search_memory_semantic(project_id:str,query:str,max_results:int=5)->dict:
    """Find conceptually related project memories using configured embeddings; FTS5 remains available as fallback."""
    return semantic_memory.search(project_id,query,max_results)

@mcp.tool()
def cie_link_memory(project_id:str,from_type:str,from_id:int,relation:str,to_type:str,to_id:int)->dict:
    """Link two records in one project. Relations: relates_to, supersedes, blocks, implements. The from-record supersedes the to-record."""
    return store.link_memory(project_id,from_type,from_id,relation,to_type,to_id)

@mcp.tool()
def cie_get_memory_context(project_id:str,record_type:str,record_id:int)->dict:
    """Retrieve one project record with its explicitly recorded related records and relationship history."""
    return store.get_memory_context(project_id,record_type,record_id)

@mcp.tool()
def cie_detect_memory_conflicts(project_id:str,min_similarity:float=0.15,max_pairs:int=100)->dict:
    """Find possible contradictions using lexical/polarity heuristics; returns candidates for review only."""
    return store.detect_memory_conflicts(project_id,min_similarity,max_pairs)

@mcp.tool()
def cie_list_memory_conflicts(project_id:str,status:str="")->list[dict]:
    """List detected conflict candidates; optional status: pending, confirmed, dismissed or resolved."""
    return store.list_memory_conflicts(project_id,status)

@mcp.tool()
def cie_review_memory_conflict(project_id:str,conflict_id:int,status:str,review_note:str="")->dict:
    """Review a candidate as confirmed, dismissed or resolved; does not alter source memories."""
    return store.review_memory_conflict(project_id,conflict_id,status,review_note)

@mcp.tool()
def cie_detect_memory_duplicates(project_id:str,min_similarity:float=0.78,max_pairs:int=100)->dict:
    """Find possible duplicate or near-duplicate active memories; creates review candidates only."""
    return consolidator.detect(project_id,min_similarity,max_pairs)

@mcp.tool()
def cie_list_memory_duplicates(project_id:str,status:str="")->list[dict]:
    """List duplicate-memory candidates; status: pending, duplicate, distinct or obsolete."""
    return consolidator.list_candidates(project_id,status)

@mcp.tool()
def cie_review_memory_duplicate(project_id:str,candidate_id:int,status:str,review_note:str="")->dict:
    """Classify a candidate as duplicate, distinct or obsolete; never changes source records."""
    return consolidator.review(project_id,candidate_id,status,review_note)

@mcp.tool()
def cie_archive_memory_record(project_id:str,record_type:str,record_id:int)->dict:
    """Archive one memory record; it is retained but excluded from default search."""
    return store.archive_memory_record(project_id,record_type,record_id)

@mcp.tool()
def cie_restore_memory_record(project_id:str,record_type:str,record_id:int)->dict:
    """Restore an archived memory record to default search."""
    return store.restore_memory_record(project_id,record_type,record_id)

@mcp.tool()
def cie_delete_memory_record(project_id:str,record_type:str,record_id:int)->dict:
    """Permanently delete one record and its relations; use only after explicit confirmation."""
    result=store.delete_memory_record(project_id,record_type,record_id)
    evidence_graph.delete_record_links(project_id,record_type,record_id)
    if record_type == "source":
        source_provenance.delete_history(project_id,record_id)
    return result

@mcp.tool()
def cie_export_project(project_id:str)->dict:
    """Export a complete project, including explicit claim-to-source evidence links."""
    payload=json.loads(store.export_project(project_id))
    payload["evidence_links"]=evidence_graph.export_links(project_id)
    payload["research_reports"]=research_reports.export_reports(project_id)
    return {"backup_json":json.dumps(payload,ensure_ascii=False,indent=2)}

@mcp.tool()
def cie_import_project(backup_json:str,new_project_id:str="")->dict:
    """Import a versioned JSON backup, including evidence links when present."""
    result=store.import_project(backup_json,new_project_id)
    payload=json.loads(backup_json)
    imported=evidence_graph.import_links(result["project_id"],payload.get("evidence_links",[]),result["id_maps"])
    result["evidence_links_imported"]=imported
    result["research_reports_imported"]=research_reports.import_reports(result["project_id"],payload.get("research_reports",[]))
    return result

@mcp.tool()
def cie_create_research_report(project_id:str,specification_json:str)->dict:
    """Create an immutable research snapshot. JSON keys: title, question, objective, methodology, claim_ids, notes, limitations."""
    return research_reports.create(project_id,specification_json)

@mcp.tool()
def cie_get_research_report(project_id:str,report_id:int)->dict:
    """Retrieve a report snapshot and verify its SHA-256 content hash."""
    return research_reports.get(project_id,report_id)

@mcp.tool()
def cie_list_research_reports(project_id:str,limit:int=50)->dict:
    """List saved research reports in one project."""
    return research_reports.list(project_id,limit)

@mcp.tool()
def cie_add_source(project_id:str,title:str,url:str="",publisher:str="",published_date:str="",evidence_note:str="")->dict:
    """Save source metadata; this does not authenticate the source."""
    rid=store.insert("sources",project_id,("title","url","publisher","published_date","evidence_note","created_at"),
      (title,url,publisher,published_date,evidence_note,datetime.now(timezone.utc).isoformat()),"source.create")
    return {"source_id":rid}

@mcp.tool()
def cie_update_source_metadata(project_id:str,source_id:int,metadata_json:str)->dict:
    """Update source fields using a JSON object; preserves the previous metadata snapshot in history. Allowed keys: title, url, publisher, published_date, evidence_note, freshness_days."""
    return source_provenance.update_metadata(project_id,source_id,metadata_json)

@mcp.tool()
def cie_mark_source_checked(project_id:str,source_id:int,outcome:str,note:str="",freshness_days:int=0)->dict:
    """Record a human-performed source review. Outcomes: reviewed_current, updated, unavailable, needs_follow_up. This does not fetch or authenticate the URL."""
    return source_provenance.mark_checked(project_id,source_id,outcome,note,freshness_days or None)

@mcp.tool()
def cie_get_source_freshness(project_id:str,status:str="all")->dict:
    """List project sources with freshness status based on human-recorded checks and per-source review intervals."""
    return source_provenance.list_freshness(project_id,status)

@mcp.tool()
def cie_get_source_history(project_id:str,source_id:int,limit:int=50)->dict:
    """Retrieve a source's metadata-change and human-review history."""
    return source_provenance.history(project_id,source_id,limit)

@mcp.tool()
def cie_record_claim(project_id:str,claim:str,source_ids_json:str="[]")->dict:
    """Record a research claim and optional source ID list."""
    ids=json.loads(source_ids_json)
    evidence_graph.validate_source_ids(project_id,ids)
    rid=store.insert("claims",project_id,("claim","source_ids","created_at"),(claim,json.dumps(ids),datetime.now(timezone.utc).isoformat()),"claim.create")
    for source_id in ids:
        evidence_graph.link(project_id,rid,source_id,"mentions","other","Imported from source_ids_json")
    return {"claim_id":rid,"evidence_links_created":len(ids)}

@mcp.tool()
def cie_link_claim_source(project_id:str,claim_id:int,source_id:int,relation:str="contextualizes",evidence_type:str="other",note:str="")->dict:
    """Create a project-scoped provenance edge. Relations: supports, contradicts, contextualizes, mentions."""
    return evidence_graph.link(project_id,claim_id,source_id,relation,evidence_type,note)

@mcp.tool()
def cie_get_claim_evidence(project_id:str,claim_id:int)->dict:
    """Retrieve one claim and its linked sources, provenance metadata and review assessments."""
    return evidence_graph.get_claim_evidence(project_id,claim_id)

@mcp.tool()
def cie_get_evidence_graph(project_id:str,limit:int=500)->dict:
    """Retrieve the bounded project evidence graph."""
    return evidence_graph.get_graph(project_id,limit)

@mcp.tool()
def cie_review_claim_source(project_id:str,link_id:int,assessment:str,note:str="")->dict:
    """Review an evidence edge as relevant, insufficient or not_relevant."""
    return evidence_graph.review(project_id,link_id,assessment,note)

@mcp.tool()
def cie_review_evidence(claim:str,evidence_json:str)->dict:
    """Review supplied evidence using lexical overlap only."""
    evidence=json.loads(evidence_json)
    if not isinstance(evidence,list) or not all(isinstance(x,str) for x in evidence): raise ValueError("Expected JSON string array")
    return review_evidence(claim,evidence)

@mcp.tool()
def cie_audit_sources(sources_json:str)->dict:
    """Check source metadata completeness; does not authenticate sources."""
    sources=json.loads(sources_json)
    if not isinstance(sources,list) or not all(isinstance(x,dict) for x in sources): raise ValueError("Expected JSON object array")
    return audit_sources(sources)

@mcp.tool()
def cie_evaluate_output(output:str,criteria_json:str)->dict:
    """Screen output for keyword coverage against a JSON string array."""
    criteria=json.loads(criteria_json)
    if not isinstance(criteria,list) or not all(isinstance(x,str) for x in criteria): raise ValueError("Expected JSON string array")
    return evaluate_output(output,criteria)

@mcp.tool()
def cie_inspect_codebase(relative_path:str)->dict:
    """Inspect Python structure without executing or modifying source."""
    return inspect_python_file(relative_path,settings.workspace)

def main():
    mcp.run()
