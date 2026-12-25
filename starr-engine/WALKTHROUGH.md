# Explain these in your own words. Check each one against your final code before the interview.
1. Why does no LLM touch money? Repeatable, testable, auditable.
2. How is a rule version chosen? `ruleset(adm)`: admission date, never processing date.
3. What happens to queued claims on rollout? A 2026 admission gets 2026 rules whenever it is processed.
   Decided claims are not recomputed; store rule_version with each decision; add DB columns as nullable.
4. Why is `network` ignored before 2027? The 2026 ruleset has a non-network co-pay of 0.
5. Where is the 30% cap? After adding age and network percentages, applied once to the amount after all deductions.
6. Unknown network or unreadable date? `issues`, so query. Never put these in fraud_flags.
7. What is weak? 5% approve tolerance inferred from one gold case; accident and day-care detection are keyword
   matches; parser fits the sample layouts; month arithmetic clamps to day 28; handwriting is not read.
8. Why is day-care not limited to the listed procedures? The brief's trigger is wording or same date. Say it is an
   assumption you would confirm with the client.
