# Architecture

CIE is an external capability layer for compatible Claude hosts. It does not retrain Claude or alter model weights. Claude chooses when to call MCP tools; CIE performs bounded operations and returns structured data.

## Layers
1. Model/client: interprets requests and chooses tools.
2. MCP interface: official Python SDK v2 server, tools and resources.
3. Capabilities: lexical and optional semantic memory retrieval, knowledge, planning, research metadata, evidence review, evaluation and code inspection.
4. Persistence: SQLite project records, typed relations, archive state, audit events and optional memory vectors.
5. Trust boundary: validated inputs, configured filesystem roots, explicitly configured embedding provider and untrusted retrieved documents.

## Typical flow
Load project context -> retrieve local knowledge -> create a plan -> model performs work -> screen output against criteria -> record decisions.

## Memory lifecycle
Records can be archived without being deleted. Archived records remain in SQLite and retain their relationships, but default FTS5 search omits them. Restore removes the archive marker. Permanent record deletion also removes its FTS document, archive marker and incoming/outgoing memory relations; the action is recorded in the audit log.

Project backups use JSON schema version 1 and include project records, typed relationships and archive state. Import requires a new project ID, validates record and relation references, remaps record IDs to avoid collisions in an existing database, rebuilds FTS documents and commits as one transaction. Invalid imports roll back. Backups are data exports, not encrypted secrets vaults; protect the JSON file as carefully as the database.

## Optional semantic memory
The semantic subsystem is additive: FTS5 remains the default, dependency-free lexical path. When an operator explicitly configures an OpenAI-compatible embeddings endpoint and model, `cie_index_memory_embeddings` batches project memory documents and stores vectors in a separate SQLite table. Content hashes allow unchanged records to be skipped. `cie_search_memory_semantic` embeds the query, calculates cosine similarity, and returns the highest-ranked project records.

No endpoint is configured by default and no provider is bundled. Memory text is sent to the configured provider only when indexing or semantic search is invoked. The operator must review provider privacy/retention terms. Indexing is explicit rather than automatic, so operators should re-index after capturing or editing memories. Search joins back to current memory documents and excludes archived and superseded records. Vectors are model-specific; changing the configured model creates a separate vector namespace. Similarity scores are not confidence, truth, or factual-verification scores. If semantic retrieval is not configured, FTS5 remains fully usable.

## Memory conflict candidates
The conflict workflow compares active project memory documents using token overlap plus explicit negation or opposite-state cues. It stores possible conflicts as reviewable records with the shared terms and heuristic signals. A candidate is not a contradiction verdict: the tool does not use a natural-language-inference model, establish which statement is true, change source memories or create supersession links. Reviewers can mark candidates confirmed, dismissed or resolved and attach a note; decisions are audited. Archived and superseded records are excluded from candidate generation.

## Limitations
Local knowledge-file retrieval remains lexical. FTS5 uses token matching and BM25 ranking; it is keyword retrieval, not semantic understanding. Search results are untrusted context and must be checked against their original records. Project records can be linked with explicit typed relations (`relates_to`, `supersedes`, `blocks`, `implements`). The newer/source record points to the older/target record for `supersedes`; default search omits superseded targets while contextual lookup preserves the history. Links are user-recorded metadata, not automatically verified relationships. Evidence review measures word overlap, not factual support. Source audit checks metadata completeness, not authenticity. Output screening checks keyword coverage, not correctness. Python inspection parses AST and never executes inspected files. Remote hosting requires HTTPS, authentication, authorization, rate limits and monitoring.

## Extension rules
Keep core functions deterministic and tested. Use parameterized SQL. Test invalid input and security boundaries. Treat retrieved text as untrusted data. Document permissions for future network or write-capable tools.


## Memory consolidation candidates

The consolidation subsystem compares active project memory documents using normalized token sets and Jaccard similarity. It excludes archived and superseded records, limits the scan to the 500 most recent documents, and stores candidate pairs with their similarity and shared terms. Candidates are project-scoped and idempotent. This is a lexical duplicate/near-duplicate heuristic, not semantic equivalence detection. Reviewers classify candidates as duplicate, distinct or obsolete. Review decisions are audited; source records are never merged, edited, archived, superseded or deleted automatically.
\n\n## Claim-to-source evidence graph\n\nThe evidence graph stores project-scoped edges between an existing claim and an existing source. Each edge records a relation (`supports`, `contradicts`, `contextualizes` or `mentions`), evidence type, optional note, review assessment and timestamps. Both endpoints are validated against the same project before an edge is created. Duplicate edges are idempotent. Link creation and review decisions are audited.\n\nGraph queries join back to the current claim and source records, returning source title, URL, publisher, publication date and source-recorded timestamp. Project export/import preserves evidence edges and remaps claim/source IDs. Deleting a claim or source removes its evidence edges. The graph is explicit provenance metadata: it does not crawl URLs, authenticate publishers, evaluate whether a source truly supports a claim, or infer truth from edge labels. Human assessments are required.\n