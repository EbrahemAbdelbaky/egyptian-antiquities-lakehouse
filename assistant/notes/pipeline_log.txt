ASSISTANT PIPELINE  (D:\gold_app\assistant)
===========================================
The museum-visitor assistant: retrieval of record cards + a fine-tuned model that answers
only from the cards. This folder is separate from the Viewer and from the SQL lakehouse.
Nothing here writes to Gold, Silver or Bronze: the sources are only read.

Where we are (plan phase -> step)
  Phase 1  Scaffold and data pipeline
    1.1-1.4  column inventory, field profiling, project files, card design   (done)
    1.5      folder + config.toml                                            (done)
    1.6      card builder                                                    (done, 29 tests)
    1.7      image manifest (which photos, which credit)                     (done, 14 tests)
    1.8      split by lot (train / validation / test)                        (done, 18 tests)
    1.9      claim checker (rejects a date, material or place not on the card)   (done, 52 tests)
    1.10     example generator (the 7 question types, 15% edge cases)   (done, 46 tests)
    1.11     evaluation protocol + run ledger (frozen before any training)
    1.12     200 examples reviewed  -> Phase 1 gate (done by Claude on 7 Dec, NOT a human; a 20-example human spot-check is compared - see below)

Run (Python 3.14, the same one the Viewer uses; `python` alone is the Microsoft Store shortcut and does not work)
  cd D:\gold_app\assistant
  py -3.14 build_cards.py                 -> data\cards.jsonl (69,250 cards, ~15 s)
  py -3.14 build_image_manifest.py        -> data\image_manifest.csv (~3 s)
  py -3.14 build_image_manifest.py --dhash   (optional, once: opens the photos of objects with 2+ photos
                                              to drop near-identical pictures; needs Pillow; cached)
  py -3.14 build_splits.py                -> data\splits.csv, lot_splits.csv, splits_report.txt (~3 s)
  py -3.14 build_splits.py --freeze       (after you have read the report: freezes the test set)
  py -3.14 build_claim_lexicon.py         -> data\claim_lexicon.json (the materials, places, rulers the cards really use, ~10 s)
  py -3.14 claim_demo.py                  -> data\claim_demo.txt (24 answers, good and bad, checked against real cards)
  py -3.14 check_answers.py data\answers.jsonl   -> checks a whole file of answers (used from step 1.10 on)
  py -3.14 claim_selftest.py              -> data\claim_checker_report.txt (6,000 cards, ~1 min; --all = every card, ~12 min)
  py -3.14 example_selftest.py            -> data\example_selftest_report.txt (answer templates vs the claim checker on 6,000 cards, ~4 min)
  py -3.14 build_examples.py --counts train=300,validation=60,test=60    a small trial (seconds)
  py -3.14 build_examples.py              -> data\examples_*.jsonl (12,000 / 1,500 / 2,000 examples, ~1 min), report, manifest, preview
  py -3.14 build_examples.py --export-requests    also writes data\draft_requests.jsonl (explain questions for a larger model; train + validation only)
  py -3.14 build_examples.py --drafts <file>      uses a larger model's answers (kept only if the claim checker accepts them)
  py -3.14 -m pytest tests -q             -> all tests
  py -3.14 review_pack.py                 -> data\review\review_1_12.html (the 200 examples on one page: press 1-4, 'Go to number' box, Save the results file)
  py -3.14 review_import.py               -> data\review\review_1_12_summary.txt (Claude's review; if you saved your own ratings from the page they are compared; list of the 20 to rate: data\review\spot_check_20.txt)
  py -3.14 retrieval_eval.py              -> data\runs\retrieval_validation.txt (does the right record come up? validation only; --split test --final for the test)
  py -3.14 model_server.py --adapter D:\gold_app\assistant\data\runs\run1\lora     the trained model on 127.0.0.1:8770 (needs Unsloth; 4-bit, about 4-5 GB of the 6 GB card)
  py -3.14 D:\gold_app\viewer\Viewer.py --cpu                                       the Viewer with the Ask screen (--cpu keeps its photo models off the graphics card)
  py -3.14 start_all.py [--adapter ...\lora] [--demo]                              BOTH, in the right order (model first, then the Viewer), and opens the browser
  py -3.14 question_battery.py                                                   60 visitor questions of every kind: right route, usable answer (data\runs\question_battery.txt)

Files
  config.toml         every path and switch (forward slashes). Edit paths and the image switches here only.
  glossary.py         French -> English tables for Louvre rooms and periods (written for this project)
  cardlib.py          the card builder (read the top docstring first)
  build_cards.py
  imagelib.py         the image manifest rules (read the top docstring first)
  build_image_manifest.py
  splitlib.py         the split by lot (read the top docstring first)
  build_splits.py
  claimwords.py       the word lists of the claim checker (materials, periods, gods, rulers, places, spellings)
  claimlib.py         the claim checker (read the top docstring first)
  build_claim_lexicon.py, claim_demo.py, claim_selftest.py, check_answers.py
  system_prompt.txt   the 8 rules the model gets as its system message (every example starts with it)
  examplewords.py     the wording tables of the example generator (questions, refusals, wrong values to correct)
  examplefacts.py     the answer builders (one per topic, explain, missing, wrong premise) - copy the card's own values
  examplelib.py       the generator: contexts, look-alike cards, the 7 makers, checks, drafts, augmentation recipes
  build_examples.py   the command that writes the example files and the report
  example_selftest.py the templates measured on the real cards
  retrieval.py        text retrieval (BM25 + exact object-number lookup) and the choice of records for a question, with or without a photo
  retrieval_eval.py   measures it on the validation questions
  review_pack.py, review_template.html, review_import.py   step 1.12: the review page and its summary (decisions D72, D73)
  listing.py          questions about MANY objects (lists, counts, summaries of a period / ruler / site, comparisons across the museums, dates, on view), answered from the records without the model (D78-D82)
  start_all.py, question_battery.py, diag_table.py   starting the demo; the question battery; the reading check of the big table (D77)
  ask_engine.py       one question -> records -> model -> guard -> answer (MockModel for demos, HttpModel for the real one)
  ask_api.py          what the Viewer calls: the photo check, the engine, demo / model mode
  model_server.py     the trained model behind a small local web service (/health, /generate)
  make_notebook.py    writes colab_train.ipynb and kaggle_train.ipynb (the training + answering notebooks)
  tests\              test_cards.py, test_images.py, test_splits.py, test_claims.py, test_examples.py, test_retrieval.py, test_ask.py, test_ask_api.py, test_model_server.py, test_notebook.py
  notes\decisions.md          the decision log, one line of reason each
  notes\WHERE_THINGS_ARE.md   where every file lives (your computer / the cloud workspace / the plan docs)
  data\               generated: cards.jsonl, cleaning_log.csv, card_build_report.txt, card_errors.csv (must be
                      empty), sample_cards.txt, image_manifest.csv, image_manifest_report.txt,
                      splits.csv, lot_splits.csv, splits_report.txt, splits_freeze.json (after --freeze),
                      claim_lexicon.json, claim_demo.txt, claim_checker_report.txt,
                      examples_train / validation / test .jsonl, examples_rejected.jsonl, examples_report.txt,
                      examples_manifest.json, examples_preview.txt, example_selftest_report.txt

Needs: Python 3.11+ and pandas (the Viewer already uses both). pytest for the tests:  py -3.14 -m pip install pytest
       Pillow only for --dhash.

The card in one minute
  1. THE MUSEUM'S RECORD  - the museum's words, unchanged. "-> English" = our translation, labelled.
  2. DERIVED BY THE PROJECT - era, ruler, site. Shown only when the match is safe
       (a joint reign gives no ruler; an approximate site match gives no coordinates).
  3. WHAT IS MISSING - "not in this dataset" (the source has no such column)
       is kept apart from "not recorded for this object" (the column exists, this object is empty).
  Photos and credit lines are NOT on the card; the app adds them from image_manifest.csv (join on card_id).

The image manifest in one minute
  One row per photo file. usable = same rule as the Viewer (80,816 photos / 44,856 objects).
  keep = usable and not a repeat. show = keep + the museum's switch + open image (Met, Cleveland)
  + a credit line. (Photos in the Louvre list that are credited to another institution are shown too, with their own credit;
  the switch show_other_holders turns that off.) `show` is the list the app displays and training uses.
  emb_row = the row of the photo in the fingerprint files, so the retrieval index (Phase 2) can use it.

The split in one minute
  Objects from one find or one acquisition are twins. If one is in training and one in the test, the model
  can remember instead of understand. So whole LOTS go to one side (same lot definition as Train-ImageHead.py).
  80 / 10 / 10 inside every museum. lot_splits.csv is the truth: a lot never moves once it is in it.

The claim checker in one minute (step 1.9)
  claimlib.check(answer, card) -> accepted / rejected, with a reason for every rejection. Plain rules, no model:
  the same answer always gets the same verdict. It rejects a number, a year (with BCE/CE), a dynasty, a material,
  a place, a ruler/god/person, a period, a capitalised name, "found / donated / bought", "on display / in storage",
  a topic the card has no field for (inscription, workshop, size ...), "famous / unique / rare", a shared reign
  described as one ruler's "alone", and ordinary words about use, role and setting (funerary, ritual, priest,
  temple ...) when the CARD does not say it. It allows what can be worked out from the card (a century,
  an "about 3,500 years old", "stone" for limestone). A sentence that says "the record does not give X" is not
  checked; a hedge the answer drops, and words that describe a photo (wearing, crown, blue), are warnings.
  Settings: Checker(domain=, visual=, evaluative=) each "error" / "warn" / "off" (a draft written from the card
  alone, without the photo, should use visual="error").
  It cannot tell whether a sentence is true in the world (by design the assistant answers from the card, not from
  memory) and it cannot compare a sentence with the pixels of a photo: sentences with no recognised claim are
  counted as "unchecked" and left to the Phase 5 judge and the 200 hand-reviewed examples.
  Measured on the cards themselves (claim_selftest.py): answers that only repeat a card are never rejected;
  a planted false material / place / ruler / year / dynasty / period / gallery / display / found / gift / use /
  role / "famous" claim is caught every time unless the card itself contains that word.

