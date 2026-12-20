# Smart Support & Lead Triage Hub

A full-stack web app where a customer message is submitted, **triaged by an LLM** (category, urgency, summary, suggested reply), **saved to a real database**, and managed from a live dashboard.

**Live demo:** `https://YOUR-APP.onrender.com` &nbsp;|&nbsp; **Dashboard:** `/dashboard`

## Features

- Clean inquiry form (name, email **or** phone, message) with client + server validation, plus one-click sample messages for quick testing.
- LLM triage returns strict JSON: `category` (Sales, Support, Appointment, Billing, Spam), `urgency` (Low/Medium/High), `summary`, `suggested_reply`.
- **Never crashes on AI failure.** Timeout, rate limit (429), HTTP error, malformed or schema-invalid JSON → the inquiry is still saved with `category: "Needs Manual Review"`, `urgency: "Medium"`, and the error is logged (no keys or customer text in logs).
- Dashboard inbox: category, urgency, summary, suggested reply (with copy button), status toggle (New / Reviewed / Resolved), search + category/urgency/status filters, live counters, 20-second auto-refresh.
- PostgreSQL persistence (Supabase/Neon) with automatic table creation; SQLite for local development.
- Responsive UI (works on mobile), served by Flask + Bootstrap 5 (bundled locally, no CDN needed).

## Tech stack

| Layer | Choice |
|---|---|
| Frontend | HTML, CSS (custom theme), Bootstrap 5, vanilla JavaScript |
| Backend | Python 3.12, Flask, Gunicorn (REST JSON API) |
| Database | PostgreSQL (Supabase / Neon) via Psycopg 3 — SQLite fallback locally |
| LLM | Google Gemini Flash (`gemini-2.5-flash`, then `gemini-2.0-flash`), optional Groq (Llama 3.3) as a backup |
| Hosting | Render (single service serves UI + API) |

## Architecture

```
Browser ──► Flask  ──► validate input
 (form &       │
 dashboard)    ├──► ai_service.triage_inquiry()
               │       Gemini model 1 → Gemini model 2 → Groq (optional) → safe fallback
               │       (schema-constrained JSON, validated before use)
               └──► database.py ──► PostgreSQL / SQLite   (parameterised SQL)
```

The AI layer *never raises*: every failure path returns the fallback triage so the customer's message is always stored. Only a database outage returns `503`, because the app must not claim a message was saved when it was not.

## Folder structure

```text
app/
  routes/api.py            REST endpoints + request validation
  services/ai_service.py   LLM calls, JSON validation, provider fallback chain
  services/database.py     PostgreSQL / SQLite access, auto schema creation
  static/css|js|vendor/    Theme, page scripts, bundled Bootstrap
  templates/               base, submit form, dashboard
tests/test_api.py          23 unit/integration tests
schema.sql                 Table definition (also auto-applied on start)
render.yaml                Render deployment blueprint
.env.example               Required environment variables (no secrets)
run.py                     App entry point
```

## Run locally

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                    # then add GEMINI_API_KEY
python run.py                                           # http://127.0.0.1:5000
```

Leave `DATABASE_URL` empty to use a local SQLite file (`instance/inquiries.sqlite3`). Without any API key the app still works and uses the manual-review fallback.

Get a free Gemini key at <https://aistudio.google.com/app/apikey> (optional free Groq key: <https://console.groq.com>).

### Tests

```bash
python -m unittest discover -s tests -v
```

## API

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/health` | Database connectivity check |
| `POST` | `/api/inquiries` | Validate → triage with LLM → save |
| `GET` | `/api/inquiries` | List; optional `status`, `category`, `urgency`, `search` |
| `GET` | `/api/inquiries/<uuid>` | Fetch one |
| `PATCH` | `/api/inquiries/<uuid>` | Body `{"status": "New" \| "Reviewed" \| "Resolved"}` |

```json
POST /api/inquiries
{ "name": "Jordan Lee", "email": "jordan@example.com", "phone": "", "message": "Could I book an appointment next week?" }
```

Responses are `{ "success": true, "data": ... }` or `{ "success": false, "error": "..." }`.

## Deploy (free tier)

1. **Database:** create a free project on [Supabase](https://supabase.com) → *Project Settings → Database → Connection string* (use the **Session pooler** URI). Replace `[YOUR-PASSWORD]`. The table is created automatically on first request (or paste `schema.sql` into the SQL editor).
2. **Push to GitHub** (`.env` is git-ignored).
3. **Render:** *New → Blueprint* (or Web Service) → select the repo. Set environment variables `DATABASE_URL`, `GEMINI_API_KEY` (and optionally `GROQ_API_KEY`).
4. Open `https://<service>.onrender.com/api/health` → should return `{"status":"ok"}`, then test a submission and refresh `/dashboard`.

> Render's free tier sleeps after inactivity; the first request can take ~30-50 s to wake up.

## Notes & limitations

- The dashboard has no login (demo scope). Add authentication before using real customer data.
- Gemini free tier is rate limited; hitting the limit simply produces a "Needs Manual Review" record.
