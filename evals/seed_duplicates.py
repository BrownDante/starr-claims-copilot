import json
import os
from pathlib import Path
from decimal import Decimal

from api.store import connect, initialize
from extraction.ocr import extract_documents
from rules.engine import duplicate_keys


def seed():
    pack_dir = Path(os.environ["CLAIMS_PACK_DIR"])
    claims = json.loads((pack_dir / "claims_index.json").read_text(encoding="utf-8"))
    initialize()
    fingerprints = set()
    for claim in claims:
        paths = [
            pack_dir / "claims" / claim["claim_id"] / filename
            for filename in claim["files"]
        ]
        documents = extract_documents(paths)
        bills = [document for document in documents if document["kind"] == "bill"]
        lines = [line for bill in bills for line in bill.get("lines", [])]
        amount = sum((value for _, value in lines), start=Decimal(0))
        if not bills:
            continue
        admission = next(
            (document.get("adm") for document in documents if document.get("adm")),
            None,
        )
        discharge = next(
            (document.get("dis") for document in documents if document.get("dis")),
            None,
        )
        hospital = next(
            (bill.get("hospital") for bill in bills if bill.get("hospital")), None
        )
        fingerprints.update(
            (fingerprint, claim["claim_id"])
            for fingerprint in duplicate_keys(
                bills, amount, admission, discharge, hospital
            )
        )
    with connect() as conn:
        with conn.cursor() as cursor:
            cursor.executemany(
                """
                INSERT INTO duplicate_fingerprints (fingerprint, claim_id)
                VALUES (%s, %s)
                ON CONFLICT (fingerprint) DO NOTHING
                """,
                sorted(fingerprints),
            )
    print(f"claims indexed: {len(claims)}")
    print(
        "unique fingerprints: "
        f"{len({fingerprint for fingerprint, _ in fingerprints})}"
    )
    print(f"claim-fingerprint associations: {len(fingerprints)}")


if __name__ == "__main__":
    seed()
