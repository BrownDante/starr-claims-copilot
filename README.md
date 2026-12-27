# Starr Health Claims Copilot

Deterministic claim adjudication with a human review step. Money and decisions are computed by the
ported rules engine; OCR only supplies text.

## Local setup

Requirements: Docker Compose. Copy `.env.example` to `.env`, set a private `POSTGRES_PASSWORD`, and use:

```powershell
docker compose up --build
```

Enable the evaluation hook with `EVAL_HOOK_ENABLED=true`. The API is at `http://localhost:8000`.
The local/private URL allowlist is disabled by default and is available only with both
`APP_ENV=test` and `TEST_ALLOW_LOCAL_DOWNLOADS=true`.
Set `OFFICER_OVERRIDE_TOKEN` to enable authenticated network overrides; the caller supplies it as
`X-Officer-Token` and must provide a reason.

To run the text-fixture tests without Docker, install `requirements.txt` and `pytest`:

```powershell
python -m pytest starr-engine\test_change.py starr-engine\test_port.py
```

To run the 20-claim gold evaluation against the container OCR and seeded duplicate index, set the
pack path to the unpacked claims directory. First run the duplicate seeder above, then:

```powershell
docker compose run --rm -v C:\path\to\claims-pack:/claims:ro -e CLAIMS_PACK_DIR=/claims -e USE_SEEDED_DUPLICATE_INDEX=true worker python -m evals.run_gold
```

The supplied pack indexed 60 claims and 118 unique fingerprints in the local PostgreSQL database.
The pack and OCR output stay outside this repository. The supplied 20-claim gold set produced:

| Metric | Result |
|---|---:|
| Exact payable amount | 17/20 |
| Mean absolute amount error | INR 0.20 |
| Decision accuracy | 17/20 (85%) |
| Exact-field F1 (5 fields) | 97/100 (97%) |
| Mean end-to-end OCR/adjudication time | 2.48 s/claim |
| LLM cost | INR 0.00/claim (local OCR; compute excluded) |

Mismatches: CLM001 was queried for `name_age_mismatch` (gold approve, INR 51,300 unchanged);
CLM003 was queried for `total_mismatch` (gold partial INR 83,767, got INR 83,768);
CLM013 was partial at INR 23,998 (gold INR 24,000, cataract cap and co-pay);
CLM015 was queried for `total_mismatch` (gold partial, INR 59,845 unchanged);
CLM018 was partial at INR 23,999 (gold INR 24,000, cataract cap and co-pay).
These are reported, not suppressed with claim-specific logic. Do not treat the seed README's old 20/20
claim as a result for this port.

To seed the persistent duplicate index from all 60 pack claims, run this with the stack up and the pack
available locally:

```powershell
docker compose run --rm -v C:\path\to\claims-pack:/claims:ro -e CLAIMS_PACK_DIR=/claims worker python -m evals.seed_duplicates
```

## Current step 1 status

- Ported seed adjudication and parsing into `rules/`; policies are selected by admission date.
- M7 day-care triggers, network co-pay, combined co-pay cap, sum-insured ceiling, and eligibility rules
  are deterministic.
- Repeated bill pages are skipped; bill continuation pages are combined before totals are checked.
- `rule_version`, queue attempts/retries, stuck-job recovery, progress stage, and officer network overrides
  are persisted in PostgreSQL.
- The evaluation API uses the request's `network` value. Core SOAP policy lookup, ordinary officer login/
  workbench, and a hospital network table are not implemented in this step.
- OCR is local Tesseract; handwritten documents need a later vision extraction provider.
