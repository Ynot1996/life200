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


def _open_question(at: AppTest) -> str:
    """Open the question in the first round and return its widget key."""
    _click(at, QUESTION)
    return next(b.key for b in at.button if b.key and b.key.startswith("t_i"))[2:]


def _pick_or_type(at: AppTest, key: str, text: str) -> None:
    """AppTest only sends known options, so list typed text as one first, in every box."""
    at.selectbox(key=key).set_value(text)
    for box in at.selectbox:
        if isinstance(box.value, str) and box.value not in box.options:
            box.options.append(box.value)
    at.run()
    assert not at.exception


def _keys(at: AppTest) -> set[str]:
    return {b.key for b in at.button if b.key}


def test_category_headings_have_no_raw_markdown(page: AppTest) -> None:
    assert not [b.label for b in page.button if "#" in b.label]


def test_use_as_top_answer_shows_it_with_only_edit(page: AppTest) -> None:
    key = _open_question(page)
    page.button_group(key=f"seg_{key}_2").set_value(2).run()
    page.button(key=f"use_{key}_2").click().run()

    assert not page.exception
    assert page.session_state[f"seg_{key}_2"] == 0
    assert f"edit_btn_{key}" in _keys(page)
    assert not {f"save_{key}_0", f"gen_{key}"} & _keys(page)

    page.button(key=f"edit_btn_{key}").click().run()
    assert page.text_area(key=f"ans_{key}").value == "two"
    assert {f"save_{key}_0", f"gen_{key}"} <= _keys(page)


def test_editing_the_top_answer_can_be_saved_or_cancelled(page: AppTest) -> None:
    key = _open_question(page)
    page.text_area(key=f"ans_{key}").set_value("first <b>").run()  # empty, so already editing
    page.button(key=f"save_{key}_0").click().run()
    assert any("first &lt;b&gt;" in str(h.proto) for h in page.get("html"))

    page.button(key=f"edit_btn_{key}").click().run()
    page.text_area(key=f"ans_{key}").set_value("changed my mind").run()
    page.button(key=f"cancel_{key}").click().run()
    page.button(key=f"edit_btn_{key}").click().run()
    assert page.text_area(key=f"ans_{key}").value == "first <b>"


def test_first_save_of_a_built_in_question_keeps_it_open(page: AppTest) -> None:
    _click(page, "Tell me about yourself.")
    page.text_area(key="ans_g_d0").set_value("Hello").run()
    page.button(key="save_g_d0_0").click().run()
    assert "edit_btn_g_d0" in _keys(page)
    first = next(b.key for b in page.button if (b.key or "").startswith("t_g"))
    assert first == "t_g_d0"  # and in the same place


def test_generate_opens_the_new_version_and_keeps_unsaved_typing(page: AppTest) -> None:
    key = _open_question(page)
    page.text_area(key=f"ans_{key}").set_value("half written").run()
    page.session_state[f"ai_pop_{key}_0"] = True
    page.button(key=f"gen_{key}").click().run()

    assert not page.exception
    assert page.session_state[f"ai_pop_{key}_1"] is False  # a new, closed popover
    assert page.text_area(key=f"ver_{key}_3").value == "from the AI"
    page.button_group(key=f"seg_{key}_3").set_value(0).run()
    assert page.text_area(key=f"ans_{key}").value == "half written"


def test_one_box_adds_common_and_new_questions(
    page: AppTest, db_session: Session, user: UserRow, interview: InterviewRow
) -> None:
    save_answer(db_session, user.id, None, "Why should we hire you?", "Because")
    round_id = list_rounds(db_session, user.id, interview.id)[0].id
    box = f"nq_i{interview.id}r{round_id}practice"
    for question in ("Why should we hire you?", "My own question?", "my own question?"):
        _pick_or_type(page, box, question)
        assert page.selectbox(key=box).value is None

    db_session.expire_all()
    saved = {a.question: a.answer for a in list_answers(db_session, user.id, interview.id)}
    assert saved == {QUESTION: "", "Why should we hire you?": "Because", "My own question?": ""}


def test_the_category_can_be_chosen_or_created_when_adding(
    page: AppTest, db_session: Session, user: UserRow, interview: InterviewRow
) -> None:
    round_id = list_rounds(db_session, user.id, interview.id)[0].id
    prefix = f"i{interview.id}r{round_id}practice"
    assert page.selectbox(key=f"nc_{prefix}").value == "Other"
    _pick_or_type(page, f"nq_{prefix}", "Mine?")
    _pick_or_type(page, f"nq_{prefix}", "Why should we hire you?")
    _pick_or_type(page, f"nc_{prefix}", "SQL")  # a new category
    _pick_or_type(page, f"nq_{prefix}", "What is a join?")
    _pick_or_type(page, f"nq_{prefix}", "Walk me through your CV.")

    db_session.expire_all()
    saved = {a.question: a.category for a in list_answers(db_session, user.id, interview.id)}
    assert saved == {
        QUESTION: "About you",
        "Mine?": "Other",
        "Why should we hire you?": "Motivation",
        "What is a join?": "SQL",
        "Walk me through your CV.": "SQL",
    }


