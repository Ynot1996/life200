# Setup

## API keys

Set these in `.env`, which is git-ignored.

| Variable | Used for |
|---|---|
| `LIFE200_ADZUNA_APP_ID`, `LIFE200_ADZUNA_APP_KEY` | UK and Singapore jobs. Required by `make refresh`. |
| `LIFE200_JOOBLE_TW_KEY` | Taiwan jobs. Request it at tw.jooble.org/api/about, because Jooble keys only work on the site that issued them. Without it, Taiwan is skipped. |
| `LIFE200_GEMINI_API_KEY` | AI features. Free keys are available from aistudio.google.com. On the free tier, Google may use what you send to improve its products. |
| `LIFE200_ANTHROPIC_API_KEY` | Optional. When set, Claude is used first and Gemini is the backup. |

`LIFE200_GEMINI_MODEL` and `LIFE200_CLAUDE_MODEL` override the default models.

## Google sign-in

1. Create a project at console.cloud.google.com.
2. Open **Google Auth Platform**, click **Get started**, and enter the app name and your email.
   Choose **External** for the audience.
3. Under **Audience**, add your Google email as a test user. Only test users can sign in until
   the app is published.
4. Under **Clients**, create a **Web application** client with this authorised redirect URI:
   `http://localhost:8501/oauth2callback`
5. Copy `backend/.streamlit/secrets.example.toml` to `backend/.streamlit/secrets.toml`, fill in
   the client ID, client secret and a random cookie secret, then restart the app.

A deployed app needs its public address added as a second redirect URI, and `redirect_uri` in
its secrets set to the same address. See [deploy.md](deploy.md).

## Admin account

An admin can sign in with a password and see the AI costs page:

```bash
make admin EMAIL=you@example.com
```

## Job data limits

- A UK sponsor licence means an employer can sponsor, not that it will for a given role.
- Adzuna shortens job descriptions, so some requirements can be missed.
- Employers are listed in `backend/src/life200/sources/employers.py`. To add one that uses
  Greenhouse, Lever or Ashby, add its board token and name there.
- Japan Dev returns its 60 newest jobs per refresh, and few of them are junior.
- Most Singapore ads have no salary, so Employment Pass eligibility is often unknown.
