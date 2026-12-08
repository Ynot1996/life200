"""Drives the real Interview prep page against the test database, with a fake AI writer."""

from pathlib import Path

import pytest
from sqlalchemy.orm import Session, sessionmaker
from streamlit.testing.v1 import AppTest

import life200
from life200.db.models import InterviewRow, UserRow
from life200.domain.life import LifeProfile
from life200.services import tailor
from life200.services.interview import (
    list_answers,
    list_interviews,
    list_rounds,
    save_answer,
    save_interview,
    save_round,
)
from life200.services.tailor import Writer
from life200.ui import common

PAGE = Path(life200.__file__).parent / "ui" / "views" / "interview.py"
QUESTION = "Can you describe a long and detailed example of a query you wrote to combine tables?"


@pytest.fixture
def user(db_session: Session) -> UserRow:
    row = UserRow(email="page@example.com", password_hash="x")
    db_session.add(row)
    db_session.flush()
    return row


@pytest.fixture
def interview(db_session: Session, user: UserRow) -> InterviewRow:
    """One interview with two rounds, and a question with two versions in the first."""
    row = save_interview(db_session, user.id, None, company="Acme", role="Analyst")
    first = save_round(db_session, user.id, row.id, name="First")
    save_round(db_session, user.id, row.id, name="Second")
    save_answer(
        db_session,
        user.id,
        row.id,
        QUESTION,
        category="About you",
        round_id=first.id,
        drafts=[{"text": t, "warnings": [], "model": "m"} for t in ("one", "two")],
    )
    db_session.commit()
    return row


@pytest.fixture
def page(
    db_session: Session, user: UserRow, interview: InterviewRow, monkeypatch: pytest.MonkeyPatch
) -> AppTest:
    maker = sessionmaker(bind=db_session.connection(), join_transaction_mode="create_savepoint")
    monkeypatch.setattr(common, "get_sessionmaker", lambda: maker)

    def write(system: str, user_text: str) -> tuple[str, None]:
        return "from the AI", None

    def writer(*args: object, **kwargs: object) -> tuple[Writer, str]:
        return write, "fake"

    monkeypatch.setattr(tailor, "writer_from_settings", writer)
    monkeypatch.setattr(tailor, "model_choices", lambda settings: ["fake"])
    monkeypatch.setattr(LifeProfile, "as_text", lambda self: "Worked at Acme")
    at = AppTest.from_file(str(PAGE), default_timeout=30)
    at.session_state["user_id"] = user.id
    at.run()
    assert not at.exception
    return at


def _click(at: AppTest, label: str) -> None:
    """Press the one button whose label contains `label`."""
    found = [b for b in at.button if label in b.label]
    assert len(found) == 1, [b.label for b in found]
    found[0].click().run()
    assert not at.exception


def _open_question(at: AppTest, interview_id: int, round_id: int) -> str:
    at.button(key=f"h_cat_open_i{interview_id}r{round_id}practice_About you").click().run()
    _click(at, QUESTION)
    return next(b.key for b in at.button if b.key and b.key.startswith("t_i"))[2:]


def test_category_headings_have_no_raw_markdown(page: AppTest) -> None:
    assert not [b.label for b in page.button if "#" in b.label]


def test_use_as_my_answer_shows_my_answer(
    page: AppTest, db_session: Session, user: UserRow, interview: InterviewRow
) -> None:
    round_id = list_rounds(db_session, user.id, interview.id)[0].id
    key = _open_question(page, interview.id, round_id)
    page.button_group(key=f"seg_{key}_2").set_value(2).run()
    page.button(key=f"use_{key}_2").click().run()

    assert not page.exception
    assert page.session_state[f"seg_{key}_2"] == 0
    assert page.text_area(key=f"ans_{key}").value == "two"


def test_generate_opens_the_new_version_and_closes_the_popover(
    page: AppTest, db_session: Session, user: UserRow, interview: InterviewRow
) -> None:
    round_id = list_rounds(db_session, user.id, interview.id)[0].id
    key = _open_question(page, interview.id, round_id)
    page.session_state[f"ai_pop_{key}_0"] = True
    page.button(key=f"gen_{key}").click().run()

    assert not page.exception
    assert page.session_state[f"ai_pop_{key}_1"] is False  # a new, closed popover
    assert page.text_area(key=f"ver_{key}_3").value == "from the AI"


def test_adding_a_question_closes_the_popover_and_empties_the_box(page: AppTest) -> None:
    page.session_state["add_pop_g_0"] = True
    page.text_input(key="nq_g").set_value("Why us?").run()
    page.button(key="add_g").click().run()

    assert not page.exception
    assert page.session_state["add_pop_g_1"] is False  # a new, closed popover
    assert page.text_input(key="nq_g").value == ""


def test_deleting_an_interview_asks_first_and_can_be_cancelled(
    page: AppTest, db_session: Session, user: UserRow, interview: InterviewRow
) -> None:
    _click(page, "Delete this interview")
    assert len(list_interviews(db_session, user.id)) == 1
    page.button(key="cancel_delete").click().run()
    assert len(list_interviews(db_session, user.id)) == 1

    _click(page, "Delete this interview")
    page.button(key="confirm_delete").click().run()
    assert list_interviews(db_session, user.id) == []


def test_deleting_a_round_removes_that_round_only(
    page: AppTest, db_session: Session, user: UserRow, interview: InterviewRow
) -> None:
    first = list_rounds(db_session, user.id, interview.id)[0].id
    page.button(key=f"del_round_{first}").click().run()
    page.button(key="confirm_delete").click().run()

    db_session.expire_all()
    assert [r.name for r in list_rounds(db_session, user.id, interview.id)] == ["Second"]
    assert list_answers(db_session, user.id, interview.id) == []
