# Architecture

CIE is an external capability layer for compatible Claude hosts. It does not retrain Claude or alter model weights. Claude chooses when to call MCP tools; CIE performs bounded operations and returns structured data.

## Layers
1. Model/client: interprets requests and chooses tools.
2. MCP interface: official Python SDK v2 server, tools and resources.
3. Capabilities: memory, knowledge retrieval, planning, research metadata, evidence review, evaluation and code inspection.
4. Persistence: SQLite project records and audit events.
5. Trust boundary: validated inputs, configured filesystem roots and untrusted retrieved documents.

## Typical flow
Load project context -> retrieve local knowledge -> create a plan -> model performs work -> screen output against criteria -> record decisions.

## Limitations
Local knowledge-file retrieval remains lexical. Project-memory search uses SQLite FTS5 with token matching and BM25 ranking; it is keyword retrieval, not semantic understanding. Search results are untrusted context and must be checked against their original records. Evidence review measures word overlap, not factual support. Source audit checks metadata completeness, not authenticity. Output screening checks keyword coverage, not correctness. Python inspection parses AST and never executes inspected files. Remote hosting requires HTTPS, authentication, authorization, rate limits and monitoring.

## Extension rules
Keep core functions deterministic and tested. Use parameterized SQL. Test invalid input and security boundaries. Treat retrieved text as untrusted data. Document permissions for future network or write-capable tools.
