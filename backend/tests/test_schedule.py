"""The Schedule: applications and interview rounds on one timeline."""

from datetime import date, time
from pathlib import Path

import pytest
from sqlalchemy.orm import Session, sessionmaker
from streamlit.testing.v1 import AppTest

import life200
from life200.db.models import JobPostingRow, UserRow
from life200.services.applications import get_application, set_status
from life200.services.interview import list_interviews, list_rounds, save_interview, save_round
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


def _cell(at: AppTest, day: date) -> str:
    """The calendar cell of one day."""
    return next(
        h.proto.body
        for h in at.get("html")
        if f'<span class="wd">{day:%a} </span>{day.day}<' in h.proto.body
    )


def test_page_shows_the_month_and_whats_coming_up(
    db_session: Session, user: UserRow, monkeypatch: pytest.MonkeyPatch
) -> None:
    today = date.today()
    row = save_interview(db_session, user.id, None, company="Acme <b>", role="Analyst")
    row.applied_on = today
    save_round(db_session, user.id, row.id, name="Final", on=today, at=time(9, 0))
    at = _page(db_session, user, monkeypatch)

    assert [m.value for m in at.metric] == ["1", "1", "1", "1"]
    assert any("Final" in b.label and "Acme" in b.label for b in at.button)
    cell = _cell(at, today)
    assert "Applied · Acme &lt;b&gt;" in cell  # escaped
    assert "09:00 Acme &lt;b&gt; · Final" in cell

    at.button(key="next_month").click().run()
    assert at.session_state["schedule_month"] != today.replace(day=1)
    assert any(b.label == "Today" for b in at.button)


@pytest.fixture
def busy_day(db_session: Session, user: UserRow) -> date:
    """Two interviews on one day this month, one also applied that day."""
    day = date.today().replace(day=15)
    one = save_interview(db_session, user.id, None, company="Acme", role="Analyst")
    save_round(db_session, user.id, one.id, name="HR", on=day, at=time(10, 0))
    two = save_interview(db_session, user.id, None, company="Beta", role="Dev", applied_on=day)
    save_round(db_session, user.id, two.id, name="Technical", on=day, at=time(15, 0))
    return day


def test_clicking_a_busy_day_lists_it_then_shows_the_one_picked(
    db_session: Session, user: UserRow, busy_day: date, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = _page(db_session, user, monkeypatch)
    at.button(key=f"day_{busy_day:%Y%m%d}").click().run()

    picks = [b.label for b in at.button if b.key and b.key.startswith("pick_")]
    assert len(picks) == 3
    assert "Applied" in picks[0]  # applied days have no time, so they come first
    assert "HR" in picks[1]
    assert "Technical" in picks[2]

    at.button(key="pick_2").click().run()
    assert at.text_input(key=next(k for k in _keys(at) if k.startswith("s_name_"))).value == (
        "Technical"
    )
    at.button(key="back").click().run()
    assert any(b.key == "pick_0" for b in at.button)


def test_details_can_be_edited_and_saved(
    db_session: Session, user: UserRow, busy_day: date, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = _page(db_session, user, monkeypatch)
    at.button(key=f"day_{busy_day:%Y%m%d}").click().run()
    at.button(key="pick_1").click().run()
    key = next(k for k in _keys(at) if k.startswith("s_name_")).removeprefix("s_name_")

    at.text_input(key=f"s_name_{key}").set_value("Phone screen")
    at.time_input(key=f"s_at_{key}").set_value(time(11, 30))
    at.selectbox(key=f"s_status_{key}").set_value("passed")
    at.date_input(key=f"s_applied_{key}").set_value(date(2026, 11, 1))
    at.text_area(key=f"s_notes_{key}").set_value("Went well")
    at.button(key=f"FormSubmitter:s_round_{key}-Save").click().run()
    assert not at.exception

    assert "schedule_open" not in at.session_state
    acme = next(i for i in list_interviews(db_session, user.id) if i.company == "Acme")
    saved = list_rounds(db_session, user.id, acme.id)[0]
    assert (saved.name, saved.at, saved.status, saved.notes) == (
        "Phone screen",
        time(11, 30),
        "passed",
        "Went well",
    )
    assert acme.applied_on == date(2026, 11, 1)


def test_an_application_made_in_life200_can_be_corrected(
    db_session: Session, user: UserRow, monkeypatch: pytest.MonkeyPatch
) -> None:
    job = _job(db_session, "Gamma")
    set_status(db_session, user.id, job.id, "applied")
    at = _page(db_session, user, monkeypatch)
    at.button(key=f"day_{date.today():%Y%m%d}").click().run()

    at.selectbox(key=f"s_status_j{job.id}").set_value("interview")
    at.date_input(key=f"s_applied_j{job.id}").set_value(date(2026, 12, 2))
    at.button(key=f"FormSubmitter:s_app_j{job.id}-Save").click().run()
    assert not at.exception

    app = get_application(db_session, user.id, job.id)
    assert app is not None
    assert app.status == "interview"
    assert app.applied_at is not None
    assert app.applied_at.date() == date(2026, 12, 2)


def _keys(at: AppTest) -> set[str]:
    return {w.key for w in at.text_input if w.key}


def test_empty_schedule_explains_how_to_fill_it(
    db_session: Session, user: UserRow, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = _page(db_session, user, monkeypatch)
    assert "Nothing here yet" in at.info[0].value
