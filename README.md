# One problem, one crew visit

**Team 12 · Case 08 · Novograd · Product Development HW6**

This is our working prototype for road complaints in Novograd. It checks whether a new report may describe a problem that was already reported. The analyst can compare the reports, approve or reject the suggestion, and save the decision.

We built it around **Design A from our final HW5**: simple matching rules and a human check. It is not a replacement for the My Novograd portal. It does not update real city tickets or cancel crew visits.

## Run the prototype

Use **Python 3.11 or newer**. Open a terminal in this folder.

Install the packages once:

```bash
python3 -m pip install -r requirements.txt
```

Then start the whole prototype with one command:

```bash
python3 app.py
```

Open **http://127.0.0.1:8501/**. You do not need an account, an API key, or a database setup. The app creates its local decision log when it starts. Press `Ctrl+C` to stop it.

If port 8501 is busy, use `python3 app.py --port 8502` and open `http://127.0.0.1:8502/`.

## Three cases for our live demo

| Case | New report | Earlier report | What to show |
|---|---|---|---|
| Typical | `R0505848` | `R0504789` | Two reports about a sidewalk problem while the earlier ticket is open. The app suggests a duplicate. |
| Hard | `R0557638` | `R0544242` | A similar sidewalk problem after closure. The app suggests a return, **not** a saved crew visit. |
| Failure | `R0499041` | `R0491344` | A pothole and a sunken manhole near the same bus stop. The rule suggests a match incorrectly. The analyst rejects it and the reason is saved. |

Select a case on the left, click **Find possible matches**, then use **Approve**, **Reject** or **Needs review**. For the failure case, show the decision log at the bottom of the page.

The failure example is taken from our HW4 manual review. We kept it because HW6 asks us to show what happens when the product is wrong.

Full click-by-click notes: [`docs/DEMO_RUNBOOK_EN.md`](docs/DEMO_RUNBOOK_EN.md).

## What the matching rule checks

- Reports are within **50 metres** of each other.
- Text similarity uses character and word TF-IDF (65% and 35%).
- The threshold is **0.56 for the same category**. Our HW4 code also allowed a different category at the higher threshold of **0.78**; this exception remains in the prototype and is explained in the product notes.
- An earlier ticket that was open at the time of the new report gives a **duplicate candidate**.
- A ticket closed up to **60 days earlier** gives a **return candidate**.
- The analyst checks the suggestion before saving any decision. Nothing is linked automatically in the real portal.

Nikita's original script also explored searching within 150 m on the same street. We have kept that script in `docs/`, but **the 150 m version is not used**. It was not the selected design in HW5.

A text similarity score is just a score. It is **not** the probability that two reports are about the same physical problem.

## Files

```text
app.py                       local HTTP app and SQLite decision log
matching.py                  data cleaning and rule-based matching
static/index.html            analyst interface
data/reports_dev.csv.gz       development reports used by the app
data/frozen_test_inputs.csv.gz  reserved test inputs, not loaded by the app
data/dev_review_labels_100.csv earlier HW4 development review
results/results_table.csv    clear placeholders for the evaluation results
tests/                       engineering and HTTP tests
docs/PRODUCT_LOGIC.md        product flows and rules
docs/PRODUCT_ACCEPTANCE_QA.md  checked requirements and evidence
docs/INTEGRATION_QA.md        technical test report
docs/KNOWN_FAILURES.md       mistakes we know about and how we handle them
docs/DEMO_RUNBOOK_EN.md      live demo steps
docs/HW5_ALIGNMENT.md         how this version relates to final HW5
docs/TEAM_HANDOFF_RU.md      handover notes for the team
docs/nikita_original_algo_for_dups.py  Nikita's supplied original script
```

## Tests

```bash
python3 -m unittest discover -s tests -v
```

**19 engineering tests passed on 7 December 2026** using Python 3.13.5, NumPy 2.3.5, pandas 2.2.3 and scikit-learn 1.8.0. These tests cover the three demo cases, input errors, the decision log, duplicate clicks and the separation between development and reserved test files. See `docs/INTEGRATION_QA.md` for the checks and limits.

These are **software tests**, not the final matching-quality result requested in HW6.

## What is not finished yet

The evaluation and presentation are separate parts of our team work:

- The reserved test period has **372 reports in total, but only 47 road reports**, and no verified duplicate labels. It was also looked at in an earlier exploratory AI-assisted review. This must be disclosed; it should not be presented as a fully unseen test with confirmed accuracy.
- `results/results_table.csv` intentionally says `NOT_MEASURED` for the independent test and the pilot. The person responsible for evaluation needs to add supported results, counts, period and the same metric for both parts.
- We have **not** run a real city pilot, collected real city-user feedback, or demonstrated a reduction in crew dispatches. A simulated pilot is allowed in HW6 but must be identified and calculated consistently.
- The browser interface still needs to be clicked through on the actual presentation laptop. The automated tests checked the server and HTTP flows, not a full browser session on that laptop.
- The final team submission also needs the PDF slides, a separate backup demo video and a ZIP downloaded from GitHub (`Code → Download ZIP`). Do not include `.env` or local SQLite files.

The main limitation is simple: finding two similar complaints **does not prove** that the city avoided a second crew visit. The department would need to confirm that, and the dispatch log would need to support it.

**Source data:** the synthetic Novograd course pack. No resident identities or photo contents are included.
