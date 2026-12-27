# Starr Health Claims Copilot

Deterministic claim adjudication with a human review step. Money and decisions are computed by the
ported rules engine; OCR only supplies text.

## Render + Neon demo deployment

The Render Free demo is hosted in Singapore (outside India) and is for synthetic data only.
Production claims must be hosted and processed in an India region. Render supplies HTTPS on the
service's `onrender.com` hostname; no VM, `sslip.io`, or Caddy proxy is used. Free web services can
sleep when idle, so the first request after inactivity may be slow. Claim state, results, duplicate
fingerprints, and extracted page images are stored in Neon Postgres, not on the ephemeral service
filesystem.

The Render web service runs one API process and one sequential worker in the same 512 MB container.
OCR is limited with `OMP_THREAD_LIMIT=1`. On-prem Compose continues to run the API and worker as
separate services.

### Exact setup steps

1. In Neon, select **New Project**, choose **Singapore (`aws-ap-southeast-1`)**, and create the
   project. Copy its PostgreSQL connection string; keep it private.
2. From the repository root on the laptop, set the Neon connection string and local gold-pack
   directory in the terminal, then seed the persistent duplicate index:

   ```powershell
   $env:DATABASE_URL = Read-Host "Neon PostgreSQL connection string"
   $env:CLAIMS_PACK_DIR = "C:\path\to\claims-pack"
   python -m evals.seed_duplicates
   ```

   Use a direct Neon connection string with SSL enabled. The laptop needs network access to Neon,
   Python dependencies from `requirements.txt`, Tesseract, and the unpacked 60-claim pack.
3. Push this repository to GitHub. In Render, select **New +** → **Blueprint**, connect
   `BrownDante/starr-claims-copilot`, select `main`, and click **Apply**.
4. When prompted for `DATABASE_URL`, paste the Neon connection string into Render's secret field.
   Keep `EVAL_HOOK_ENABLED=true`, `TEST_ALLOW_LOCAL_DOWNLOADS=false`, and `OMP_THREAD_LIMIT=1` as
   configured by `render.yaml`. Do not add claim files or credentials to GitHub.
5. Wait for the Render service's first deploy to finish. Open **Settings** and confirm the service
   is a **Free** Docker web service in **Singapore**, then open **Events** and confirm the deploy is
   live. Render restarts failed web services; its free filesystem is ephemeral and no disk is
   configured.
6. Open `https://<service-name>.onrender.com/health`; expect `{"status":"ok"}`. The root page is a
   minimal synthetic-claim evaluation UI. Submit one gold claim using URLs that Render can fetch,
   then wait for its `ready` result. A live gold result must be recorded from that public URL; local
   results below are not evidence of a live deployment.

The Blueprint generates `OFFICER_OVERRIDE_TOKEN` in Render. It is not displayed in this README.
The evaluation page is a minimal demo, not the authenticated officer workbench.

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
python -m pytest extraction\test_ocr.py starr-engine\test_change.py starr-engine\test_port.py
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
  - Render + Neon deployment is configured but is not verified live until the dashboard setup above
    is completed. Do not submit real policyholder data to the Singapore demo.
