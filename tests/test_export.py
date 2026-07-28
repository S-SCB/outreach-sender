from app.db import accounts_repo, sends_repo
from app.services import export
from tests.test_accounts_repo import make_account

def test_build_markdown_contains_all_sections(db):
    accounts_repo.create(db, **make_account())
    md = export.build_markdown(db)
    assert "# Outreach Status Export" in md
    assert "## Upcoming Scheduled Sends" in md
    assert "## Due Follow-ups" in md
    assert "## Domain Send Counts" in md
    assert "## Recent Replies/Bounces" in md

def test_write_export_creates_file(db, tmp_path):
    accounts_repo.create(db, **make_account())
    path = export.write_export(db, str(tmp_path))
    from pathlib import Path
    assert Path(path).exists()
    assert Path(path).read_text().startswith("# Outreach Status Export")
