# Installation

Requires Python 3.11+.

```bash
python -m venv .venv
python -m pip install -e ".[dev]"
```

Optional environment variables: `CIE_DATA_DIR`, `CIE_DATABASE`, `CIE_KNOWLEDGE_DIR`, `CIE_WORKSPACE`.

Run `cie-mcp` or `python -m cie.server`. The server uses stdio transport. Configure the MCP host to launch it in this environment.

Run tests with `pytest` and lint with `ruff check .`. Do not expose a local stdio process directly to the public internet.