The example generator in one minute (step 1.10)
  One example = a system prompt + a user turn (the record cards the retrieval step would hand over, a photo marker per
  photo, a question) + the answer the model must learn. The cards are copied into the example, so each file works alone.
  Seven types: fact (one thing asked), explain (tell me about it), photo (a picture; the answer names the closest record),
  missing (the card does not have it: "not in this dataset" vs "not recorded for this object"), premise (the visitor
  states something wrong; the answer corrects it politely), no-match (off topic, outside Egypt, an object not in the
  collection, a blurry or unrelated photo: say what it can help with), follow-up (a second question about the same object).
  15% are boundary cases (missing + premise + no-match). Every answer is written from the card's own values and is checked
  by the claim checker against the right card only; an answer that fails is thrown away and logged in
  examples_rejected.jsonl. Look-alike cards come from the same split, so no test object ever sits inside a training example.
  Read data\examples_preview.txt first (a readable sample), then examples_report.txt (counts, checks, leak tests).
  Rebuilding with the same settings gives the same files; examples_manifest.json holds the data version for the run ledger.
  The test examples exist but the test set is not frozen until you run  py -3.14 build_splits.py --freeze.

PHASE 5 - EVALUATION (step 1.11 and after)
  py -3.14 evaluate.py --baseline oracle --split validation        a trivial system (oracle shuffled refuse_all first_card)
  py -3.14 evaluate.py --predictions data\runs\run1\preds_finetuned_test.jsonl --split test --name gemma4-e4b-qlora --final
  py -3.14 evaluate.py --predictions A.jsonl --compare B.jsonl --split test --name A    paired comparison of two systems
  py -3.14 ledger.py verify                                         is the run ledger intact?   (ledger.py list = all runs)
  Predictions file: one JSON per line {"id": ..., "answer": ...}. Reports go to data\runs\eval_<name>_<split>.txt / .json.
  evallib.py = the scoring rules and statistics, baselines.py = the trivial systems, eval_protocol.json = the frozen protocol.
  The test set is scored only with --final (written to the ledger). See notes/decisions.md D62-D66.
