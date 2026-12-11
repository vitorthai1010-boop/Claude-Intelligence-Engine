import os
from dataclasses import dataclass
from pathlib import Path

@dataclass(frozen=True)
class Settings:
    data_dir: Path
    knowledge_dir: Path
    workspace_dir: Path
    database_path: Path

    @classmethod
    def from_env(cls):
        data = Path(os.getenv("CIE_DATA_DIR", ".cie-data")).expanduser().resolve()
        return cls(data, Path(os.getenv("CIE_KNOWLEDGE_DIR", "knowledge")).expanduser().resolve(),
                   Path(os.getenv("CIE_WORKSPACE", ".")).expanduser().resolve(),
                   Path(os.getenv("CIE_DATABASE", str(data / "cie.sqlite3"))).expanduser().resolve())
