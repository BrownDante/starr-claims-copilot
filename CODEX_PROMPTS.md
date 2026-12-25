# Codex prompts, in order
Setup: copy AGENTS.md and the starr-engine/ folder into the repo root. Keep the claims pack outside git
(set CLAIMS_PACK_DIR). Commit after every green step. One prompt per task; do not paste them all at once.

## 0. Plan only (ask/plan mode)
Read AGENTS.md and starr-engine/. Do not write code. Give the repo tree, database tables, job state machine,
API contracts and the 10 biggest failure risks for hidden claims. List contradictions or gaps in AGENTS.md.

## 1. Walking skeleton (most important)
Build the eval hook end to end: URL download with SSRF protection, Postgres job queue, one worker, extraction
with the Tesseract parser ported from starr-engine, rules, fraud checks, the exact response schema. Add Dockerfile
and docker-compose.yml. Acceptance: a script serves the pack files over local HTTP (with a test-only allowlist),
posts all 20 gold claims one after another and prints amount and decision matches. Target: not below the seed's 20/20.

## 2. SOAP adapter and policy rules
Implement core_adapter per AGENTS.md with a fake SOAP server for tests that injects session expiry, SYSTEM_BUSY,
timeouts and lost responses. Use GetPolicy in adjudication. Implement 3.1, 3.2, 5.2, sum insured cap, multiple bill
pages. Acceptance: tests prove no double submission; one live sandbox smoke test behind an env flag.

## 3. Deploy
Give me exact steps and scripts to deploy this compose stack on one VM in AWS ap-south-1 (Mumbai) with HTTPS,
restart policy, health check and logs without patient data. Then a smoke test against the public URL.

## 4. Change request (M7)
Read the M7 section of AGENTS.md. starr-engine already implements the rules; port them with test_change.py, then wire
claim_type and network through the database, API, hook response and decision reason. Queued and decided claims must
not change: pick rules by admission date, store rule_version with each decision, make new columns nullable.
Run test_change.py and the gold eval, put before/after numbers in README, and fill the ship date in CHANGELOG.md.
Then explain ruleset() and the co-pay calculation to me line by line.

## 5. Workbench
React: queue (status, amount, flags, age); claim type shown; network from a hospital table, officer can set it when unknown; demo officer login; claim view with page image left, fields and ledger right; clicking a value
highlights its box; each deduction shows clause text and formula; approve or override with mandatory reason;
append-only audit timeline; turnaround metrics; submit to core via the outbox and show the reference number.

## 6. Hardening (run as a review)
Act as a hostile reviewer. Test: rotated/blurred page, 2-page bill, repeated page, missing ID, non-claim file,
huge file, private-IP URL, prompt injection text in a scan, resubmitted claim_id, worker killed mid-job,
core down. Write failing tests first, then fix.

## 7. Evals and docs
`make eval` writes evals/report.md (field F1, amount error, decision accuracy, latency per step, cost per claim),
stating that gold was used for tuning. Write README, ARCHITECTURE.md (repo root: diagram, data model, trade-offs), .env.example, test logins, feature status, AI usage log in README, docs/ROLLOUT.md (5-officer pilot, metrics,
risks, data residency). Claim only what the code does; list limitations.

## 8. Bonus, only if 1-7 are green
Officer chat grounded on one claim's documents and ledger: cites file and page, says "not in this claim" otherwise,
cannot change a decision. India-region model only.

## When stuck
Reproduce with a failing test, explain the root cause in 3 lines, fix the smallest thing, run the full eval.
