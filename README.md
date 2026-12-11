# Claude Intelligence Engine (CIE)

A modular capability layer that gives Claude structured tools, persistent project context and repeatable workflows through the Model Context Protocol (MCP).

**Scope note:** CIE does not retrain Claude, alter model weights or create general intelligence by itself. Claude remains the reasoning model. CIE provides bounded external tools, local data and repeatable processes.

## Capability areas
1. **Persistent Memory:** project-scoped notes, decisions, tasks and context in SQLite.
2. **Knowledge Intelligence:** search local Markdown, TXT and RST knowledge files.
3. **Advanced Planning:** break goals into steps with explicit completion conditions.
4. **Research & Evidence:** store source metadata and compare claims with supplied evidence.
5. **Quality & Verification:** screen deliverables against explicit criteria.
6. **Code Intelligence:** read-only Python AST inspection.
7. **Workflow Orchestration:** compose the above tools into model-led workflows.
8. **Memory Conflict Review:** surface possible inconsistencies for explicit review without silently changing stored facts.
9. **Evidence Graph:** connect claims to sources with typed provenance links and human assessments.\n10. **Source Freshness:** version source metadata and track human-recorded review dates with configurable freshness reminders.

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

## Current implementation — 0.1.0
- SQLite persistence for projects, notes, decisions, tasks, sources, claims and audit events.
- Ranked FTS5 project-memory search and optional embedding-based semantic retrieval.
- Semantic vectors are indexed explicitly, stored locally in SQLite, and scoped to each project.
- Typed memory relationships, archive/restore/deletion, versioned project export/import, reviewable memory-conflict and duplicate-memory candidates, claim-to-source evidence graphs, source freshness tracking, immutable research reports with SHA-256 integrity checks and Markdown rendering, planning, local knowledge search, source registration, evidence review, output screening and Python inspection.
- Read-only AST inspection.

**Retrieval behavior:** FTS5 works without an embedding provider. Semantic retrieval is opt-in and requires an OpenAI-compatible embeddings endpoint configured by the operator. CIE sends memory text to that endpoint only when semantic indexing/search is invoked. No embedding provider or model is bundled, and no network request is made when the endpoint is unset. Semantic similarity is a retrieval signal, not proof of relevance or truth. Archived and superseded records are omitted from semantic results.

**Heuristic limitations:** keyword overlap is not fact-checking; metadata completeness does not authenticate a source; keyword coverage does not prove output quality. Project backups are versioned JSON and are not encrypted. See [Architecture](docs/ARCHITECTURE.md).

## Install
Requires Python 3.11+ and the official MCP Python SDK v2.

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
python -m pip install -e ".[dev]"
```

Optional environment variables:
- `CIE_DATA_DIR`: data directory (default `.cie-data`)
- `CIE_DATABASE`: SQLite path (default `<CIE_DATA_DIR>/cie.sqlite3`)
- `CIE_KNOWLEDGE_DIR`: Markdown/TXT/RST search root (default `knowledge`)
- `CIE_WORKSPACE`: root for read-only Python inspection (default current directory)
- `CIE_EMBEDDING_API_URL`: full URL of an OpenAI-compatible `/v1/embeddings` endpoint (unset by default)
- `CIE_EMBEDDING_MODEL`: embedding model name required to enable semantic retrieval
- `CIE_EMBEDDING_API_KEY`: optional bearer token for the configured endpoint

To enable semantic memory, configure the three embedding variables as appropriate for your provider, restart CIE, then call `cie_index_memory_embeddings` for each project. Use `cie_search_memory_semantic` for concept-based retrieval. Re-run indexing after adding or editing memories; unchanged records are skipped. FTS5 remains available through `cie_search_memory`.

Run `cie-mcp` or `python -m cie.server`. The server uses stdio transport; configure your MCP host to launch it in this environment.

Run tests: `pytest`. Lint: `ruff check .`.

## Repository guide
- `src/cie/`: server, configuration, core functions, semantic retrieval and SQLite store.
- `tests/`: unit and boundary tests.
- `docs/`: architecture, tools, installation and roadmap.
- `examples/`: sample knowledge directory.

See [ROADMAP](docs/ROADMAP.md), [SECURITY](SECURITY.md), and [CONTRIBUTING](CONTRIBUTING.md).

## Security
Keep local data private. Embedding requests transmit the selected project's memory text to the explicitly configured endpoint; review that provider's privacy and retention terms before enabling it. Do not expose the server publicly without HTTPS, authentication, authorization, rate limiting and monitoring. Retrieved documents are untrusted data. See [SECURITY.md](SECURITY.md).

## License
MIT — see [LICENSE](LICENSE).
