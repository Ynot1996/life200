"""Helpers for the Find jobs list: salary text, town, sorting, and seen/applied marks."""

import math

import pandas as pd
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from life200.db.models import ApplicationRow, JobSeenRow

CURRENCY = {"gb": "£", "sg": "S$", "jp": "¥", "tw": "NT$"}
MONTHLY = {"tw"}  # Taiwan ads give monthly pay
# Rough rates to compare pay across countries when sorting. Only the order matters.
TO_GBP = {"gb": 1.0, "sg": 0.58, "jp": 0.0052, "tw": 0.024}

SPONSOR_ORDER = ["licensed", "likely", "agency", "unknown", "not_found", "training", "not_uk"]
SORTS = {  # label: (column, ascending)
    "Company site first": ("_direct", False),
    "Newest": ("Posted", False),
    "Highest pay": ("_pay_gbp", False),
    "Company A-Z": ("_company", True),
    "Sponsor first": ("_sponsor_rank", True),
    "Country": ("Market", True),
}


def _short(value: float) -> str:
    """32000 -> 32k, 5200000 -> 5.2M, 12.5 -> 12.50."""
    if value >= 1_000_000:
        return f"{value / 1_000_000:.1f}M".replace(".0M", "M")
    if value >= 1_000:
        return f"{value / 1_000:.0f}k"
    return f"{value:.2f}".removesuffix(".00")


def _number(value: object) -> float | None:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return None if math.isnan(number) or number == 0 else number  # 0 means "not given"


def is_estimate(flag: object) -> bool:
    """True only for a real yes: missing values (None, NaN) are not estimates."""
    if hasattr(flag, "item"):  # a numpy value from a pandas column
        flag = flag.item()
    return flag is True


def salary_text(low: object, high: object, country: str, estimated: object) -> str:
    """One readable salary: "£25k-£45k", "£30k", "~£40k (estimate)", or ""."""
    lo, hi = _number(low), _number(high)
    if lo is None and hi is None:
        return ""
    sign = CURRENCY.get(country, "")
    lo = lo or hi
    hi = hi or lo
    assert lo is not None
    assert hi is not None
    if _short(lo) == _short(hi):
        text = f"{sign}{_short(lo)}"
    else:
        text = f"{sign}{_short(lo)}-{sign}{_short(hi)}"
    if hi < 1_000:  # pay this small is per hour
        text += " an hour"
    elif country in MONTHLY:
        text += " a month"
    if is_estimate(estimated):
        text = f"~{text} (estimate)"
    return text


def town(location: object) -> str:
    """'Leicester, Leicestershire' -> 'Leicester'. Country-only locations become ''."""
    if not isinstance(location, str):
        return ""
    first = location.split(",")[0].strip()
    return "" if first.upper() in {"UK", "SINGAPORE", "JAPAN", "TAIWAN"} else first


def sort_jobs(df: pd.DataFrame, picks: list[str]) -> pd.DataFrame:
    """Sort by each picked rule in order: the first decides, the next breaks ties."""
    picks = [p for p in picks if p in SORTS] or ["Newest"]
    helper = df.assign(
        _direct=df["Source"] == "employer",
        _pay_gbp=df["Pay per year"].astype(float) * df["Market"].map(TO_GBP),
        _company=df["Company"].fillna("").str.casefold(),
        _sponsor_rank=df["Sponsor"].map({s: i for i, s in enumerate(SPONSOR_ORDER)}),
    )
    columns = [SORTS[p][0] for p in picks]
    ascending = [SORTS[p][1] for p in picks]
    ordered = helper.sort_values(columns, ascending=ascending, na_position="last", kind="stable")
    return ordered.drop(columns=["_direct", "_pay_gbp", "_company", "_sponsor_rank"])


def seen_job_ids(session: Session, user_id: int) -> set[int]:
    return set(session.scalars(select(JobSeenRow.job_id).where(JobSeenRow.user_id == user_id)))


def mark_seen(session: Session, user_id: int, job_id: int) -> None:
    stmt = insert(JobSeenRow).values(user_id=user_id, job_id=job_id).on_conflict_do_nothing()
    session.execute(stmt)


def applied_job_ids(session: Session, user_id: int) -> set[int]:
    """Jobs the user has applied to (any status past draft)."""
    return set(
        session.scalars(
            select(ApplicationRow.job_id).where(
                ApplicationRow.user_id == user_id, ApplicationRow.status != "draft"
            )
        )
    )
