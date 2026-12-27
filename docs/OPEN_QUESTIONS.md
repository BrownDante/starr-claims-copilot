# Approved policy decisions

These questions were resolved before implementation; the answers below are the operative requirements.

1. **Deduction order:** eligibility, non-payables, room deduction, cataract cap, age plus network co-pay (combined
   maximum 30%), then the sum-insured ceiling.
2. **Day-care trigger:** from admissions on or after 2027-01-01, classify as day-care only when the discharge
   summary says "day care"/"day-care", or admission and discharge dates are the same. The procedure list does not
   restrict the trigger. Day-care has no room cap or proportionate deduction; other applicable rules still apply.
3. **Network source:** the eval hook uses its request's `network` value. Other uploads use the hospital table. An
   officer may override either source only with a reason; the claim must be recomputed and the override logged.
4. **Rejection and fraud:** a deterministic rejection with any fraud flag is `query`, not `reject`.
5. **Porting scope:** implementation step 1 ports the seed as-is and includes the complete M7 change, with
   `test_change.py` passing against the port. Step 4 is limited to verification, changelog, and evaluation report.
6. **Claim version:** store the admission-date-selected `rule_version` on each claim.
7. **Job lifecycle:** persist attempts and retry state, recover stuck jobs, and expose a progress stage.
8. **Download allowlist:** a local/private download allowlist exists only for tests and is disabled by default.
9. **Bill pages:** read all bill pages, skip exact repeats within one claim, and merge continuation pages before
   calculating totals.

No business-rule question is intentionally left open by this approved plan.
