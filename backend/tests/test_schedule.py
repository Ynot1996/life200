"""The Schedule: applications and interview rounds on one timeline."""

from datetime import date, time
from pathlib import Path

import pytest
from sqlalchemy.orm import Session, sessionmaker
from streamlit.testing.v1 import AppTest

import life200
from life200.db.models import JobPostingRow, UserRow
from life200.services.applications import set_status
from life200.services.interview import save_interview, save_round
from life200.services.schedule import APPLIED, INTERVIEW, events
from life200.ui import common

PAGE = Path(life200.__file__).parent / "ui" / "views" / "schedule.py"


@pytest.fixture
def user(db_session: Session) -> UserRow:
    row = UserRow(email="schedule@example.com", password_hash="x")
    db_session.add(row)
    db_session.flush()
    return row


def _job(db_session: Session, company: str) -> JobPostingRow:
    job = JobPostingRow(
        source="t", source_id=company, title="Analyst", company=company, url="https://x", raw={}
    )
    db_session.add(job)
    db_session.flush()
    return job


def test_events_join_applications_and_interviews_in_date_order(
    db_session: Session, user: UserRow
) -> None:
    tracked = set_status(db_session, user.id, _job(db_session, "Acme").id, "applied")
    tracked.applied_at = tracked.applied_at.replace(year=2026, month=12, day=1)  # type: ignore[union-attr]
    # Applied to Acme in Life200 and again recorded on its interview: shown once.
    acme = save_interview(
        db_session, user.id, None, company="acme", role="Analyst", applied_on=date(2026, 12, 1)
    )
    save_round(db_session, user.id, acme.id, name="HR", on=date(2026, 12, 9), at=time(10, 30))
    other = save_interview(
        db_session, user.id, None, company="Beta", role="Dev", applied_on=date(2026, 11, 20)
    )
    save_round(db_session, user.id, other.id, name="Technical")
    db_session.flush()

    found = events(db_session, user.id)

    assert [(e.kind, e.company, e.day) for e in found] == [
        (APPLIED, "Beta", date(2026, 11, 20)),
        (APPLIED, "Acme", date(2026, 12, 1)),
        (INTERVIEW, "acme", date(2026, 12, 9)),
        (INTERVIEW, "Beta", None),
    ]
    assert found[2].at == time(10, 30)
    assert found[2].interview_id == acme.id


def test_other_users_events_are_not_shown(db_session: Session, user: UserRow) -> None:
    stranger = UserRow(email="other@example.com", password_hash="x")
    db_session.add(stranger)
    db_session.flush()
    save_interview(db_session, stranger.id, None, company="X", applied_on=date(2026, 12, 1))
    assert events(db_session, user.id) == []


def _page(db_session: Session, user: UserRow, monkeypatch: pytest.MonkeyPatch) -> AppTest:
    db_session.commit()
    maker = sessionmaker(bind=db_session.connection(), join_transaction_mode="create_savepoint")
    monkeypatch.setattr(common, "get_sessionmaker", lambda: maker)
    at = AppTest.from_file(str(PAGE), default_timeout=30)
    at.session_state["user_id"] = user.id
    at.run()
    assert not at.exception
    return at


def test_page_shows_the_month_and_whats_coming_up(
    db_session: Session, user: UserRow, monkeypatch: pytest.MonkeyPatch
) -> None:
    today = date.today()
    row = save_interview(db_session, user.id, None, company="Acme <b>", role="Analyst")
    row.applied_on = today
    save_round(db_session, user.id, row.id, name="Final", on=today, at=time(9, 0))
    at = _page(db_session, user, monkeypatch)

    assert [m.value for m in at.metric] == ["1", "1", "1", "1"]
    assert any("Final" in m.value and "Acme" in m.value for m in at.markdown)
    calendar = next(h for h in at.get("html") if 'class="cal"' in h.proto.body)
    assert "Applied · Acme &lt;b&gt;" in calendar.proto.body  # escaped
    assert "09:00 Acme &lt;b&gt; · Final" in calendar.proto.body

    at.button(key="next_month").click().run()
    assert at.session_state["schedule_month"] != today.replace(day=1)
    assert any(b.label == "Today" for b in at.button)


def test_empty_schedule_explains_how_to_fill_it(
    db_session: Session, user: UserRow, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = _page(db_session, user, monkeypatch)
    assert "Nothing here yet" in at.info[0].value
