# Starr claims rules engine (first cut)
Files: engine.py (parse + adjudicate), policies.json (versioned rules), test_engine.py.
Run: unzip the claims pack, OCR each file with ocr.sh into an ocr/ folder, then `python3 engine.py`.
Paths are set for /home/claude/pack and /home/claude/ocr; change them for your machine.

Not implemented: passing FirstPolicyStartDate from SOAP GetPolicy into the waiting-period check, sum insured cap,
day-care / 24 hour rule (1.1), handwriting, SOAP adapter, API, UI.
Fitted to the gold set, confirm with client: 5% non-payable tolerance for approve vs partial; per-line rounding.
