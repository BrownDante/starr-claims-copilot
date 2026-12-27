import ipaddress
import json
import os
import socket
import sys
import tempfile
import time
import traceback
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx

from api.store import connect
from extraction.ocr import extract_documents
from rules.engine import adjudicate, prefer_reread


MAX_DOWNLOAD_BYTES = 20 * 1024 * 1024
MAX_REDIRECTS = 5
ALLOWED_TYPES = {
    "application/pdf": ".pdf",
    "image/jpeg": ".jpg",
    "image/png": ".png",
}


class DocumentHostResolutionError(ValueError):
    pass


def _is_test_allowlist_enabled():
    return (
        os.environ.get("APP_ENV") == "test"
        and os.environ.get("TEST_ALLOW_LOCAL_DOWNLOADS", "").lower() == "true"
    )


def _validate_url(url):
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("Only http and https document URLs are allowed")
    try:
        addresses = {
            ipaddress.ip_address(result[4][0])
            for result in socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
        }
    except OSError as exc:
        raise DocumentHostResolutionError("Unable to resolve document host") from exc
    if not _is_test_allowlist_enabled() and any(
        not address.is_global for address in addresses
    ):
        raise ValueError("Document URL resolves to a non-public address")


def _download_one(client, url, destination):
    current = url
    for _ in range(MAX_REDIRECTS + 1):
        _validate_url(current)
        with client.stream("GET", current, follow_redirects=False) as response:
            if response.is_redirect:
                target = response.headers.get("location")
                if not target:
                    raise ValueError("Document redirect did not include a target")
                current = urljoin(current, target)
                continue
            response.raise_for_status()
            content_type = response.headers.get("content-type", "").split(";", 1)[0].lower()
            if content_type not in ALLOWED_TYPES:
                raise ValueError(f"Unsupported document content type: {content_type or 'missing'}")
            length = response.headers.get("content-length")
            if length and int(length) > MAX_DOWNLOAD_BYTES:
                raise ValueError("Document exceeds the size limit")
            received = 0
            with destination.open("wb") as output:
                for chunk in response.iter_bytes():
                    received += len(chunk)
                    if received > MAX_DOWNLOAD_BYTES:
                        raise ValueError("Document exceeds the size limit")
                    output.write(chunk)
            signature = destination.read_bytes()[:8]
            valid = (
                content_type == "application/pdf" and signature.startswith(b"%PDF-")
            ) or (
                content_type == "image/jpeg" and signature.startswith(b"\xff\xd8\xff")
            ) or (
                content_type == "image/png" and signature.startswith(b"\x89PNG\r\n\x1a\n")
            )
            if not valid:
                destination.unlink(missing_ok=True)
                raise ValueError("Document content does not match its declared type")
            return
    raise ValueError("Document exceeded the redirect limit")


def download_documents(urls, directory):
    timeout = httpx.Timeout(20, connect=5)
    paths = []
    with httpx.Client(timeout=timeout) as client:
        for index, url in enumerate(urls, 1):
            parsed = urlparse(url)
            _validate_url(url)
            extension = Path(parsed.path).suffix.lower()
            if extension not in (".pdf", ".jpg", ".jpeg", ".png"):
                extension = ".document"
            destination = Path(directory) / f"upload-{index}{extension}"
            _download_one(client, url, destination)
            paths.append(destination)
    return paths


def _job_claim():
    with connect() as conn:
        conn.execute(
            """
            UPDATE claims SET status = 'failed', progress_stage = 'failed',
                claimed_at = NULL, last_error = 'Worker lease expired after the final attempt',
                updated_at = now()
            WHERE status = 'processing' AND claimed_at < now() - interval '5 minutes'
              AND attempt_count >= max_attempts
            """
        )
        return conn.execute(
            """
            WITH next_job AS (
                SELECT claim_id FROM claims
                WHERE (status = 'queued' OR
                       (status = 'processing' AND claimed_at < now() - interval '5 minutes'))
                  AND next_attempt_at <= now()
                  AND attempt_count < max_attempts
                ORDER BY created_at
                FOR UPDATE SKIP LOCKED
                LIMIT 1
            )
            UPDATE claims AS c
            SET status = 'processing', progress_stage = 'downloading',
                attempt_count = c.attempt_count + 1, claimed_at = now(), updated_at = now()
            FROM next_job WHERE c.claim_id = next_job.claim_id
            RETURNING c.*
            """
        ).fetchone()


def _stage(claim, stage):
    with connect() as conn:
        conn.execute(
            "UPDATE claims SET progress_stage = %s, updated_at = now() WHERE claim_id = %s",
            (stage, claim["claim_id"]),
        )
    claim["progress_stage"] = stage


def recover_stuck_jobs():
    with connect() as conn:
        conn.execute(
            """
            UPDATE claims SET status = 'queued', progress_stage = 'queued',
                claimed_at = NULL, next_attempt_at = now(),
                last_error = 'Recovered after worker restart', updated_at = now()
            WHERE status = 'processing' AND attempt_count < max_attempts
            """
        )
        conn.execute(
            """
            UPDATE claims SET status = 'failed', progress_stage = 'failed',
                claimed_at = NULL,
                last_error = 'Worker restarted after the final attempt',
                updated_at = now()
            WHERE status = 'processing' AND attempt_count >= max_attempts
            """
        )


