"""The Admin page: admins only, site status, cache and hosting links."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy.orm import Session, sessionmaker
from streamlit.testing.v1 import AppTest

import life200
from life200.db.models import JobPostingRow, UserRow
from life200.services.site_status import site_status
from life200.ui import common

PAGE = Path(life200.__file__).parent / "ui" / "views" / "admin.py"


def _page(db_session: Session, monkeypatch: pytest.MonkeyPatch, *, admin: bool) -> AppTest:
    db_session.commit()
    maker = sessionmaker(bind=db_session.connection(), join_transaction_mode="create_savepoint")
    monkeypatch.setattr(common, "get_sessionmaker", lambda: maker)
    at = AppTest.from_file(str(PAGE), default_timeout=30)
    at.session_state["user_id"] = 1
    at.session_state["is_admin"] = admin
    at.run()
    return at


def test_status_counts_jobs_and_recent_users(db_session: Session) -> None:
    now = datetime(2026, 12, 20, tzinfo=UTC)
    db_session.add_all(
        [
            UserRow(email="a@example.com", password_hash="x", last_login_at=now),
            UserRow(email="b@example.com", password_hash="x", last_login_at=now - timedelta(30)),
            JobPostingRow(source="t", source_id="1", title="Junior", url="https://x", raw={}),
        ]
    )
    db_session.flush()
    status = site_status(db_session, now)
    assert status.jobs == 1
    assert status.users == 2
    assert status.active_users == 1


def test_people_who_are_not_admins_are_turned_away(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = _page(db_session, monkeypatch, admin=False)
    assert at.error[0].value == "Admins only."
    assert not at.tabs


def test_admins_see_status_cache_and_hosting_links(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = _page(db_session, monkeypatch, admin=True)
    assert not at.exception
    assert [m.label for m in at.metric][:4] == ["Jobs", "Last new job", "Sponsor register", "Users"]
    assert any("No new jobs" in w.value for w in at.warning)  # empty test database
    at.button[0].click().run()
    assert not at.exception
    assert len(at.get("link_button")) == 4
