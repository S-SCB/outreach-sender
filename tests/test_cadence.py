from datetime import datetime, timedelta
from app.db import accounts_repo, threads_repo, sends_repo
from app.services import cadence
from tests.test_accounts_repo import make_account

def setup_account(db):
    accounts_repo.create(db, **make_account())

def test_due_today_includes_step_with_no_send_yet(db):
    setup_account(db)
    created = datetime.now() - timedelta(days=5)
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5, 11])
    db.execute("UPDATE threads SET created_at = ? WHERE id = ?", (created.isoformat(), tid))
    db.commit()
    due = cadence.due_today(db, as_of=datetime.now())
    assert any(d["thread_id"] == tid and d["cadence_day"] == 5 for d in due)

def test_due_excludes_step_already_scheduled(db):
    setup_account(db)
    created = datetime.now() - timedelta(days=5)
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5])
    db.execute("UPDATE threads SET created_at = ? WHERE id = ?", (created.isoformat(), tid))
    db.commit()
    sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", subject="F/U",
                       thread_id=tid, status="scheduled",
                       scheduled_for=datetime.now().isoformat())
    due = cadence.due_today(db, as_of=datetime.now())
    assert not any(d["thread_id"] == tid for d in due)

def test_due_excludes_non_active_threads(db):
    setup_account(db)
    created = datetime.now() - timedelta(days=5)
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5])
    db.execute("UPDATE threads SET created_at = ? WHERE id = ?", (created.isoformat(), tid))
    db.commit()
    threads_repo.set_status(db, tid, "replied", changed_by="system", reason="test", lock=True)
    due = cadence.due_today(db, as_of=datetime.now())
    assert not any(d["thread_id"] == tid for d in due)

def test_apply_post_cadence_behavior_completes_thread_when_all_steps_sent(db):
    setup_account(db)
    created = datetime.now() - timedelta(days=10)
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5], post_cadence_behavior="complete")
    db.execute("UPDATE threads SET created_at = ? WHERE id = ?", (created.isoformat(), tid))
    sid = sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", subject="F/U",
                             thread_id=tid, status="scheduled")
    sends_repo.update(db, sid, status="sent",
                       sent_at=(created + timedelta(days=5)).isoformat())
    db.commit()
    count = cadence.apply_post_cadence_behavior(db, as_of=datetime.now())
    assert count == 1
    assert threads_repo.get(db, tid)["status"] == "completed"

def test_apply_post_cadence_behavior_leaves_keep_active_untouched(db):
    setup_account(db)
    created = datetime.now() - timedelta(days=10)
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5], post_cadence_behavior="keep_active")
    db.execute("UPDATE threads SET created_at = ? WHERE id = ?", (created.isoformat(), tid))
    sid = sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", subject="F/U",
                             thread_id=tid, status="scheduled")
    sends_repo.update(db, sid, status="sent",
                       sent_at=(created + timedelta(days=5)).isoformat())
    db.commit()
    cadence.apply_post_cadence_behavior(db, as_of=datetime.now())
    assert threads_repo.get(db, tid)["status"] == "active"

def test_needs_manual_followup_lists_manual_task_threads_with_cadence_done(db):
    setup_account(db)
    created = datetime.now() - timedelta(days=10)
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5], post_cadence_behavior="manual_task")
    db.execute("UPDATE threads SET created_at = ? WHERE id = ?", (created.isoformat(), tid))
    sid = sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", subject="F/U",
                             thread_id=tid, status="scheduled")
    sends_repo.update(db, sid, status="sent",
                       sent_at=(created + timedelta(days=5)).isoformat())
    db.commit()
    results = cadence.needs_manual_followup(db)
    assert any(r["thread_id"] == tid for r in results)

def test_due_this_week_includes_further_out_step(db):
    setup_account(db)
    created = datetime.now() - timedelta(days=3)
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5])
    db.execute("UPDATE threads SET created_at = ? WHERE id = ?", (created.isoformat(), tid))
    db.commit()
    assert any(d["thread_id"] == tid for d in cadence.due_this_week(db, as_of=datetime.now()))
    assert not any(d["thread_id"] == tid for d in cadence.due_today(db, as_of=datetime.now()))

def test_due_excludes_step_covered_by_negatively_jittered_send(db):
    # A send scheduled slightly *before* the exact day-5 boundary (jitter can
    # be as much as -30 minutes) must still count as covering cadence day 5.
    # A naive floor of (ref - created_at).days would truncate this to day 4
    # and incorrectly leave day 5 looking uncovered.
    setup_account(db)
    created = datetime.now() - timedelta(days=10)
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5])
    db.execute("UPDATE threads SET created_at = ? WHERE id = ?", (created.isoformat(), tid))
    sid = sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", subject="F/U",
                             thread_id=tid, status="scheduled")
    sends_repo.update(db, sid,
                       scheduled_for=(created + timedelta(days=5, minutes=-20)).isoformat())
    db.commit()
    due = cadence.due_today(db, as_of=datetime.now())
    assert not any(d["thread_id"] == tid for d in due)

def test_apply_post_cadence_behavior_completes_when_last_step_negatively_jittered(db):
    # Same boundary concern as above, but for the "fully sent" check used by
    # apply_post_cadence_behavior / needs_manual_followup: a sent row jittered
    # to slightly before the exact day boundary must still count as covering
    # that cadence day, or the thread would never be recognized as complete.
    setup_account(db)
    created = datetime.now() - timedelta(days=10)
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5], post_cadence_behavior="complete")
    db.execute("UPDATE threads SET created_at = ? WHERE id = ?", (created.isoformat(), tid))
    sid = sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", subject="F/U",
                             thread_id=tid, status="scheduled")
    sends_repo.update(db, sid, status="sent",
                       sent_at=(created + timedelta(days=5, minutes=-20)).isoformat())
    db.commit()
    count = cadence.apply_post_cadence_behavior(db, as_of=datetime.now())
    assert count == 1
    assert threads_repo.get(db, tid)["status"] == "completed"

def test_due_today_includes_overdue_uncovered_step(db):
    # A step that became due several days ago and was never sent/scheduled
    # must keep appearing in "due today" rather than silently vanishing once
    # its exact calendar day has passed.
    setup_account(db)
    created = datetime.now() - timedelta(days=10)
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5])
    db.execute("UPDATE threads SET created_at = ? WHERE id = ?", (created.isoformat(), tid))
    db.commit()
    due = cadence.due_today(db, as_of=datetime.now())
    assert any(d["thread_id"] == tid and d["cadence_day"] == 5 for d in due)
