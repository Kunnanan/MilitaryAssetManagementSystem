# Fieldline | Military Asset Management

A responsive asset ledger for tracking stock, purchases, inter-base transfers, assignments and expenditure. The starter stack is React + Vite on Vercel, FastAPI on Render, and Render PostgreSQL.

## Deploy

1. Push this repository to GitHub.
2. In Render, create a PostgreSQL database and a **Blueprint** from this repository. `render.yaml` creates the API and connects `DATABASE_URL` automatically.
3. Set the API service's `CORS_ORIGINS` to your Vercel URL (comma-separated if needed), then deploy.
4. Import the repository in Vercel with root directory `frontend`; set `VITE_API_URL` to the Render API URL (for example `https://fieldline-api.onrender.com/api`).
5. Sign in with demo credentials below. Change `SECRET_KEY` and demo credentials before production use.

Local development: run the API with `cd backend; python -m venv .venv; .\.venv\Scripts\Activate.ps1; pip install -r requirements.txt; uvicorn app.main:app --reload`. Run the frontend with `cd frontend; npm install; npm run dev`. Without `VITE_API_URL`, the UI uses its built-in demo data.

## Demo users

- Admin: `admin@fieldline.local` / `Fieldline123!`
- Base Commander (North Base): `commander@fieldline.local` / `Fieldline123!`
- Logistics Officer: `logistics@fieldline.local` / `Fieldline123!`

## Design notes

PostgreSQL is a relational fit for auditable stock movements: equipment, bases, accounts, and transactions have stable foreign-key relationships, and each operation can commit atomically. A single append-only ledger records purchases, transfers, assignments, and expenditure. Balances are derived from ledger entries instead of being silently overwritten. Render's managed PostgreSQL keeps deployment simple; Vercel serves the static React app.

The API provides JWT login, role/base-scoped authorization, dashboard summaries, purchase/transfer/assignment endpoints, history, and audit records. Admins see all bases; commanders are scoped to their assigned base; logistics officers can record purchases and transfers. Demo initialization is enabled by default for a fresh database; set `SEED_DEMO=false` to disable it. This is an initial framework: configure managed secrets, TLS, backups, and organization-specific security review before operational use.
