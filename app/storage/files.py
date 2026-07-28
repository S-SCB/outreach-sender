import os
from pathlib import Path


def save(base_dir: str, owner_type: str, owner_id: int, filename: str, content: bytes) -> str:
    # Strip any path components from filename to prevent traversal attacks
    # (e.g., "../../etc/passwd" or "/etc/passwd" -> "passwd")
    filename = os.path.basename(filename)
    rel_path = f"{owner_type}/{owner_id}/{filename}"
    full_path = Path(base_dir) / rel_path
    full_path.parent.mkdir(parents=True, exist_ok=True)
    full_path.write_bytes(content)
    return rel_path


def resolve_path(base_dir: str, stored_path: str) -> Path:
    return Path(base_dir) / stored_path


def read(base_dir: str, stored_path: str) -> bytes:
    return resolve_path(base_dir, stored_path).read_bytes()
