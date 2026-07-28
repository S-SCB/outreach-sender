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


def test_save_strips_path_traversal_from_filename(tmp_path):
    # Security test: filename with path traversal should be stripped
    rel = files.save(str(tmp_path), "send", 3, "../../etc/passwd", b"x")
    assert rel == "send/3/passwd"

    # Verify file was written in the correct subdirectory
    file_path = tmp_path / rel
    assert file_path.exists()
    assert file_path.read_bytes() == b"x"

    # Ensure no files were created outside send/3/
    assert not (tmp_path / "etc").exists()
