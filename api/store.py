import os

import psycopg
from psycopg.rows import dict_row


DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql://starr:starr@localhost:5432/starr"
)


def connect():
    return psycopg.connect(DATABASE_URL, row_factory=dict_row)


def initialize():
    with connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS claims (
                claim_id TEXT PRIMARY KEY,
                policy_number TEXT NOT NULL,
                files JSONB NOT NULL,
                network BOOLEAN,
                network_source TEXT NOT NULL DEFAULT 'eval_request',
                status TEXT NOT NULL DEFAULT 'queued',
                progress_stage TEXT NOT NULL DEFAULT 'queued',
                attempt_count INTEGER NOT NULL DEFAULT 0,
                max_attempts INTEGER NOT NULL DEFAULT 3,
                next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                claimed_at TIMESTAMPTZ,
                rule_version TEXT NOT NULL DEFAULT 'pending',
                result JSONB,
                ledger JSONB NOT NULL DEFAULT '[]'::jsonb,
                quality_issues JSONB NOT NULL DEFAULT '[]'::jsonb,
                last_error TEXT,
                created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
            """
        )
        conn.execute("ALTER TABLE claims ADD COLUMN IF NOT EXISTS ledger JSONB NOT NULL DEFAULT '[]'::jsonb")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS duplicate_fingerprints (
                fingerprint TEXT PRIMARY KEY,
                claim_id TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS network_overrides (
                id BIGSERIAL PRIMARY KEY,
                claim_id TEXT NOT NULL REFERENCES claims(claim_id),
                network BOOLEAN NOT NULL,
                reason TEXT NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS claim_pages (
                claim_id TEXT NOT NULL REFERENCES claims(claim_id) ON DELETE CASCADE,
                source_file TEXT NOT NULL,
                page INTEGER NOT NULL,
                sha256 TEXT NOT NULL,
                image_bytes BYTEA NOT NULL,
                PRIMARY KEY (claim_id, source_file, page)
            )
            """
        )
