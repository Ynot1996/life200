"""Figures for the admin page: how fresh the data is and how many people use the site."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from life200.db.models import JobPostingRow, SponsorRow, UserRow


@dataclass(frozen=True)
class SiteStatus:
    jobs: int
    newest_job: datetime | None  # when the last new job was saved
    sponsor_register: date | None
    users: int
    active_users: int  # signed in during the last 7 days


def site_status(session: Session, now: datetime | None = None) -> SiteStatus:
    week_ago = (now or datetime.now(UTC)) - timedelta(days=7)
    return SiteStatus(
        jobs=session.scalar(select(func.count()).select_from(JobPostingRow)) or 0,
        newest_job=session.scalar(select(func.max(JobPostingRow.first_seen))),
        sponsor_register=session.scalar(select(func.max(SponsorRow.register_date))),
        users=session.scalar(select(func.count()).select_from(UserRow)) or 0,
        active_users=session.scalar(
            select(func.count()).select_from(UserRow).where(UserRow.last_login_at >= week_ago)
        )
        or 0,
    )
