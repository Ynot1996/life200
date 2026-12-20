"""The welcome step on Find jobs: choices, job types, and how they filter the list."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import life200
from life200.services.jobs_view import COLUMNS
from life200.services.roles import role_group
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
    choices = Choices(markets=("gb", "sg"), visa="yes", roles=("data",))
    assert from_query(choices.as_query()) == choices
    assert from_query({}) is None
    assert from_query({"all": "1"}) == Choices()
    # Unknown values from a hand-edited link are dropped, not trusted.
    assert from_query({"m": "gb,xx", "visa": "maybe", "r": "nope"}) == Choices(markets=("gb",))


def test_needing_a_visa_hides_uk_employers_that_cannot_sponsor() -> None:
    assert "not_found" not in Choices(visa="yes").sponsor_statuses()
    assert "not_found" in Choices(visa="no").sponsor_statuses()
    assert "training" not in Choices().sponsor_statuses()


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
        ]
    )
    jobs["Type"] = jobs["Title"].map(role_group)
    monkeypatch.setattr(common, "junior_jobs", lambda: jobs)
    at = AppTest.from_file(str(PAGE), default_timeout=30)
    at.run()
    return at


def _shown(at: AppTest) -> list[str]:
    return list(at.dataframe[0].value["Company"])


def test_first_visit_shows_the_welcome_step(page: AppTest) -> None:
    assert page.title[0].value == "Welcome to Life200"
    assert not page.dataframe


def test_skip_shows_everything(page: AppTest) -> None:
    page.button(key="FormSubmitter:welcome-Skip, show me everything").click().run()
    assert sorted(_shown(page)) == ["Company 1", "Company 2", "Company 3", "Company 4"]
    assert page.query_params == {"all": "1"}


def test_choices_filter_the_list(page: AppTest) -> None:
    page.radio[0].set_value("yes")
    page.button_group[0].set_value(["gb"])
    page.button_group[1].set_value(["software"])
    page.button(key="FormSubmitter:welcome-Show my jobs").click().run()
    # UK, sponsors only, software only.
    assert _shown(page) == ["Company 1"]
    assert page.metric[0].value == "1 / 3"  # matching / all jobs in the chosen countries


def test_long_lists_come_in_pages(monkeypatch: pytest.MonkeyPatch) -> None:
    jobs = pd.DataFrame([_job(n, "Junior Python Developer", "gb", "licensed") for n in range(25)])
    jobs["Type"] = jobs["Title"].map(role_group)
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
