import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rules import engine as E
from test_change import claim


def test_bill_continuation_pages_are_combined_and_exact_repeats_skipped():
    docs = claim()
    first = next(document for document in docs if document["kind"] == "bill")
    first["total"] = None
    continuation_text = (
        "FINAL BILL\n"
        "Bill No: T/2027-02-10/S\n"
        "Amount (Rs)\n"
        "Nursing charges 1,000.00\n"
        "TOTAL 21,000.00\n"
    )
    continuation = dict(E.parse(continuation_text), file="bill.pdf", page=2, text=continuation_text)
    first["page"] = 1

    result = E.adjudicate(
        "claim-a", docs + [continuation, dict(continuation)], {}, network=True
    )

    assert result["billed"] == 21_000
    assert [line["item"] for line in result["ledger"]].count("Nursing charges") == 1


def test_sum_insured_is_applied_after_other_deductions():
    docs = claim(si="10,000", lines=(("Pharmacy", 20_000),))
    result = E.adjudicate("claim-a", docs, {}, network=True)

    assert result["payable"] == 10_000
    assert "sum insured ceiling" in result["why"]
    assert sum(line["payable"] for line in result["ledger"]) == result["payable"]
    assert all(
        {"item", "billed", "payable", "rule_id", "clause", "source_file", "page", "box"}
        <= line.keys()
        for line in result["ledger"]
    )


def test_rejection_with_fraud_flag_remains_query():
    docs = claim(
        adm="2027-02-10",
        dis="2027-02-13",
        diag="Cataract (H25.9)",
        lines=(("Pharmacy", 20_000),),
    )
    bill = next(document for document in docs if document["kind"] == "bill")
    bill["total"] = 1
    result = E.adjudicate(
        "claim-a", docs, {}, network=True, first_start="2026-01-01"
    )

    assert result["payable"] == 0
    assert result["flags"] == ["total_mismatch"]
    assert result["decision"] == "query"

def test_unreadable_printed_total_is_a_quality_issue_not_a_fraud_flag():
    documents = claim()
    bill = next(document for document in documents if document["kind"] == "bill")
    bill["total"] = None

    result = E.adjudicate("claim-a", documents, {}, network=True)

    assert result["decision"] == "query"
    assert result["flags"] == []
    assert "printed bill total unreadable" in result["issues"]


def test_waiting_period_rejects_an_illness_within_30_days():
    result = E.adjudicate(
        "claim-a", claim(), {}, network=True, first_start="2027-01-20"
    )

    assert result["decision"] == "reject"
    assert result["payable"] == 0


def test_specific_treatment_waiting_period_rejects_cataract():
    result = E.adjudicate(
        "claim-a",
        claim(diag="Cataract (H25.9)"),
        {},
        network=True,
        first_start="2026-01-01",
    )

    assert result["decision"] == "reject"
    assert result["payable"] == 0


def test_policy_exclusion_rejects_cosmetic_treatment():
    result = E.adjudicate(
        "claim-a", claim(diag="Cosmetic treatment"), {}, network=True
    )

    assert result["decision"] == "reject"
    assert result["payable"] == 0


def test_reread_cannot_erase_a_confirmed_duplicate_bill():
    first = {
        "decision": "query",
        "payable": 100,
        "flags": ["duplicate_bill"],
        "issues": [],
    }
    second = {"decision": "approve", "payable": 100, "flags": [], "issues": []}

    result = E.prefer_reread(first, second)

    assert result["decision"] == "query"
    assert result["flags"] == ["duplicate_bill"]


def test_duplicate_bill_number_is_flagged_only_across_claims():
    documents = claim()
    bill = next(document for document in documents if document["kind"] == "bill")
    fingerprint = "bill_number:" + bill["bill_no"].casefold()

    duplicate = E.adjudicate("claim-b", documents, {fingerprint: "claim-a"}, network=True)
    same_claim = E.adjudicate("claim-a", documents, {fingerprint: "claim-a"}, network=True)

    assert "duplicate_bill" in duplicate["flags"]
    assert "duplicate_bill" not in same_claim["flags"]

def test_duplicate_bill_image_hash_is_flagged_across_claims():
    documents = claim()
    bill = next(document for document in documents if document["kind"] == "bill")
    bill["sha256"] = "a" * 64

    result = E.adjudicate(
        "claim-b", documents, {"image:" + bill["sha256"]: "claim-a"}, network=True
    )

    assert "duplicate_bill" in result["flags"]


def test_same_date_bill_dates_trigger_daycare_if_summary_dates_are_unreadable():
    documents = claim(dis="2027-02-10")
    summary = next(document for document in documents if document["kind"] == "discharge")
    summary["adm"] = None
    summary["dis"] = None

    result = E.adjudicate("claim-a", documents, {}, network=True)

    assert result["claim_type"] == "daycare"
