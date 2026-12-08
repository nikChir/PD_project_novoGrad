"""Evaluate the matcher on the frozen test set and write results/results_table.csv.

Run:  python eval_frozen.py

The script re-runs the matcher over every Roads report of the reserved period
(data/frozen_test_inputs.csv.gz) and scores it against the hand labels in
data/frozen_review_labels.csv. Nothing here is fitted: the matcher is built from
the development archive only, exactly as the application builds it.

Labels are written by a reviewer before looking at the `rule_suggested` column.
The three verdicts are:
    same    - the two reports are the same physical problem
    other   - different problems that happen to be close together
    unclear - the texts do not allow a decision
"""


from __future__ import annotations

import csv
from pathlib import Path

import numpy as np
import pandas as pd

import matching as M

ROOT = Path(__file__).resolve().parent
LABELS = ROOT / "data" / "frozen_review_labels.csv"
FROZEN = ROOT / "data" / "frozen_test_inputs.csv.gz"
OUT = ROOT / "results" / "results_table.csv"

PERIOD = "2026-08-15 to 2026-08-31"


def suggested_pairs(matcher: M.RoadMatcher) -> pd.DataFrame:
    """Every pair the application would actually show to an analyst."""
    frozen = pd.read_csv(FROZEN)
    frozen["cat"] = frozen["category"].map(M.canonical_category)
    roads = frozen[frozen["cat"] == "roads"]

    rows, statuses = [], []
    for _, r in roads.iterrows():
        answer = matcher.suggest(
            {
                "report_id": r["report_id"],
                "created_at": r["created_at"],
                "text": r["text"],
                "category": r["category"],
                "lat": r["lat"],
                "lon": r["lon"],
            }
        )
        statuses.append(answer["status"])
        for c in answer.get("candidates", []):
            rows.append(
                {
                    "new_id": c["new_report_id"],
                    "old_id": c["old_report_id"],
                    "match_type": c["match_type"],
                    "similarity": c["text_similarity"],
                    "distance_m": c["distance_m"],
                }
            )
    return pd.DataFrame(rows), pd.Series(statuses), len(roads)


def main() -> None:
    matcher = M.RoadMatcher()
    shown, statuses, n_roads = suggested_pairs(matcher)

    if not LABELS.exists():
        raise SystemExit(f"Labels not found: {LABELS}. Fill the verdict column first.")
    labels = pd.read_csv(LABELS)
    labels["verdict"] = labels["verdict"].fillna("").str.strip().str.lower()

    unlabelled = int((labels["verdict"] == "").sum())
    if unlabelled:
        print(
            f"note: {unlabelled} of {len(labels)} pairs have no verdict yet. "
            "Precision is reported over the labelled pairs; recall needs the rest."
        )

    key = labels.set_index(["new_id", "old_id"])["verdict"].to_dict()

    # Precision: of the links the rule put in front of an analyst, how many are real.
    shown_verdicts = [key.get((r.new_id, r.old_id), "unclear") for r in shown.itertuples()]
    n_shown = len(shown_verdicts)
    n_same = sum(1 for v in shown_verdicts if v == "same")
    n_other = sum(1 for v in shown_verdicts if v == "other")
    n_unclear = sum(1 for v in shown_verdicts if v == "unclear")
    decided = n_same + n_other
    wrong_share = (n_other / decided) if decided else float("nan")

    # Misses: pairs a reviewer called the same problem that the rule never showed.
    shown_keys = {(r.new_id, r.old_id) for r in shown.itertuples()}
    missed = labels[
        (labels["verdict"] == "same")
        & ~pd.MultiIndex.from_frame(labels[["new_id", "old_id"]]).isin(shown_keys)
    ]
    n_missed = len(missed)
    real_total = n_same + n_missed
    recall = (n_same / real_total) if real_total else float("nan")

    print(f"Frozen period {PERIOD}")
    print(f"  Roads reports fed to the matcher : {n_roads}")
    print(f"  statuses                         : {statuses.value_counts().to_dict()}")
    print(f"  pairs shown to an analyst        : {n_shown}")
    print(f"  of them same / other / unclear   : {n_same} / {n_other} / {n_unclear}")
    print(f"  wrong approved links             : {wrong_share:.1%} (threshold <5%)")
    print(f"  real repeats the rule never showed: {n_missed}")
    print(f"  recall on labelled pairs         : {recall:.1%}")

    rows = [
        {
            "source": "HW6 frozen test set",
            "dataset_period": PERIOD,
            "n_cases": f"{n_roads} Roads reports, {len(labels)} candidate pairs labelled",
            "metric": "wrong links / links shown to an analyst",
            "threshold": "<5%",
            "result": f"{n_other} of {decided} = {wrong_share:.1%}" if decided else "no decided pair",
            "status": "MEASURED",
            "notes": (
                f"Labels written by the evaluation owner; {unlabelled} of {len(labels)} pairs "
                "not yet labelled. The reserved period was inspected earlier in an exploratory "
                "review, so it is not a fully blind sample; disclosed on the results slide."
            ),
        },
        {
            "source": "HW6 frozen test set",
            "dataset_period": PERIOD,
            "n_cases": f"{real_total} labelled real repeats",
            "metric": "real repeats shown / all real repeats found by review",
            "threshold": "not specified",
            "result": f"{n_same} of {real_total} = {recall:.1%}" if real_total else "none labelled",
            "status": "MEASURED",
            "notes": (
                f"Counted over pairs within 50 m and inside the time window only; {unlabelled} "
                "pairs still unlabelled, so this is a lower bound on the misses."
            ),
        },
        {
            "source": "HW4 development",
            "dataset_period": "2024-09 to 2026-08-14",
            "n_cases": "100",
            "metric": "manual review of selected matching pairs",
            "threshold": "not a frozen-test threshold",
            "result": "88 correct / 6 incorrect / 6 uncertain",
            "status": "DEVELOPMENT_ONLY",
            "notes": "Previously reviewed pairs; do not claim independent test quality",
        },
        {
            "source": "HW6 crew impact",
            "dataset_period": "to be defined",
            "n_cases": "",
            "metric": "confirmed avoidable crew visits / road reports",
            "threshold": "not specified",
            "result": "",
            "status": "NOT_MEASURED",
            "notes": (
                "Needs the department dispatch log. On 12 months of history only solo dispatches "
                "can be removed, so we do not claim a saving before the pilot measures it."
            ),
        },
    ]
    OUT.parent.mkdir(exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"\nwritten: {OUT}")


if __name__ == "__main__":
    main()
