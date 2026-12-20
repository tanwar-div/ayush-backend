# KharchIQ API

FastAPI + SQLAlchemy backend. Needs Postgres in production. The Render setup below creates the
database for you; Vercel + Neon is also supported (see the end).

## Deploy on Render (recommended)

1. Push this folder to GitHub, with `render.yaml` at the top level of the repo.
2. Render dashboard -> **New -> Blueprint** -> pick the repo and the branch you pushed -> **Apply**.
   Render creates a Postgres database (`kharchiq-db`) and the web service (`kharchiq-api`), connects
   them through `DATABASE_URL`, and generates `KHARCHIQ_BRAND_TOKEN` and `KHARCHIQ_ADMIN_TOKEN`.
3. Wait for the service to show **Live**, then open `https://<your-service>.onrender.com/health`.
   It should return `{"status":"ok"}`. `/docs` lists every endpoint.
4. Tokens: service -> **Environment** -> reveal `KHARCHIQ_BRAND_TOKEN` and `KHARCHIQ_ADMIN_TOKEN`.
5. Optional variables, added in the same place (see `.env.example`): `GOOGLE_WEB_CLIENT_ID`,
   `CASHFREE_APP_ID`, `CASHFREE_SECRET_KEY`, `CASHFREE_PAYOUT_APP_ID`, `CASHFREE_PAYOUT_SECRET_KEY`,
   `KHARCHIQ_CONSUMER_TOKEN`. Replace `KHARCHIQ_ORIGINS=*` with your frontend URL(s) before launch.

Keeping an existing manual Render service instead? Create a Render Postgres in the same region, set
`DATABASE_URL` on the service to its **Internal Database URL**, add the two tokens, then redeploy.

Free plan limits: the web service sleeps after 15 idle minutes (the next request takes about a minute),
and the free database expires after 30 days. Use paid plans for real users.

## Check it works

```bash
pip install requests
BASE_URL=https://<your-service>.onrender.com \
BRAND_TOKEN=<brand token> ADMIN_TOKEN=<admin token> python test_api.py
```

Open `/health` in a browser first so a sleeping free service is awake. Without the tokens it still
runs the public and consumer checks.

## Run locally

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload          # no DATABASE_URL set: uses a local SQLite file
python -m unittest tests.test_workflows
```

Or with Docker: `docker build -t kharchiq . && docker run -p 8000:8000 kharchiq`.

## Vercel + Neon (alternative)

Import the repo in Vercel, add a Neon database under Storage (Singapore), add the same environment
variables, and redeploy. Vercel limits request bodies to 4.5 MB, so compress images before upload.

## Notes

- Without any database URL, local runs use SQLite, while Render and Vercel answer every request with a
  503 message that says to set `DATABASE_URL`, because they have no persistent disk.
- Tables are created at startup with `create_all`, which only adds missing tables. Use a migration
  tool such as Alembic if you change columns later.
- Cashfree calls go to the sandbox (`sandbox.cashfree.com` is hardcoded in `app/payments.py`).
  Change it before taking real money.
