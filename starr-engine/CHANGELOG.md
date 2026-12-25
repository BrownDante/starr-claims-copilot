# Changelog
## 2027.1 rules (M7 change request). Shipped: YYYY-MM-DD  <- fill in the day it is live
Why: Starr Health's new policy year. Applies to admissions on or after 1 Jan 2027.
- New claim type `daycare`: discharge summary says day care, or same-day admission and discharge. No room rent cap.
- New 15% non-network co-pay on top of age co-pay; total co-pay capped at 30%.
- Rules are versioned by admission date. Earlier admissions keep the 2026 rules.
- Test hook result gains `claim_type`.
- Also added: waiting periods (3.1, 3.2) when the policy start date is supplied.

Own cases (10): before amount 3, claim type 5, decision 5. After 10, 10, 10.
Gold set (20): amount 20 and decision 20, before and after. Gold was used to tune, so it is not a blind score.
The 10 cases are text fixtures: they test parsing and rules, not OCR.
