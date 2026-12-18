"""One timeline of a user's job hunt: the days they applied and their interview rounds."""

from dataclasses import dataclass
from datetime import date, time

from sqlalchemy import select
from sqlalchemy.orm import Session

from life200.db.models import (
    ApplicationRow,
    InterviewAnswerRow,
    InterviewRoundRow,
    InterviewRow,
    JobPostingRow,
)

APPLIED, INTERVIEW = "applied", "interview"


@dataclass(frozen=True)
class Event:
    day: date | None  # None: an interview round with no date yet
    at: time | None
    kind: str  # APPLIED or INTERVIEW
    company: str
    role: str
    round: str = ""  # interview rounds only
    status: str = ""  # round status, or application status
    interview_id: int | None = None
    round_id: int | None = None
    job_id: int | None = None  # applications tracked in Life200


def _key(e: Event) -> tuple[bool, date, time, str]:
    return (e.day is None, e.day or date.max, e.at or time.min, e.company.casefold())


def events(session: Session, user_id: int) -> list[Event]:
    """Every application and interview round, in date order; undated rounds come last."""
    found: list[Event] = []
    for app, job in session.execute(
        select(ApplicationRow, JobPostingRow)
        .join(JobPostingRow, JobPostingRow.id == ApplicationRow.job_id)
        .where(ApplicationRow.user_id == user_id, ApplicationRow.applied_at.is_not(None))
    ).all():
        assert app.applied_at is not None
        found.append(
            Event(
                app.applied_at.date(),
                None,
                APPLIED,
                job.company or "",
                job.title,
                status=app.status,
                job_id=job.id,
            )
        )
    interviews = {
        i.id: i
        for i in session.scalars(select(InterviewRow).where(InterviewRow.user_id == user_id))
    }
    seen = {(e.company.casefold(), e.day) for e in found}
    for i in interviews.values():
        # An application tracked in Life200 may also have an interview: show that day once.
        if i.applied_on is not None and (i.company.casefold(), i.applied_on) not in seen:
            found.append(Event(i.applied_on, None, APPLIED, i.company, i.role, interview_id=i.id))
    for r in session.scalars(select(InterviewRoundRow).where(InterviewRoundRow.user_id == user_id)):
        i = interviews[r.interview_id]
        found.append(Event(r.on, r.at, INTERVIEW, i.company, i.role, r.name, r.status, i.id, r.id))
    return sorted(found, key=_key)


@dataclass(frozen=True)
class Prep:
    ready: int  # practice questions with an answer
    practice: int
    real: int  # questions they actually asked


def prep(session: Session, user_id: int, round_id: int) -> Prep:
    """How far the user has prepared for one round."""
    rows = list(
        session.scalars(
            select(InterviewAnswerRow).where(
                InterviewAnswerRow.user_id == user_id, InterviewAnswerRow.round_id == round_id
            )
        )
    )
    practice = [r for r in rows if r.kind != "real"]
    return Prep(
        ready=sum(bool(r.answer.strip()) for r in practice),
        practice=len(practice),
        real=len(rows) - len(practice),
    )
