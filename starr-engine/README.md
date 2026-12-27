# Seed engine port

The deterministic engine and policy config now live in `../rules/`. The original change-request fixtures and
regression tests remain in this directory. From the repository root, run:

```powershell
python -m pytest starr-engine\test_change.py starr-engine\test_port.py starr-engine\test_engine.py
```

For the real gold evaluation, set `CLAIMS_PACK_DIR` to the unpacked pack and use `python -m evals.run_gold`.
OCR is performed locally; claim documents and evaluation data are not copied into this repository.
