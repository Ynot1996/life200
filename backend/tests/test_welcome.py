"""The welcome step on Find jobs: choices, job types, and how they filter the list."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import life200
from life200.services.jobs_view import COLUMNS
from life200.services.roles import FIELDS, ROLE_GROUPS, job_level, role_group
from life200.ui import common
from life200.ui.choices import Choices, from_query

PAGE = Path(life200.__file__).parent / "ui" / "views" / "jobs.py"


@pytest.mark.parametrize(
    ("title", "group"),
    [
        ("Junior Python Developer", "software"),
        ("Trainee Network Engineer", "support"),
        ("Data Centre Support Engineer Apprentice", "support"),
        ("Trainee Cyber Security Analyst", "security"),
        ("Junior QA Analyst", "qa"),
        ("Trainee Ai Engineer", "data"),
        ("Junior Data Engineer", "data"),
        ("Credit Risk Management Internship", "finance"),
        ("Junior Accountant", "finance"),
        ("Associate, Mobile (Android) Developer, Consumer Banking", "software"),
        ("Jr. Mechanical Engineer - Manufacturing", "engineering"),
        ("Marketing Intern (e-Comm)", "marketing"),
        ("Graduate Nurse", "health"),
        ("Sales Intern", "sales"),
        ("Trainee Recruitment Consultant", "people"),
        ("Product Management Intern", "business"),
        ("Workshop Assistant", "other"),
        ("新卒 エンジニア", "software"),
        ("Intern", "other"),
        (None, "other"),
    ],
)
def test_role_group(title: str | None, group: str) -> None:
    assert role_group(title) == group


def test_category_places_vague_titles() -> None:
    assert role_group("Graduate Engineer", "Engineering Jobs") == "engineering"
    assert role_group("Graduate Engineer", "IT Jobs") == "software"
    assert role_group("Graduate Programme", "Accounting & Finance Jobs") == "finance"
    assert role_group("Junior Field Service Engineer", "Engineering Jobs") == "engineering"
    assert role_group("Entry Level IT Field Engineer", "IT Jobs") == "support"
    # A clear title wins over the category.
    assert role_group("Junior Python Developer", "Engineering Jobs") == "software"


def test_choices_round_trip_through_the_address_bar() -> None:
    choices = Choices(markets=("gb", "sg"), visa="yes", roles=("data",), levels=("intern",))
    assert from_query(choices.as_query()) == choices
    assert from_query({}) is None
    assert from_query({"all": "1"}) == Choices()
    # Unknown values from a hand-edited link are dropped, not trusted.
    assert from_query({"m": "gb,xx", "visa": "maybe", "r": "nope"}) == Choices(markets=("gb",))


def test_needing_a_visa_hides_uk_employers_that_cannot_sponsor() -> None:
    assert "not_found" not in Choices(visa="yes").sponsor_statuses()
    assert "not_found" in Choices(visa="no").sponsor_statuses()
    assert "training" not in Choices().sponsor_statuses()
    # The sponsor filter is for UK jobs only, so "Outside UK" is never a choice.
    assert "not_uk" not in Choices(visa="yes").sponsor_statuses()


@pytest.mark.parametrize(
    ("title", "level"),
    [
        ("Software Engineering Intern - Summer 2027", "intern"),
        ("2027 Summer Internship", "intern"),
        ("Year in Industry Placement - Rail", "intern"),
        ("實習 工程師", "intern"),
        ("Junior Python Developer", "junior"),
        ("Graduate Software Engineer", "junior"),
        ("International Graduate Program", "junior"),
    ],
)
def test_job_level(title: str, level: str) -> None:
    assert job_level(title) == level


def _job(n: int, title: str, market: str, sponsor: str) -> dict[str, Any]:
    row: dict[str, Any] = dict.fromkeys(COLUMNS.values())
    row.update(
        {
            "Job id": n,
            "Market": market,
            "Posted": datetime.now(UTC),
            "Title": title,
            "Company": f"Company {n}",
            "Sponsor": sponsor,
            "Level": "junior",
            "Flags": [],
            "Market notes": [],
            "Link": f"https://example.com/{n}",
            "Description": "",
            "Location": "London, UK",
        }
    )
    return row


@pytest.fixture
def page(monkeypatch: pytest.MonkeyPatch) -> AppTest:
    jobs = pd.DataFrame(
        [
            _job(1, "Junior Python Developer", "gb", "licensed"),
            _job(2, "Junior Python Developer", "gb", "not_found"),
            _job(3, "Trainee Data Analyst", "gb", "licensed"),
            _job(4, "Junior Python Developer", "sg", "not_uk"),
            _job(5, "Software Engineering Intern", "gb", "licensed"),
        ]
    )
    jobs["Type"] = jobs["Title"].map(role_group)
    jobs["Level"] = jobs["Title"].map(job_level)
    monkeypatch.setattr(common, "junior_jobs", lambda: jobs)
    at = AppTest.from_file(str(PAGE), default_timeout=30)
    at.run()
    return at


def _shown(at: AppTest) -> list[str]:
    return list(at.dataframe[0].value["Company"])


def _tap(at: AppTest, *keys: str) -> None:
    for key in keys:
        at.button(key=key).click().run()


def _question(at: AppTest) -> str:
    return str(at.header[0].value)


def test_first_visit_shows_the_welcome_step(page: AppTest) -> None:
    assert _question(page) == "Where do you want to work?"
    assert page.button(key="w_next").disabled  # until a country is picked
    assert not page.dataframe


def test_skip_shows_everything(page: AppTest) -> None:
    _tap(page, "w_skip")
    assert sorted(_shown(page)) == [f"Company {n}" for n in range(1, 6)]
    assert page.query_params == {"all": "1"}


def test_choices_filter_the_list(page: AppTest) -> None:
    _tap(page, "w_markets_gb", "w_next")
    assert _question(page) == "Do you need UK visa sponsorship?"
    _tap(page, "w_visa_yes", "w_next", "w_fields_tech")
    page.button_group[0].set_value(["software"]).run()
    _tap(page, "w_next", "w_levels_intern", "w_done")  # untap intern, leaving junior
    # UK, sponsors only, software only, junior only (not the internship).
    assert _shown(page) == ["Company 1"]
    assert page.metric[0].value == "1 / 4"  # matching / all jobs in the chosen countries
    assert page.query_params == {"m": "gb", "visa": "yes", "r": "software", "l": "junior"}


def test_direct_links_only(page: AppTest) -> None:
    jobs = common.junior_jobs()
    jobs["Source"] = "adzuna"
    jobs.loc[jobs["Job id"] == 3, "Source"] = "employer"
    jobs.loc[jobs["Job id"] == 3, "Posted"] = datetime(2026, 1, 1, tzinfo=UTC)  # old, still open
    _tap(page, "w_skip")
    page.toggle(key="f_direct").set_value(True).run()
    assert _shown(page) == ["Company 3"]
    assert list(page.dataframe[0].value["Apply on"]) == ["Company site"]


def test_going_back_keeps_the_subtopics(page: AppTest) -> None:
    _tap(page, "w_markets_sg", "w_next", "w_fields_tech")
    page.button_group[0].set_value(["data", "qa"]).run()
    _tap(page, "w_next", "w_back")
    assert page.button_group[0].value == ["data", "qa"]
    _tap(page, "w_next", "w_done")
    assert page.query_params["r"] == "data,qa"


def test_uk_sponsor_filter_leaves_other_countries_alone(page: AppTest) -> None:
    _tap(page, "w_markets_gb", "w_markets_sg", "w_next", "w_visa_yes", "w_next", "w_next", "w_done")
    # Company 2 is UK and not a sponsor; Company 4 is in Singapore, where it does not apply.
    assert sorted(_shown(page)) == ["Company 1", "Company 3", "Company 4", "Company 5"]
    # Two countries: each one's count is shown under the total.
    assert any("🇸🇬 Singapore 1 / 1" in c.value for c in page.caption)


def test_no_visa_question_or_sponsor_filter_without_the_uk(page: AppTest) -> None:
    _tap(page, "w_markets_sg", "w_next")
    assert _question(page) == "What kind of work?"
    _tap(page, "w_next", "w_done")
    assert not [m for m in page.multiselect if m.label == "UK visa sponsor"]
    # Not asked about a visa, so jobs closed to foreigners start hidden.
    assert next(c for c in page.checkbox if c.label == "Hide citizens/PR-only jobs").value


def test_fields_cover_every_job_type_once() -> None:
    inside = [role for _, _, roles in FIELDS.values() for role in roles]
    assert sorted([*inside, "other"]) == sorted(ROLE_GROUPS)


def test_long_lists_come_in_pages(monkeypatch: pytest.MonkeyPatch) -> None:
    jobs = pd.DataFrame([_job(n, "Junior Python Developer", "gb", "licensed") for n in range(25)])
    jobs["Type"] = jobs["Title"].map(role_group)
    jobs["Level"] = jobs["Title"].map(job_level)
    monkeypatch.setattr(common, "junior_jobs", lambda: jobs)
    at = AppTest.from_file(str(PAGE), default_timeout=30)
    at.query_params["all"] = "1"
    at.run()
    assert len(_shown(at)) == 20
    assert at.dataframe[0].value["Status"].eq("New").all()
    next_page = next(b for b in at.button if b.label == "Next")
    next_page.click().run()
    assert len(_shown(at)) == 5
    assert any("Page 2 of 2" in c.value for c in at.caption)
