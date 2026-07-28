from pathlib import Path


def save(base_dir: str, owner_type: str, owner_id: int, filename: str, content: bytes) -> str:
    rel_path = f"{owner_type}/{owner_id}/{filename}"
    full_path = Path(base_dir) / rel_path
    full_path.parent.mkdir(parents=True, exist_ok=True)
    full_path.write_bytes(content)
    return rel_path


def resolve_path(base_dir: str, stored_path: str) -> Path:
    return Path(base_dir) / stored_path


def read(base_dir: str, stored_path: str) -> bytes:
    return resolve_path(base_dir, stored_path).read_bytes()
