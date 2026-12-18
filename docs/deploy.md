# Deploy

The public site runs on [Streamlit Community Cloud](https://streamlit.io/cloud) with a free
[Neon](https://neon.com) Postgres database. A GitHub Action keeps the database up to date.

| Piece | Where |
| --- | --- |
| App | Streamlit Community Cloud, entrypoint `backend/src/life200/ui/app.py`, installs `requirements.txt` |
| Database | Neon (free: 1 GB storage, sleeps when idle) |
| Daily jobs + migrations | `.github/workflows/cloud.yml` |

## 1. Database (Neon)

1. Create a Neon project (region near your users, e.g. London) and copy its connection string.
2. Put it in `backend/.env.cloud` (git-ignored) as `LIFE200_DATABASE_URL=...`.
3. Create the tables:

   ```bash
   cd backend && env $(cat .env.cloud) uv run alembic upgrade head
   ```

4. Copy the job listings and sponsor register (not your own profile or interviews):

   ```bash
   docker exec life200-db-1 pg_dump -U life200 --data-only -t job_postings -t sponsors life200 \
     | docker exec -i life200-db-1 psql "$(grep LIFE200_DATABASE_URL backend/.env.cloud | cut -d= -f2-)"
   ```

## 2. Daily refresh (GitHub Actions)

Add repository secrets (Settings → Secrets and variables → Actions): `LIFE200_DATABASE_URL`,
`LIFE200_ADZUNA_APP_ID`, `LIFE200_ADZUNA_APP_KEY`, `LIFE200_JOOBLE_TW_KEY`. Then run
**Cloud database** once from the Actions tab. It runs every morning and after migrations merge.

## 3. App (Streamlit Community Cloud)

1. **Create app** → repository `Ynot1996/life200`, branch `main`,
   file `backend/src/life200/ui/app.py`, Python 3.12, pick a custom subdomain.
2. **Advanced settings → Secrets**: paste `backend/.streamlit/secrets.cloud.example.toml`, filled in.

## 4. Google sign-in

In Google Cloud Console → Google Auth Platform:

- **Clients**: add `https://YOUR-APP.streamlit.app/oauth2callback` as an authorised redirect URI.
- **Audience**: publish the app (*In production*), or only listed test users can sign in.
  The app asks only for name and email, which need no Google review.

## Notes

- `requirements.txt` is generated from `backend/uv.lock` with `make requirements`; CI fails if
  it is out of date.
- The AI is limited to `LIFE200_AI_EMAILS` and admins. Everyone else can use everything else.
- A Community Cloud app sleeps after a while without visitors; the first visit wakes it.
