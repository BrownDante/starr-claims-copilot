import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest

from rules import engine as E
from test_change import claim


@pytest.mark.skipif(
    not os.environ.get("CLAIMS_PACK_DIR") or not os.environ.get("CLAIMS_OCR_DIR"),
    reason="gold OCR cache is not configured",
)
def test_gold_amounts_and_decisions():
    claims = E.load()
    seen = {}
    results = {
        claim_id: E.run(claim_id, documents, seen)
        for claim_id, (_, documents) in claims.items()
    }
    gold_path = os.path.join(os.environ["CLAIMS_PACK_DIR"], "gold_set_20.json")
    gold = json.loads(open(gold_path, encoding="utf-8").read())

    assert all(results[row["claim_id"]]["payable"] == row["payable_amount"] for row in gold)
    assert all(results[row["claim_id"]]["decision"] == row["decision"] for row in gold)


def test_ledger_totals_match_payable_when_no_policy_cap_applies():
    documents = claim(lines=(("Pharmacy", 8_000),))
    result = E.adjudicate("claim-a", documents, {}, network=True)

    assert sum(line["payable"] for line in result["ledger"]) == result["payable"]
