from app.storage import files


def test_save_writes_file_and_returns_relative_path(tmp_path):
    rel = files.save(str(tmp_path), "send", 3, "resume.pdf", b"%PDF-1.4 fake")
    assert rel == "send/3/resume.pdf"
    assert (tmp_path / rel).read_bytes() == b"%PDF-1.4 fake"


def test_read_returns_bytes(tmp_path):
    rel = files.save(str(tmp_path), "send", 3, "resume.pdf", b"content")
    assert files.read(str(tmp_path), rel) == b"content"


def test_resolve_path(tmp_path):
    rel = files.save(str(tmp_path), "send", 3, "resume.pdf", b"content")
    resolved = files.resolve_path(str(tmp_path), rel)
    assert resolved.exists()
