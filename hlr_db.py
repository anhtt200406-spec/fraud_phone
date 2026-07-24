"""
Lop truy cap Postgres cho du lieu MNP: bang numbers (trang thai pending/done/failed/rejected),
submissions_log (log moi lan chay process_pending).
"""

import os

import psycopg2
import psycopg2.extras

from dotenv_util import load_dotenv

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS numbers (
    id BIGSERIAL PRIMARY KEY,
    msisdn TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL DEFAULT 'pending',
    query_status TEXT,
    mccmnc TEXT, mcc TEXT, mnc TEXT,
    is_ported BOOLEAN,
    original_network_name TEXT, original_country_name TEXT,
    original_country_code TEXT, original_country_prefix TEXT,
    ported_network_name TEXT, ported_country_name TEXT,
    ported_country_code TEXT, ported_country_prefix TEXT,
    extra TEXT, cost NUMERIC,
    error_code TEXT, error_description TEXT,
    source_file TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_numbers_status ON numbers(status);

CREATE TABLE IF NOT EXISTS submissions_log (
    id BIGSERIAL PRIMARY KEY,
    run_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    done_count INT,
    failed_count INT,
    total_count INT,
    cost NUMERIC
);
"""


def get_connection():
    load_dotenv()
    conn = psycopg2.connect(
        host=os.environ.get("POSTGRES_HOST", "localhost"),
        port=os.environ.get("POSTGRES_PORT", "5432"),
        dbname=os.environ.get("POSTGRES_DB", "fraud_phone"),
        user=os.environ.get("POSTGRES_USER", "fraud_phone"),
        password=os.environ.get("POSTGRES_PASSWORD", ""),
    )
    conn.autocommit = False
    return conn


def init_schema(conn) -> None:
    with conn.cursor() as cur:
        cur.execute(SCHEMA_SQL)
    conn.commit()


def insert_pending(conn, msisdn: str, source_file: str = None) -> bool:
    """Tra ve True neu them moi, False neu so da ton tai (khong dong den trang thai hien tai)."""
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO numbers (msisdn, source_file)
            VALUES (%s, %s)
            ON CONFLICT (msisdn) DO NOTHING
            """,
            (msisdn, source_file),
        )
        added = cur.rowcount == 1
    conn.commit()
    return added


def get_pending(conn, limit: int = None):
    query = "SELECT msisdn FROM numbers WHERE status = 'pending' ORDER BY created_at"
    params = ()
    if limit:
        query += " LIMIT %s"
        params = (limit,)
    with conn.cursor() as cur:
        cur.execute(query, params)
        return [row[0] for row in cur.fetchall()]


def mark_rejected(conn, msisdn: str, reason: str = None) -> int:
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE numbers
            SET status = 'rejected', error_description = %s
            WHERE msisdn = %s AND status = 'pending'
            """,
            (reason, msisdn),
        )
        affected = cur.rowcount
    conn.commit()
    return affected


def requeue_rejected(conn) -> int:
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE numbers
            SET status = 'pending', error_description = NULL
            WHERE status = 'rejected'
            """
        )
        affected = cur.rowcount
    conn.commit()
    return affected


def apply_sync_result(conn, msisdn: str, result: dict) -> int:
    """Ghi ket qua tra ve tu POST /mnp-lookup (dong bo) thang vao dong theo msisdn."""
    query_status = result.get("query_status")
    status = "done" if query_status == "OK" else "failed"

    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE numbers
            SET status = %s,
                query_status = %s,
                mccmnc = %s, mcc = %s, mnc = %s,
                is_ported = %s,
                original_network_name = %s, original_country_name = %s,
                original_country_code = %s, original_country_prefix = %s,
                ported_network_name = %s, ported_country_name = %s,
                ported_country_code = %s, ported_country_prefix = %s,
                extra = %s, cost = %s,
                error_code = %s, error_description = %s,
                completed_at = now()
            WHERE msisdn = %s
            """,
            (
                status, query_status,
                result.get("mccmnc"), result.get("mcc"), result.get("mnc"),
                result.get("is_ported"),
                result.get("original_network_name"), result.get("original_country_name"),
                result.get("original_country_code"), result.get("original_country_prefix"),
                result.get("ported_network_name"), result.get("ported_country_name"),
                result.get("ported_country_code"), result.get("ported_country_prefix"),
                result.get("extra"), result.get("cost"),
                result.get("error_code"), result.get("error_description"),
                msisdn,
            ),
        )
        affected = cur.rowcount
    conn.commit()
    return affected


def log_run(conn, done_count: int, failed_count: int, total_count: int, cost) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO submissions_log (done_count, failed_count, total_count, cost)
            VALUES (%s, %s, %s, %s)
            """,
            (done_count, failed_count, total_count, cost),
        )
    conn.commit()


def export_rows(conn, status_filter: str = None):
    query = """
        SELECT msisdn, status, is_ported, original_network_name, ported_network_name,
               mccmnc, original_country_name, ported_country_name,
               error_description, completed_at
        FROM numbers
    """
    params = ()
    if status_filter and status_filter != "all":
        query += " WHERE status = %s"
        params = (status_filter,)
    query += " ORDER BY created_at"

    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(query, params)
        return cur.fetchall()
