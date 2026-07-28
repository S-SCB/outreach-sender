import os
from dataclasses import dataclass

@dataclass(frozen=True)
class Settings:
    db_path: str
    attachments_dir: str
    exports_dir: str

def get_settings() -> Settings:
    return Settings(
        db_path=os.environ.get("DB_PATH", "data/outreach.db"),
        attachments_dir=os.environ.get("ATTACHMENTS_DIR", "data/attachments"),
        exports_dir=os.environ.get("EXPORTS_DIR", "exports"),
    )
