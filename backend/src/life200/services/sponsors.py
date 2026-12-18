"""Store the sponsor register in the database (replacing the previous copy)."""

from collections.abc import Sequence
from datetime import date

from sqlalchemy import delete
from sqlalchemy.orm import Session

from life200.db.models import SponsorRow
from life200.services.tagging import name_key
from life200.sources.sponsor_register import Sponsor

COLUMNS = ("name", "name_key", "town", "county", "rating", "route", "register_date")


def replace_register(session: Session, sponsors: Sequence[Sponsor], register_date: date) -> int:
    """Swap in a new register. Uses COPY, which streams every row in one go: row-by-row
    inserts take hours when the database is far away (GitHub's servers to Neon in London)."""
    session.execute(delete(SponsorRow))
    cursor = session.connection().connection.driver_connection.cursor()  # type: ignore[union-attr]
    with cursor.copy(f"COPY sponsors ({', '.join(COLUMNS)}) FROM STDIN") as copy:
        for s in sponsors:
            copy.write_row(
                (s.name, name_key(s.name), s.town, s.county, s.rating, s.route, register_date)
            )
    return len(sponsors)
