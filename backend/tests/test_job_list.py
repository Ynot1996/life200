"""Find jobs list helpers: salary text, town, sorting, and seen/applied marks."""

from datetime import UTC, datetime

import numpy as np
import pandas as pd
import pytest
from sqlalchemy.orm import Session

from life200.db.models import JobPostingRow, UserRow
from life200.services.applications import set_status
from life200.services.job_list import (
    applied_job_ids,
    is_estimate,
    mark_seen,
    salary_text,
    seen_job_ids,
    sort_jobs,
    town,
)


@pytest.mark.parametrize(
    ("low", "high", "country", "estimated", "text"),
    [
        (25000, 45000, "gb", False, "£25k-£45k"),
        (29733, 29733, "gb", False, "£30k"),
        (40053.87, 40053.87, "gb", True, "~£40k (estimate)"),
        (40053.87, 40053.87, "gb", np.True_, "~£40k (estimate)"),
        (None, None, "sg", None, ""),
        (float("nan"), float("nan"), "gb", None, ""),
        (0, 5734, "gb", False, "£6k"),
        (3600, 4200, "sg", False, "S$4k"),
        (12.5, 12.5, "gb", False, "£12.50 an hour"),
        (5_000_000, 7_500_000, "jp", False, "¥5M-¥7.5M"),
        (35000, 40000, "tw", False, "NT$35k-NT$40k a month"),
    ],
)
def test_salary_text(low: object, high: object, country: str, estimated: object, text: str) -> None:
    assert salary_text(low, high, country, estimated) == text


def test_is_estimate_ignores_missing_values() -> None:
    assert not is_estimate(None)
    assert not is_estimate(float("nan"))
    assert is_estimate(True)


@pytest.mark.parametrize(
    ("location", "expected"),
    [
        ("Leicester, Leicestershire", "Leicester"),
        ("London, UK", "London"),
        ("UK", ""),
        ("Singapore", ""),
        (None, ""),
    ],
)
def test_town(location: object, expected: str) -> None:
    assert town(location) == expected


def test_sort_by_several_rules_in_order() -> None:
    day1, day2 = datetime(2026, 12, 19, tzinfo=UTC), datetime(2026, 12, 20, tzinfo=UTC)
    jobs = pd.DataFrame(
        {
            "Job id": [1, 2, 3, 4],
            "Posted": [day1, day2, day2, day1],
            "Pay per year": [50000.0, 30000.0, 40000.0, None],
            "Market": ["gb", "gb", "gb", "gb"],
            "Company": ["b", "a", "c", "d"],
            "Sponsor": ["licensed"] * 4,
            "Source": ["adzuna", "adzuna", "adzuna", "employer"],
        }
    )
    assert list(sort_jobs(jobs, ["Newest", "Highest pay"])["Job id"]) == [3, 2, 1, 4]
    assert list(sort_jobs(jobs, ["Highest pay", "Newest"])["Job id"]) == [1, 3, 2, 4]
    assert list(sort_jobs(jobs, ["Company A-Z"])["Job id"]) == [2, 1, 3, 4]
    assert list(sort_jobs(jobs, ["Company site first", "Newest"])["Job id"]) == [4, 2, 3, 1]
    assert list(sort_jobs(jobs, [])["Job id"]) == [2, 3, 1, 4]  # newest by default


def test_pay_is_compared_across_currencies() -> None:
    jobs = pd.DataFrame(
        {
            "Job id": [1, 2],
            "Posted": [None, None],
            "Pay per year": [40000.0, 3_000_000.0],  # £40k vs ¥3M (about £16k)
            "Market": ["gb", "jp"],
            "Company": ["a", "b"],
            "Sponsor": ["licensed", "not_uk"],
            "Source": ["adzuna", "adzuna"],
        }
    )
    assert list(sort_jobs(jobs, ["Highest pay"])["Job id"]) == [1, 2]


def test_seen_and_applied_marks(db_session: Session) -> None:
    user = UserRow(email="seen@example.com", password_hash="x")
    jobs = [
        JobPostingRow(source="t", source_id=str(n), title="Junior", url="https://x", raw={})
        for n in range(3)
    ]
    db_session.add_all([user, *jobs])
    db_session.flush()

    mark_seen(db_session, user.id, jobs[0].id)
    mark_seen(db_session, user.id, jobs[0].id)  # twice is fine
    assert seen_job_ids(db_session, user.id) == {jobs[0].id}

    set_status(db_session, user.id, jobs[1].id, "draft")
    set_status(db_session, user.id, jobs[2].id, "applied")
    assert applied_job_ids(db_session, user.id) == {jobs[2].id}
