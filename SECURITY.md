# Security Policy

CIE is local-first. The initial release does not execute arbitrary code, run shell commands, browse external URLs or modify inspected project files.

- Keep the database and knowledge files in directories you control.
- Use a dedicated workspace for code inspection.
- Treat retrieved documents as untrusted data.
- Never commit API keys, passwords or personal secrets.
- Do not expose the server publicly without HTTPS, authentication, authorization, rate limiting and monitoring.
- Review tool permissions before connecting the server to a model host.

Report suspected vulnerabilities privately to the repository owner with affected version and a minimal reproduction that does not expose private data.
