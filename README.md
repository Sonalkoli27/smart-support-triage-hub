# Smart Support Triage Hub

Smart Support Triage Hub helps organize customer inquiries in one place. It categorizes and prioritizes messages, suggests replies, and provides a dashboard for tracking their status.

## Features

- Submit support inquiries with an email address or phone number.
- Categorize each inquiry and assign an urgency.
- Generate a short summary and suggested reply with an AI provider.
- Browse, search, filter, and update inquiries from the dashboard.
- Save inquiries to SQLite locally or PostgreSQL in a hosted deployment.
- Continue saving inquiries with a manual-review classification if AI is unavailable.

## Technologies

- **Backend:** Python and Flask
- **Frontend:** HTML, CSS, Bootstrap 5, and JavaScript
- **Database:** SQLite by default; PostgreSQL supported via Psycopg
- **AI triage:** Google Gemini, with optional Groq backup

## Installation

Clone the repository and enter the project directory:

```powershell
git clone https://github.com/Sonalkoli27/smart-support-triage-hub.git
cd smart-support-triage-hub
```

Create and activate a virtual environment, then install dependencies:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Run the application:

```powershell
python run.py
```

Open the inquiry form at <http://127.0.0.1:5000> or the dashboard at <http://127.0.0.1:5000/dashboard>.

By default, the app uses a local SQLite database at `instance/inquiries.sqlite3` and creates its table automatically. AI API keys are optional; without one, inquiries are saved for manual review. To configure Gemini or Groq, copy `.env.example` to `.env` and add the relevant key. For PostgreSQL, set `DATABASE_URL` to a valid connection URL; the application creates the schema automatically on first connection. You can also apply [`schema.sql`](schema.sql) manually.

## Tests

```powershell
python -m unittest discover -s tests -v
```

## Author

**Sonal Koli**

GitHub: [Sonalkoli27](https://github.com/Sonalkoli27)
