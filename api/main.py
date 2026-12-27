import hmac
import os
import json
from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

from api.store import connect, initialize


@asynccontextmanager
async def lifespan(_: FastAPI):
    initialize()
    yield


app = FastAPI(title="Starr Claims Evaluation API", lifespan=lifespan)


class EvaluationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_id: str = Field(min_length=1, max_length=128)
    policy_number: str = Field(min_length=1, max_length=128)
    files: list[str] = Field(min_length=1)
    network: bool | None = None


class NetworkOverride(BaseModel):
    model_config = ConfigDict(extra="forbid")

    network: bool
    reason: str = Field(min_length=1, max_length=1000)

    @field_validator("reason")
    @classmethod
    def require_nonblank_reason(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("A non-blank reason is required")
        return value.strip()


def _hook_enabled():
    return os.environ.get("EVAL_HOOK_ENABLED", "").lower() == "true"


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/api/eval/claims", status_code=202)
def submit_claim(request: EvaluationRequest):
    if not _hook_enabled():
        raise HTTPException(status_code=404, detail="Evaluation hook is disabled")
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO claims (claim_id, policy_number, files, network, status, progress_stage,
                                attempt_count, next_attempt_at, claimed_at, rule_version, result,
                                ledger, quality_issues, last_error, updated_at)
            VALUES (%s, %s, %s::jsonb, %s, 'queued', 'queued', 0, now(), NULL, 'pending', NULL, '[]', '[]', NULL, now())
            ON CONFLICT (claim_id) DO UPDATE SET
                policy_number = EXCLUDED.policy_number,
                files = EXCLUDED.files,
                network = EXCLUDED.network,
                network_source = 'eval_request',
                status = 'queued',
                progress_stage = 'queued',
                attempt_count = 0,
                next_attempt_at = now(),
                claimed_at = NULL,
                rule_version = 'pending',
                result = NULL,
                ledger = '[]',
                quality_issues = '[]',
                last_error = NULL,
                updated_at = now()
            """,
            (
                request.claim_id,
                request.policy_number,
                json.dumps(request.files),
                request.network,
            ),
        )
    return {"status_url": f"/api/eval/claims/{request.claim_id}"}


@app.get("/api/eval/claims/{claim_id}")
def get_claim_status(claim_id: str):
    if not _hook_enabled():
        raise HTTPException(status_code=404, detail="Evaluation hook is disabled")
    with connect() as conn:
        claim = conn.execute(
            "SELECT status, result FROM claims WHERE claim_id = %s", (claim_id,)
        ).fetchone()
    if claim is None:
        raise HTTPException(status_code=404, detail="Claim not found")
    status = "ready" if claim["status"] == "complete" else claim["status"]
    return {"status": status, "result": claim["result"] if status == "ready" else None}


@app.post("/api/eval/claims/{claim_id}/network-override", status_code=202)
def override_network(
    claim_id: str,
    request: NetworkOverride,
    officer_token: str | None = Header(default=None, alias="X-Officer-Token"),
):
    if not _hook_enabled():
        raise HTTPException(status_code=404, detail="Evaluation hook is disabled")
    expected_token = os.environ.get("OFFICER_OVERRIDE_TOKEN")
    if not expected_token:
        raise HTTPException(status_code=503, detail="Officer override is not configured")
    if officer_token is None or not hmac.compare_digest(officer_token, expected_token):
        raise HTTPException(status_code=401, detail="Officer authentication failed")
    with connect() as conn:
        claim = conn.execute(
            "SELECT claim_id FROM claims WHERE claim_id = %s FOR UPDATE", (claim_id,)
        ).fetchone()
        if claim is None:
            raise HTTPException(status_code=404, detail="Claim not found")
        conn.execute(
            """
            INSERT INTO network_overrides (claim_id, network, reason)
            VALUES (%s, %s, %s)
            """,
            (claim_id, request.network, request.reason),
        )
        conn.execute(
            """
            UPDATE claims SET network = %s, network_source = 'officer_override',
                status = 'queued', progress_stage = 'queued', attempt_count = 0,
                next_attempt_at = now(), claimed_at = NULL, result = NULL,
                ledger = '[]',
                last_error = NULL, updated_at = now()
            WHERE claim_id = %s
            """,
            (request.network, claim_id),
        )
    return {"status_url": f"/api/eval/claims/{claim_id}"}
