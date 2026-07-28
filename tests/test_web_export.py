import re
from app.db import accounts_repo
from tests.test_accounts_repo import make_account

def test_export_creates_file_and_dashboard_links_it(client, db_direct, tmp_path):
    accounts_repo.create(db_direct, **make_account())
    response = client.post("/export", follow_redirects=False)
    assert response.status_code in (302, 303)
    dashboard = client.get("/")
    assert "schedule_status_" in dashboard.text

def test_export_download_returns_file_content(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    client.post("/export")
    dashboard = client.get("/")
    match = re.search(r"/export/(schedule_status_[^\"]+\.md)", dashboard.text)
    assert match, "expected dashboard to link to the generated export file"
    filename = match.group(1)
    response = client.get(f"/export/{filename}")
    assert response.status_code == 200
    assert "# Outreach Status Export" in response.text

def test_export_download_rejects_path_traversal(client):
    response = client.get("/export/..%2F..%2Fetc%2Fpasswd")
    assert response.status_code in (400, 404)

def test_export_download_rejects_dotdot_single_segment(client):
    # A raw ".." segment is percent-encoded as %2e%2e so it survives as a single
    # path segment (no literal "/") and is actually routed to our handler,
    # unlike the ..%2F..%2F case above which Starlette's router already rejects
    # with a 404 before the handler's own guard ever runs. This test proves the
    # explicit ".." check in download_export is the thing doing the rejecting.
    response = client.get("/export/%2e%2e")
    assert response.status_code == 400

def test_export_download_rejects_backslash_single_segment(client):
    # "%5C" decodes to a literal backslash, which is not a path separator as
    # far as Starlette's router regex ([^/]+) is concerned, so "foo%5Cbar"
    # stays a single path segment and does reach download_export with
    # filename == "foo\\bar". This proves the explicit "\\" check in the
    # handler's guard is what rejects it, not the router.
    response = client.get("/export/foo%5Cbar")
    assert response.status_code == 400
