# Life200

[![CI](https://github.com/Ynot1996/life200/actions/workflows/ci.yml/badge.svg)](https://github.com/Ynot1996/life200/actions/workflows/ci.yml)

Life200 is a job-search and application assistant for international applicants looking for
junior and intern roles in the UK, Singapore, Japan and Taiwan. Every day it collects jobs from
employers' own careers pages and job boards, checks them against each market's visa and
eligibility rules, and uses an LLM to draft tailored CVs, cover letters and interview answers
from the user's own profile.

**Live demo:** [life200.streamlit.app](https://life200.streamlit.app). Search is open to everyone;
sign in with Google for the rest. AI writing is invite-only on the demo.

## Features

- **Job search:** public, no account needed. A short guided setup (country, visa, field, level)
  sets the filters; the list has multi-rule sorting and new, seen and applied marks.
- **Direct links:** jobs from about 130 employers' careers pages link to the employer's own
  application page, replace job-board copies and are hidden once the employer closes them.
- **Visa and eligibility rules:** UK employers matched to the Home Office sponsor register,
  Singapore Employment Pass salaries, Japanese language and Taiwan university requirements.
- **Profile:** import a CV, review each extracted item before it is saved, and undo changes.
- **Matching:** jobs ranked against the user's profile with TF-IDF.
- **Tailored documents:** an editable CV and cover letter for each job, with Word export.
- **Interview prep:** question bank by category, interview rounds, real questions asked, and
  AI-drafted answers with versions.
- **Application tracker:** every application and its status in one place.
- **Schedule:** applied days and interview rounds on one calendar; click a day to see and edit
  its details.
- **Admin:** site status, AI usage costs and links to the hosting services.

The LLM is told to use only facts from the profile. A deterministic check then flags any
number, email or link in a draft that is not in the source material. Users review and submit
every application themselves.

## Tech stack

| Area | Technology |
|---|---|
| App | Python 3.12, Streamlit, Google sign-in (OpenID Connect) |
| Data | PostgreSQL 16, SQLAlchemy 2, Alembic, pandas |
| Matching | scikit-learn, RapidFuzz |
| AI | Gemini API with model fallback; Claude API optional |
| Job sources | Employer boards (Greenhouse, Lever, Ashby), Adzuna, Japan Dev, Jooble |
| Visa data | UK Home Office register of licensed sponsors |
| Quality | pytest, mypy (strict), Ruff, pre-commit, GitHub Actions |
| Hosting | Streamlit Community Cloud, Neon Postgres, daily data refresh on GitHub Actions |

## Getting started

Requires [uv](https://docs.astral.sh/uv/), Docker and Make.

```bash
git clone https://github.com/Ynot1996/life200.git
cd life200
cp .env.example .env    # add your API keys
make install            # install dependencies
make up                 # start the database
make migrate            # create the tables
make refresh            # download jobs and the sponsor register
make app                # open http://localhost:8501
```

See [docs/setup.md](docs/setup.md) for API keys and Google sign-in.

## Development

```bash
make check              # lint, type check and tests, with the database running
make requirements       # after changing dependencies: regenerate requirements.txt for hosting
```

```
backend/src/life200/
├── domain/      core models
├── services/    business logic: tagging, matching, tailoring, interview prep, schedule
├── sources/     employer boards, job platforms and the sponsor register
├── db/          tables and sessions
├── ui/          Streamlit app
├── api/         FastAPI health endpoint
└── cli.py       data refresh and admin commands
```

## Documentation

- [Setup](docs/setup.md)
- [Deploy](docs/deploy.md)
- [Architecture](docs/architecture.md)
- [Roadmap](ROADMAP.md)
