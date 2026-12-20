import logging
import os
import sqlite3
import threading
from datetime import date, datetime
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row

logger = logging.getLogger(__name__)
DEFAULT_SQLITE_PATH = Path(__file__).resolve().parents[2] / "instance" / "inquiries.sqlite3"


class DatabaseError(Exception):
    pass


POSTGRES_SCHEMA = """
CREATE TABLE IF NOT EXISTS inquiries (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL,
    email TEXT,
    phone TEXT,
    message TEXT NOT NULL,
    category TEXT NOT NULL,
    urgency TEXT NOT NULL,
    summary TEXT NOT NULL,
    suggested_reply TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'New'
        CHECK (status IN ('New', 'Reviewed', 'Resolved')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT inquiry_requires_contact CHECK (
        (email IS NOT NULL AND email <> '') OR (phone IS NOT NULL AND phone <> '')
    )
);
CREATE INDEX IF NOT EXISTS inquiries_created_at_idx ON inquiries (created_at DESC);
CREATE INDEX IF NOT EXISTS inquiries_status_idx ON inquiries (status);
"""
_schema_ready = set()
_schema_lock = threading.Lock()


def _ensure_postgres_schema(connection, database_url):
    """Create the table on first use so a fresh Supabase/Neon DB just works."""
    if database_url in _schema_ready:
        return
    with _schema_lock:
        if database_url in _schema_ready:
            return
        connection.execute(POSTGRES_SCHEMA)
        _schema_ready.add(database_url)


def _is_sqlite(database_url):
    return not database_url or database_url.startswith("sqlite:")


def _sqlite_path(database_url):
    if database_url and database_url.startswith("sqlite:///"):
        return Path(database_url.removeprefix("sqlite:///"))
    return Path(os.getenv("SQLITE_PATH", str(DEFAULT_SQLITE_PATH)))


@contextmanager
def _connect(database_url):
    if _is_sqlite(database_url):
        if os.getenv("RENDER_SERVICE_ID"):
            raise DatabaseError("DATABASE_URL must be configured on Render")
        connection = None
        try:
            path = _sqlite_path(database_url)
            path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(path, timeout=10)
            connection.row_factory = sqlite3.Row
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS inquiries (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    email TEXT,
                    phone TEXT,
                    message TEXT NOT NULL,
                    category TEXT NOT NULL,
                    urgency TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    suggested_reply TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'New'
                        CHECK (status IN ('New', 'Reviewed', 'Resolved')),
                    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                    CHECK ((email IS NOT NULL AND email <> '') OR (phone IS NOT NULL AND phone <> ''))
                )
                """
            )
            connection.commit()
            yield connection
            connection.commit()
        except sqlite3.Error as exc:
            if connection:
                connection.rollback()
            logger.error("SQLite operation failed (%s)", type(exc).__name__)
            raise DatabaseError("SQLite operation failed") from exc
        finally:
            if connection:
                connection.close()
        return

    connection = None
    try:
        connection = psycopg.connect(
            database_url,
            sslmode="require",
            row_factory=dict_row,
            connect_timeout=10,
            # Required for Supabase/Neon poolers (pgbouncer transaction mode).
            prepare_threshold=None,
        )
        with connection:
            _ensure_postgres_schema(connection, database_url)
            yield connection
    except psycopg.Error as exc:
        logger.error("PostgreSQL operation failed (%s)", type(exc).__name__)
        raise DatabaseError("PostgreSQL operation failed") from exc
    finally:
        if connection:
            connection.close()


def _query(query, database_url):
    if _is_sqlite(database_url):
        return query.replace("ILIKE", "LIKE").replace("%s", "?")
    return query


def _as_dict(row):
    if row is None:
        return None
    data = dict(row)
    for key, value in data.items():
        if isinstance(value, (datetime, date)):
            data[key] = value.isoformat()
        elif value is not None and key == "id":
            data[key] = str(value)
    return data


def ping_database(database_url):
    with _connect(database_url) as connection:
        connection.execute("SELECT 1")


def create_inquiry(database_url, inquiry, triage):
    values = (
        inquiry["name"],
        inquiry["email"],
        inquiry["phone"],
        inquiry["message"],
        triage["category"],
        triage["urgency"],
        triage["summary"],
        triage["suggested_reply"],
    )
    try:
        with _connect(database_url) as connection:
            if _is_sqlite(database_url):
                inquiry_id = str(uuid4())
                connection.execute(
                    """
                    INSERT INTO inquiries
                        (id, name, email, phone, message, category, urgency, summary, suggested_reply)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (inquiry_id, *values),
                )
                row = connection.execute(
                    "SELECT * FROM inquiries WHERE id = ?", (inquiry_id,)
                ).fetchone()
            else:
                row = connection.execute(
                    """
                    INSERT INTO inquiries
                        (name, email, phone, message, category, urgency, summary, suggested_reply)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING *
                    """,
                    values,
                ).fetchone()
            return _as_dict(row)
    except DatabaseError:
        raise
    except (psycopg.Error, sqlite3.Error) as exc:
        logger.error("Inquiry insert failed (%s)", type(exc).__name__)
        raise DatabaseError("Inquiry insert failed") from exc


def get_inquiries(database_url, filters):
    clauses = []
    params = []
    for key, column in (
        ("status", "status"),
        ("category", "category"),
        ("urgency", "urgency"),
    ):
        if filters.get(key):
            clauses.append(f"{column} = %s")
            params.append(filters[key])
    if filters.get("search"):
        clauses.append(
            "(name ILIKE %s OR email ILIKE %s OR phone ILIKE %s OR message ILIKE %s)"
        )
        search = f"%{filters['search']}%"
        params.extend([search] * 4)
    query = "SELECT * FROM inquiries"
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY created_at DESC"
    try:
        with _connect(database_url) as connection:
            result = connection.execute(_query(query, database_url), params).fetchall()
            return [_as_dict(row) for row in result]
    except DatabaseError:
        raise
    except (psycopg.Error, sqlite3.Error) as exc:
        logger.error("Inquiry query failed (%s)", type(exc).__name__)
        raise DatabaseError("Inquiry query failed") from exc


def get_inquiry(database_url, inquiry_id):
    try:
        with _connect(database_url) as connection:
            row = connection.execute(
                _query("SELECT * FROM inquiries WHERE id = %s", database_url),
                (inquiry_id,),
            ).fetchone()
            return _as_dict(row)
    except DatabaseError:
        raise
    except (psycopg.Error, sqlite3.Error) as exc:
        logger.error("Inquiry lookup failed (%s)", type(exc).__name__)
        raise DatabaseError("Inquiry lookup failed") from exc


def update_inquiry_status(database_url, inquiry_id, status):
    try:
        with _connect(database_url) as connection:
            row = connection.execute(
                _query(
                    "UPDATE inquiries SET status = %s WHERE id = %s RETURNING *",
                    database_url,
                ),
                (status, inquiry_id),
            ).fetchone()
            return _as_dict(row)
    except DatabaseError:
        raise
    except (psycopg.Error, sqlite3.Error) as exc:
        logger.error("Inquiry status update failed (%s)", type(exc).__name__)
        raise DatabaseError("Inquiry status update failed") from exc
