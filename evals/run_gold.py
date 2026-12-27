import json
import os
import shutil
import tempfile
import time
from pathlib import Path

from extraction.ocr import extract_documents
from rules.engine import adjudicate, prefer_reread
from api.store import connect


FIELDS = {
    "patient_name": "name",
    "admission_date": "adm",
    "discharge_date": "dis",
    "diagnosis": "diag",
    "total_billed": "billed",
}


def run():
    pack_dir = Path(os.environ["CLAIMS_PACK_DIR"])
    index = json.loads((pack_dir / "claims_index.json").read_text(encoding="utf-8"))
    gold = json.loads((pack_dir / "gold_set_20.json").read_text(encoding="utf-8"))
    claims = {entry["claim_id"]: entry for entry in index}
    seen = {}
    if os.environ.get("USE_SEEDED_DUPLICATE_INDEX", "").lower() == "true":
        with connect() as conn:
            seen = {
                row["fingerprint"]: row["claim_id"]
                for row in conn.execute(
                    "SELECT fingerprint, claim_id FROM duplicate_fingerprints"
                ).fetchall()
            }
    results = {}
    started = time.perf_counter()
    with tempfile.TemporaryDirectory() as tmp:
        staging = Path(tmp)
        for gold_case in gold:
            claim_id = gold_case["claim_id"]
            claim = claims[claim_id]
            paths = []
            for ordinal, name in enumerate(claim["files"], 1):
                source = pack_dir / "claims" / claim_id / name
                destination = staging / f"{claim_id}-{ordinal}{source.suffix.lower()}"
                shutil.copyfile(source, destination)
                paths.append(destination)
            documents = extract_documents(paths)
            result = adjudicate(claim_id, documents, seen, network=True)
            if result.get("flags") or result.get("issues") or result.get("payable") is None:
                reread = extract_documents(paths, psm=6)
                second_result = adjudicate(claim_id, reread, seen, network=True)
                result = prefer_reread(result, second_result)
            results[claim_id] = result
    elapsed = time.perf_counter() - started

    amount_errors = []
    decisions_correct = 0
    fields_correct = 0
    for expected in gold:
        actual = results[expected["claim_id"]]
        amount_error = abs(
            int(actual.get("payable") or 0) - int(expected["payable_amount"])
        )
        amount_errors.append(amount_error)
        decision_matches = actual["decision"] == expected["decision"]
        decisions_correct += decision_matches
        case_fields = 0
        for expected_name, result_name in FIELDS.items():
            matched = actual.get(result_name) == expected.get(expected_name)
            fields_correct += matched
            case_fields += matched
        status = "PASS" if amount_error == 0 and decision_matches else "MISMATCH"
        print(
            f"{status} {expected['claim_id']}: expected "
            f"{expected['decision']} INR {expected['payable_amount']}; got "
            f"{actual['decision']} INR {actual.get('payable')}; "
            f"fields {case_fields}/{len(FIELDS)}; flags {actual.get('flags', [])}"
        )
    count = len(gold)
    print(f"claims: {count}")
    print(f"amount exact: {sum(error == 0 for error in amount_errors)}/{count}")
    print(f"mean absolute amount error: {sum(amount_errors) / count:.2f} INR")
    print(f"decision accuracy: {decisions_correct}/{count} ({decisions_correct / count:.1%})")
    print(f"exact-field F1: {fields_correct}/{count * len(FIELDS)} ({fields_correct / (count * len(FIELDS)):.1%})")
    print(f"latency: {elapsed:.2f}s total, {elapsed / count:.2f}s/claim")
    print("LLM cost: INR 0.00/claim (local OCR only; compute costs excluded)")


if __name__ == "__main__":
    run()
