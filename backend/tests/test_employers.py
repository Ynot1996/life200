"""Jobs taken straight from employers' careers pages, with direct links."""

from datetime import date
from typing import Any

import httpx
import pandas as pd
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from life200.cli import _junior_title
from life200.db.models import JobPostingRow, SponsorRow
from life200.services.ingest import save_jobs
from life200.services.jobs_view import open_direct_jobs, prefer_direct
from life200.services.tagging import name_key, tag_jobs
from life200.sources import employers
from life200.sources.employers import countries, fetch_board, fetch_jobs, plain_text, tidy_place


@pytest.mark.parametrize(
    ("place", "expected"),
    [
        ("London, Montreal, Singapore", ["gb", "sg"]),
        ("Remote - UK", ["gb"]),
        ("Cambridge, UK", ["gb"]),
        ("Cambridge, MA", []),
        ("London, Ontario", []),
        ("Sydney, New South Wales", []),
        ("Tokyo, Japan", ["jp"]),
        ("Hsinchu", ["tw"]),
        ("New York", []),
    ],
)
def test_countries(place: str, expected: list[str]) -> None:
    assert countries(place) == expected


def test_place_shows_only_the_part_in_that_country() -> None:
    assert tidy_place("Montreal, London, Singapore", "gb") == "London, UK"
    assert tidy_place("Montreal, London, Singapore", "sg") == "Singapore"
    assert tidy_place("Remote - UK", "gb") == "Remote, UK"


def test_escaped_html_becomes_plain_text() -> None:
    assert plain_text("&lt;p&gt;Fish &amp;amp; chips&lt;/p&gt;&lt;p&gt;Two&lt;/p&gt;") == (
        "Fish & chips\nTwo"
    )


GREENHOUSE: dict[str, Any] = {
    "id": 7,
    "title": "Software Engineer Intern",
    "location": {"name": "London; Singapore"},
    "absolute_url": "https://acme.example/jobs/7",
    "first_published": "2026-09-14T13:36:24-04:00",
}
LEVER = {
    "id": "a",
    "text": "Junior Developer",
    "categories": {"location": "London, United Kingdom"},
    "hostedUrl": "https://jobs.lever.co/acme/a",
    "createdAt": 1786469891368,
    "descriptionPlain": "Build things",
    "lists": [{"content": "<li>Python</li>"}],
}
ASHBY = {
    "id": "b",
    "title": "Graduate Analyst",
    "location": "Paris",
    "secondaryLocations": [{"location": "London"}],
    "isListed": True,
    "publishedAt": "2026-11-19T11:41:47.810+00:00",
    "jobUrl": "https://jobs.ashbyhq.com/acme/b",
    "descriptionPlain": "Analyse things",
}


def _answer(request: httpx.Request) -> httpx.Response:
    url = str(request.url)
    if "broken" in url:
        return httpx.Response(404)
    if url.endswith("/jobs/7"):
        return httpx.Response(200, json={**GREENHOUSE, "content": "&lt;p&gt;Hello&lt;/p&gt;"})
    if "greenhouse" in url:
        senior = {**GREENHOUSE, "id": 8, "title": "Senior Engineer"}
        abroad = {**GREENHOUSE, "id": 9, "location": {"name": "New York"}}
        return httpx.Response(200, json={"jobs": [GREENHOUSE, senior, abroad]})
    if "lever" in url:
        return httpx.Response(200, json=[LEVER])
    return httpx.Response(200, json={"jobs": [ASHBY, {**ASHBY, "id": "c", "isListed": False}]})


def _http() -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(_answer))


def test_greenhouse_gives_one_job_per_country_with_the_direct_link() -> None:
    jobs = fetch_board(_http(), "greenhouse", "acme", "Acme", _junior_title)
    assert [(j.country, j.location) for j in jobs] == [("gb", "London, UK"), ("sg", "Singapore")]
    assert len({j.source_id for j in jobs}) == 2
    assert {j.url for j in jobs} == {"https://acme.example/jobs/7"}
    assert jobs[0].description == "Hello"
    assert jobs[0].posted_at is not None


def test_lever_and_ashby() -> None:
    (lever,) = fetch_board(_http(), "lever", "acme", "Acme", _junior_title)
    assert (lever.title, lever.description) == ("Junior Developer", "Build things\nPython")
    (ashby,) = fetch_board(_http(), "ashby", "acme", "Acme", _junior_title)  # unlisted one skipped
    assert (ashby.location, ashby.url) == ("London, UK", "https://jobs.ashbyhq.com/acme/b")


def test_legal_name_is_used_for_the_sponsor_register(db_session: Session) -> None:
    db_session.add(
        SponsorRow(
            name="Roofoods Ltd t/a Deliveroo",
            name_key=name_key("Roofoods Ltd t/a Deliveroo"),
            rating="A",
            route="Skilled Worker",
            register_date=date(2026, 12, 18),
        )
    )
    save_jobs(db_session, fetch_board(_http(), "lever", "acme", "Deliveroo", _junior_title))
    tag_jobs(db_session)
    job = db_session.scalars(select(JobPostingRow)).one()
    assert (job.company, job.sponsor_status) == ("Deliveroo", "licensed")


def test_one_unreadable_employer_does_not_stop_the_rest(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(employers.time, "sleep", lambda _: None)
    monkeypatch.setattr(
        employers, "BOARDS", {"lever": {"acme": "Acme"}, "ashby": {"broken": "Broken Ltd"}}
    )
    jobs, unread = fetch_jobs(_junior_title, _http())
    assert [j.company for j in jobs] == ["Acme"]
    assert unread == ["Broken Ltd"]


def _table(rows: list[tuple[str, str, str, str]]) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=["Source", "Company", "Title", "Last seen"])
    df["Last seen"] = pd.to_datetime(df["Last seen"], utc=True)
    return df.assign(Market="gb")


def test_closed_employer_jobs_are_hidden() -> None:
    df = _table(
        [
            ("employer", "Acme", "Open", "2026-12-20"),
            ("employer", "Acme", "Closed", "2026-12-10"),
            ("adzuna", "Other", "Old ad", "2026-12-01"),  # boards keep their own rules
        ]
    )
    assert list(open_direct_jobs(df)["Title"]) == ["Open", "Old ad"]


def test_the_direct_copy_replaces_the_job_boards() -> None:
    df = _table(
        [
            ("adzuna", "Acme Ltd", "Software Engineer - Intern", "2026-12-20"),
            ("employer", "Acme", "Software Engineer Intern", "2026-12-20"),
            ("adzuna", "Acme Ltd", "Data Intern", "2026-12-20"),
        ]
    )
    kept = prefer_direct(df)
    assert list(zip(kept["Source"], kept["Title"], strict=True)) == [
        ("employer", "Software Engineer Intern"),
        ("adzuna", "Data Intern"),
    ]
