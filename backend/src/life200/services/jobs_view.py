"""Read saved jobs as a pandas table for the Streamlit app."""

import pandas as pd
from sqlalchemy import Engine, select

from life200.db.models import JobPostingRow
from life200.services.tagging import name_key
from life200.sources.employers import SOURCE as DIRECT

COLUMNS = {
    "id": "Job id",
    "country": "Market",
    "posted_at": "Posted",
    "title": "Title",
    "company": "Company",
    "location": "Location",
    "salary_min": "Salary from",
    "salary_max": "Salary to",
    "salary_is_predicted": "Salary estimated",
    "sponsor_status": "Sponsor",
    "sponsor_match": "Register name",
    "seniority": "Level",
    "seniority_reason": "Why",
    "salary_year": "Pay per year",
    "market_flags": "Flags",
    "market_notes": "Market notes",
    "category": "Category",
    "source": "Source",
    "url": "Link",
    "description": "Description",
    "last_seen": "Last seen",
}
CLOSED_AFTER = pd.Timedelta(days=2)


def open_direct_jobs(df: pd.DataFrame) -> pd.DataFrame:
    """Drop employers' jobs that are no longer on their careers page.

    An employer's page lists exactly what is open, so a job missing from the latest refreshes
    has closed. The rows stay in the database for people who applied.
    """
    direct = df["Source"] == DIRECT
    newest = df.loc[direct, "Last seen"].max()
    still_open: pd.DataFrame = df[~direct | (df["Last seen"] >= newest - CLOSED_AFTER)]
    return still_open


def prefer_direct(df: pd.DataFrame) -> pd.DataFrame:
    """Drop a job board's copy of a job we also have from the employer."""
    key = (
        df["Market"]
        + "|"
        + df["Company"].fillna("").map(name_key)
        + "|"
        + df["Title"].str.casefold().str.replace(r"[\W_]+", "", regex=True)
    )
    direct = df["Source"] == DIRECT
    return df[direct | ~key.isin(set(key[direct]))]


def load_jobs(engine: Engine) -> pd.DataFrame:
    stmt = select(*(getattr(JobPostingRow, c) for c in COLUMNS)).order_by(
        JobPostingRow.posted_at.desc().nulls_last()
    )
    with engine.connect() as conn:
        df = pd.DataFrame(conn.execute(stmt).mappings().all(), columns=list(COLUMNS))
    for col in ("salary_min", "salary_max", "salary_year"):
        df[col] = pd.to_numeric(df[col])
    df["posted_at"] = pd.to_datetime(df["posted_at"], utc=True)
    df["last_seen"] = pd.to_datetime(df["last_seen"], utc=True)
    return prefer_direct(open_direct_jobs(df.rename(columns=COLUMNS))).reset_index(drop=True)
