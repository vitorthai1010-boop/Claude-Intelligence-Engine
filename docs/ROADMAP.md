# Roadmap

## 0.1.0 — Foundation
- [x] Modular package and official MCP SDK v2 server
- [x] SQLite project memory and audit events
- [x] Lexical local knowledge retrieval
- [x] Structured planning
- [x] Source metadata and claim records
- [x] Heuristic evidence review and output screening
- [x] Read-only Python AST inspection
- [x] Unit and path-boundary tests

## 0.2.0 — Retrieval and memory
- [x] FTS5 indexing and ranking
- [x] Typed memory relationships and contextual retrieval
- [x] Memory archive, restore and controlled deletion
- [x] Project export/import with schema versioning
- [x] Optional semantic retrieval (explicit embeddings provider, SQLite vector storage and cosine ranking)

## 0.3.0 — Research quality
- [x] Evidence graph and project-scoped source-to-claim relationships (typed links, human review, backup/import support)
- [x] Reviewable contradiction candidate detection (lexical overlap + polarity cues; no automatic fact claims)
- [x] Reviewable duplicate/near-duplicate memory candidates (token similarity; no automatic merges or deletion)
- [x] Provenance and freshness metadata (source version history, human check timestamps, configurable freshness reminders)
- [x] Reproducible research reports (immutable claim/source snapshots, SHA-256 integrity checks, Markdown rendering and backup/import support)

## 0.4.0 — Engineering intelligence
- [ ] Project-level dependency maps
- [ ] Additional parsers, including Luau
- [ ] Test-result ingestion
- [ ] Structured code review checklists

## 0.5.0 — Orchestration and evaluation
- [ ] Resumable workflows
- [ ] Benchmark datasets and baseline reports
- [ ] Controlled comparisons with and without CIE
- [ ] Optional external adapters

## 1.0.0 — Production readiness
- [ ] Authenticated remote deployment
- [ ] Backups, migrations and observability
- [ ] Rate limits and operational hardening
- [ ] Compatibility and release process

A roadmap item is implemented only when code, tests and documentation are merged.
