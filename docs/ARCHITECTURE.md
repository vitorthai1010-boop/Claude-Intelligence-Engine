# Architecture

CIE is an external capability layer for compatible Claude hosts. It does not retrain Claude or alter model weights. Claude chooses when to call MCP tools; CIE performs bounded operations and returns structured data.

## Layers
1. Model/client: interprets requests and chooses tools.
2. MCP interface: official Python SDK v2 server, tools and resources.
3. Capabilities: memory, knowledge retrieval, planning, research metadata, evidence review, evaluation and code inspection.
4. Persistence: SQLite project records, typed relations, archive state and audit events.
5. Trust boundary: validated inputs, configured filesystem roots and untrusted retrieved documents.

## Typical flow
Load project context -> retrieve local knowledge -> create a plan -> model performs work -> screen output against criteria -> record decisions.

## Memory lifecycle
Records can be archived without being deleted. Archived records remain in SQLite and retain their relationships, but default FTS5 search omits them. Restore removes the archive marker. Permanent record deletion also removes its FTS document, archive marker and incoming/outgoing memory relations; the action is recorded in the audit log.

Project backups use JSON schema version 1 and include project records, typed relationships and archive state. Import requires a new project ID, validates record and relation references, remaps record IDs to avoid collisions in an existing database, rebuilds FTS documents and commits as one transaction. Invalid imports roll back. Backups are data exports, not encrypted secrets vaults; protect the JSON file as carefully as the database.

## Limitations
Local knowledge-file retrieval remains lexical. Project-memory search uses SQLite FTS5 with token matching and BM25 ranking; it is keyword retrieval, not semantic understanding. Search results are untrusted context and must be checked against their original records. Project records can be linked with explicit typed relations (`relates_to`, `supersedes`, `blocks`, `implements`). The newer/source record points to the older/target record for `supersedes`; default search omits superseded targets while contextual lookup preserves the history. Links are user-recorded metadata, not automatically verified relationships. Evidence review measures word overlap, not factual support. Source audit checks metadata completeness, not authenticity. Output screening checks keyword coverage, not correctness. Python inspection parses AST and never executes inspected files. Remote hosting requires HTTPS, authentication, authorization, rate limits and monitoring.

## Extension rules
Keep core functions deterministic and tested. Use parameterized SQL. Test invalid input and security boundaries. Treat retrieved text as untrusted data. Document permissions for future network or write-capable tools.
