"""Deterministic core capabilities; heuristics are not truth detectors."""
import ast
import re
from pathlib import Path

STOP = set("a an the and or but if then of to in on for with by from is are was were be been this that these those de da do das dos e ou mas se em no na nos nas para com por um uma é são foi ser como".split())

def terms(text):
    return {w.lower() for w in re.findall(r"\\w+", text) if len(w) > 2 and w.lower() not in STOP}

def plan_task(goal, constraints=None):
    if not goal.strip():
        raise ValueError("goal cannot be empty")
    stages = [("Clarify outcome","Scope and success criteria are explicit."),
      ("Gather context","Inputs, sources and dependencies are listed."),
      ("Design approach","An actionable sequence is defined."),
      ("Execute and track","Tasks have statuses and recorded results."),
      ("Verify","The result is checked against constraints."),
      ("Deliver and record","Output and important decisions are documented.")]
    return {"goal":goal.strip(),"constraints":constraints or [],
      "steps":[{"id":i,"name":n,"done_when":d} for i,(n,d) in enumerate(stages,1)],
      "note":"Adapt this scaffold to the task; it does not execute the plan."}

def review_evidence(claim, evidence):
    wanted=terms(claim); rows=[]
    for item in evidence:
        shared=sorted(wanted & terms(item))
        rows.append({"evidence":item,"shared_terms":shared,
                     "lexical_coverage":round(len(shared)/max(1,len(wanted)),3)})
    rows.sort(key=lambda x:x["lexical_coverage"],reverse=True)
    return {"claim":claim,"evidence_review":rows,
      "limitation":"Word overlap is not fact-checking and proves neither reliability nor truth."}

def audit_sources(sources):
    fields=("title","url","publisher","published_date","evidence_note"); rows=[]
    for i,source in enumerate(sources):
        missing=[f for f in fields if not str(source.get(f,"")).strip()]
        rows.append({"index":i,"missing_fields":missing,"complete":not missing})
    return {"sources":rows,"complete_count":sum(r["complete"] for r in rows),"total":len(rows),
      "limitation":"Metadata completeness only; source authenticity is not verified."}

def search_knowledge(query, knowledge_dir, max_results=5):
    root=Path(knowledge_dir).resolve()
    if not query.strip() or not root.exists(): return []
    wanted=terms(query); matches=[]
    for path in root.rglob("*"):
        if path.suffix.lower() not in {".md",".txt",".rst"} or path.is_symlink(): continue
        target=path.resolve()
        if not target.is_relative_to(root) or not target.is_file(): continue
        try: lines=target.read_text(encoding="utf-8",errors="replace").splitlines()
        except OSError: continue
        for number,line in enumerate(lines,1):
            shared=wanted & terms(line)
            if shared: matches.append({"file":str(target.relative_to(root)),"line":number,
              "score":round(len(shared)/max(1,len(wanted)),3),"excerpt":line[:500]})
    matches.sort(key=lambda x:(-x["score"],x["file"],x["line"]))
    return matches[:max(1,min(max_results,20))]

def inspect_python_file(relative_path, workspace):
    root=Path(workspace).resolve(); target=(root/relative_path).resolve()
    if not target.is_relative_to(root): raise ValueError("Path is outside configured workspace")
    if target.suffix!=".py" or not target.is_file(): raise ValueError("Expected an existing .py file")
    source=target.read_text(encoding="utf-8"); tree=ast.parse(source,filename=str(target))
    funcs=[]; classes=[]; imports=[]
    for node in ast.walk(tree):
        if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)): funcs.append({"name":node.name,"line":node.lineno})
        elif isinstance(node,ast.ClassDef): classes.append({"name":node.name,"line":node.lineno})
        elif isinstance(node,(ast.Import,ast.ImportFrom)): imports.append(ast.get_source_segment(source,node) or "")
    return {"file":str(target.relative_to(root)),"lines":len(source.splitlines()),
      "functions":funcs,"classes":classes,"imports":sorted(set(imports)),
      "syntax_valid":True,"execution_performed":False}

def evaluate_output(output, criteria):
    actual=terms(output); checks=[]
    for criterion in criteria:
        expected=terms(criterion); found=sorted(expected & actual)
        checks.append({"criterion":criterion,"matched_terms":found,
          "heuristic_coverage":round(len(found)/max(1,len(expected)),3)})
    return {"checks":checks,"criteria_count":len(checks),
      "limitation":"Keyword coverage is a screening aid, not a correctness or quality judgment."}