def test_search_looks_in_questions_and_answers(
    page: AppTest, db_session: Session, user: UserRow
) -> None:
    save_answer(db_session, user.id, None, "Tell me about yourself.", "I like pelicans")
    page.text_input(key="search_g").set_value("PELICANS").run()
    assert [b.label for b in page.button if (b.key or "").startswith("t_g")] == [
        "**Tell me about yourself.**"
    ]


def test_search_is_hidden_for_a_short_list(page: AppTest) -> None:
    assert [t.key for t in page.text_input if (t.key or "").startswith("search_")] == ["search_g"]


def test_a_question_can_move_to_a_new_category(
    page: AppTest, db_session: Session, user: UserRow, interview: InterviewRow
) -> None:
    key = _open_question(page)
    _pick_or_type(page, f"cat_{key}_About you", "SQL")
    db_session.expire_all()
    assert [a.category for a in list_answers(db_session, user.id, interview.id)] == ["SQL"]


def test_interview_details_are_saved_from_the_dialog(
    page: AppTest, db_session: Session, user: UserRow, interview: InterviewRow
) -> None:
    page.button(key=f"details_btn_{interview.id}").click().run()
    page.text_area(key=f"d_job_description_{interview.id}").set_value("Uses SQL")
    page.button(key=f"save_interview_{interview.id}").click().run()
    assert not page.exception
    db_session.expire_all()
    row = list_interviews(db_session, user.id)[0]
    assert (row.company, row.role, row.job_description) == ("Acme", "Analyst", "Uses SQL")


def test_round_details_are_saved_from_the_dialog(
    page: AppTest, db_session: Session, user: UserRow, interview: InterviewRow
) -> None:
    first = list_rounds(db_session, user.id, interview.id)[0].id
    page.button(key=f"round_btn_{first}").click().run()
    page.selectbox(key=f"r_status_{first}").set_value("passed")
    page.button(key=f"save_round_{first}").click().run()
    assert not page.exception
    db_session.expire_all()
    rounds = list_rounds(db_session, user.id, interview.id)
    assert (rounds[0].name, rounds[0].status) == ("First", "passed")


def test_deleting_an_interview_asks_first_and_can_be_cancelled(
    page: AppTest, db_session: Session, user: UserRow, interview: InterviewRow
) -> None:
    def ask() -> None:
        page.button(key=f"del_interview_{interview.id}").click().run()

    ask()
    assert len(list_interviews(db_session, user.id)) == 1
    page.button(key="cancel_delete").click().run()
    assert len(list_interviews(db_session, user.id)) == 1

    ask()
    page.button(key="confirm_delete").click().run()
    assert list_interviews(db_session, user.id) == []


def test_the_first_round_can_be_named_when_creating(
    page: AppTest, db_session: Session, user: UserRow
) -> None:
    page.selectbox(key="pick_interview").select_index(0).run()
    assert page.selectbox(key="first_round").value == "HR / recruiter screen"
    # A form sends its values only with the submit button, so set them all, then submit.
    next(t for t in page.text_input if t.label == "Company *").set_value("Beta")
    next(t for t in page.text_input if t.label == "Role *").set_value("Engineer")
    page.selectbox(key="first_round").options.append("Online test")
    page.selectbox(key="first_round").set_value("Online test")
    next(b for b in page.button if b.label == "Create interview").click().run()
    assert not page.exception

    db_session.expire_all()
    beta = next(i for i in list_interviews(db_session, user.id) if i.company == "Beta")
    assert [r.name for r in list_rounds(db_session, user.id, beta.id)] == ["Online test"]


def test_deleting_a_round_removes_that_round_only(
    page: AppTest, db_session: Session, user: UserRow, interview: InterviewRow
) -> None:
    first = list_rounds(db_session, user.id, interview.id)[0].id
    page.button(key=f"round_btn_{first}").click().run()
    page.button(key=f"del_round_{first}").click().run()
    page.button(key="confirm_delete").click().run()

    db_session.expire_all()
    assert [r.name for r in list_rounds(db_session, user.id, interview.id)] == ["Second"]
    assert list_answers(db_session, user.id, interview.id) == []


def test_ai_buttons_are_off_for_people_not_invited(
    page: AppTest, monkeypatch: pytest.MonkeyPatch
) -> None:
    from life200.core.config import get_settings

    monkeypatch.setattr(get_settings(), "ai_emails", "someone-else@example.com")
    page.session_state["email"] = "page@example.com"
    page.run()
    assert not page.exception
    suggest = [b for b in page.button if b.label == "Suggest from job description"]
    assert suggest
    assert all(b.disabled for b in suggest)