def process_claim(claim):
    claim_id = claim["claim_id"]
    with tempfile.TemporaryDirectory() as tmp:
        paths = download_documents(claim["files"], tmp)
        _stage(claim, "extracting")
        with connect() as conn:
            conn.execute("DELETE FROM claim_pages WHERE claim_id = %s", (claim_id,))

            def persist_page(source_file, page, sha256, image_bytes):
                conn.execute(
                    """
                    INSERT INTO claim_pages
                        (claim_id, source_file, page, sha256, image_bytes)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (claim_id, source_file, page) DO UPDATE SET
                        sha256 = EXCLUDED.sha256, image_bytes = EXCLUDED.image_bytes
                    """,
                    (claim_id, source_file, page, sha256, image_bytes),
                )

            documents = extract_documents(paths, on_page=persist_page)
        _stage(claim, "adjudicating")
        with connect() as conn:
            seen = {
                row["fingerprint"]: row["claim_id"]
                for row in conn.execute(
                    "SELECT fingerprint, claim_id FROM duplicate_fingerprints"
                ).fetchall()
            }
        result = adjudicate(claim_id, documents, seen, network=claim["network"])
        first_fingerprints = result.get("duplicate_fingerprints", [])
        if result.get("flags") or result.get("issues") or result.get("payable") is None:
            reread_documents = extract_documents(paths, psm=6)
            reread_result = adjudicate(
                claim_id, reread_documents, seen, network=claim["network"]
            )
            result = prefer_reread(result, reread_result)
        result["payable"] = int(result["payable"] or 0)
        api_result = {
            "decision": result["decision"],
            "claim_type": result.get("claim_type", "inpatient"),
            "payable_amount": result["payable"],
            "fields": {
                "patient_name": result.get("name"),
                "admission_date": result.get("adm"),
                "discharge_date": result.get("dis"),
                "diagnosis": result.get("diag"),
                "total_billed": result.get("billed", 0),
            },
            "fraud_flags": result.get("flags", []),
        }
        fingerprints = sorted(
            set(first_fingerprints) | set(result.pop("duplicate_fingerprints", []))
        )
        with connect() as conn:
            conn.execute(
                """
                INSERT INTO duplicate_fingerprints (fingerprint, claim_id)
                SELECT value, %s FROM unnest(%s::text[]) AS items(value)
                ON CONFLICT (fingerprint) DO NOTHING
                """,
                (claim_id, fingerprints),
            )
            conn.execute(
                """
                UPDATE claims SET status = 'complete', progress_stage = 'complete',
                    rule_version = %s, result = %s, ledger = %s, quality_issues = %s,
                    claimed_at = NULL, last_error = NULL, updated_at = now()
                WHERE claim_id = %s
                """,
                (
                    result.get("rule_version", "unknown"),
                    json.dumps(api_result),
                    json.dumps(result.get("ledger", [])),
                    json.dumps(result.get("issues", [])),
                    claim_id,
                ),
            )


def _fail(claim, exc):
    retry = claim["attempt_count"] < claim["max_attempts"]
    delay = min(60, 2 ** claim["attempt_count"])
    reason = _failure_reason(exc)
    with connect() as conn:
        conn.execute(
            """
            UPDATE claims SET status = %s, progress_stage = %s,
                next_attempt_at = now() + (%s * interval '1 second'),
                claimed_at = NULL, last_error = %s, updated_at = now()
            WHERE claim_id = %s
            """,
            (
                "queued" if retry else "failed",
                "retry_wait" if retry else "failed",
                delay,
                reason,
                claim["claim_id"],
            ),
        )


def _failure_reason(exc):
    if isinstance(exc, DocumentHostResolutionError):
        return "Unable to resolve document host"
    if isinstance(exc, httpx.HTTPStatusError):
        return f"Document server returned HTTP {exc.response.status_code}"
    if isinstance(exc, httpx.TimeoutException):
        return "Document download timed out"
    if isinstance(exc, httpx.RequestError):
        return "Document download request failed"
    if isinstance(exc, ValueError):
        return "Invalid document or request data"
    return f"Claim processing failed ({type(exc).__name__})"


def _log_job_failure(claim, exc):
    print(
        "Worker job failed "
        f"job_id={claim['claim_id']} "
        f"stage={claim.get('progress_stage', 'unknown')} "
        f"exception_type={type(exc).__name__}",
        file=sys.stdout,
        flush=True,
    )
    print("Traceback (most recent call last):", file=sys.stdout, flush=True)
    traceback.print_tb(exc.__traceback__, file=sys.stdout)
    sys.stdout.flush()


def run_forever():
    from api.store import initialize

    initialize()
    with connect() as lock_conn:
        while True:
            acquired = lock_conn.execute(
                "SELECT pg_try_advisory_lock(742819031)"
            ).fetchone()["pg_try_advisory_lock"]
            lock_conn.commit()
            if acquired:
                break
            time.sleep(1)
        recover_stuck_jobs()
        while True:
            claim = _job_claim()
            if claim is None:
                time.sleep(1)
                continue
            try:
                process_claim(claim)
            except Exception as exc:
                _log_job_failure(claim, exc)
                _fail(claim, exc)


if __name__ == "__main__":
    run_forever()
