# Claude Intelligence Engine (CIE)

A modular capability layer that gives Claude structured tools, persistent project context and repeatable workflows through the Model Context Protocol (MCP).

**Scope note:** CIE does not retrain Claude, alter model weights or create general intelligence by itself. Claude remains the reasoning model. CIE provides bounded external tools, local data and repeatable processes.

## Capability areas
1. **Persistent Memory:** project-scoped notes, decisions, tasks and context in SQLite.
2. **Knowledge Intelligence:** search local Markdown, TXT and RST knowledge files.
3. **Advanced Planning:** break goals into steps with explicit completion conditions.
4. **Research & Evidence:** store source metadata and compare claims with supplied evidence.
5. **Quality & Verification:** screen deliverables and score them against explicit, weighted rubrics.
6. **Code Intelligence:** read-only Python AST inspection and explicit project dependency graph analysis.
7. **Workflow Orchestration:** compose tools into model-led workflows.
8. **Memory Governance:** review conflicts and duplicates without silently changing stored facts.
9. **Evidence Provenance:** connect claims to sources and track human-recorded freshness.
10. **Reproducible Research:** immutable report snapshots with integrity hashes.

## Architecture
```text
Claude / MCP-compatible host
          |
       MCP v2
          |
     CIE Server
          |
 Memory | Semantic Retrieval | Knowledge
 Planning | Research | Evaluation | Code inspection
          |
 SQLite + approved local directories
```

Claude decides when to call tools and interprets their results. CIE does not run arbitrary commands or edit inspected source files.

## Current implementation
- SQLite project memory, ranked FTS5 search and optional embedding-based semantic retrieval.
- Typed memory relationships, archive/restore/deletion and versioned project backups.
- Reviewable conflict and duplicate candidates; claim-to-source evidence graphs; source provenance and human-recorded freshness.
- Immutable research reports with SHA-256 integrity checks and Markdown rendering.
- Deterministic response evaluation with weighted criteria, required/forbidden terms, per-criterion coverage and repeatable scores.
- Planning, local knowledge search, evidence review, output screening, read-only Python inspection and explicit dependency graph analysis with cycle and downstream-impact reporting.

**Evaluation limitation:** rubric scores measure literal keyword coverage, not semantic understanding, factual correctness, safety or overall answer quality. A passing result is not proof. Use explicit task-specific criteria and human review for important outputs.

**Retrieval behavior:** FTS5 works without an embedding provider. Semantic retrieval is opt-in and requires an OpenAI-compatible embeddings endpoint configured by the operator. No embedding provider or model is bundled, and no network request is made when the endpoint is unset.

## Install
Requires Python 3.11+ and the official MCP Python SDK v2.

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
python -m pip install -e ".[dev]"
```

Run `cie-mcp` or `python -m cie.server`. The server uses stdio transport; configure an MCP host to launch it in this environment.

Run tests: `pytest`. Lint: `ruff check .`.

See [ROADMAP](docs/ROADMAP.md), [MCP tools](docs/TOOLS.md), [SECURITY](SECURITY.md), and [CONTRIBUTING](CONTRIBUTING.md).

## Security
Keep local data private. Embedding requests transmit selected project memory text only when explicitly invoked against a configured endpoint. Do not expose the server publicly without HTTPS, authentication, authorization, rate limiting and monitoring. Retrieved documents are untrusted data. Project backups are versioned JSON and are not encrypted.

## License
MIT — see [LICENSE](LICENSE).
