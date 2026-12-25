# Where everything is (updated 7 Dec 2026, after the evaluation tools)

## 1. Your computer (the permanent copy)
| Place | What | Rule |
|---|---|---|
| D:\gold_app\assistant\ | this pipeline: code (cardlib, imagelib, splitlib, claimlib, claimwords ...), config.toml, tests, notes, data\ | the only place new files are written |
| D:\gold_app\assistant\data\ | cards.jsonl, image_manifest.csv, splits.csv, lot_splits.csv, claim_lexicon.json, examples_train / validation / test .jsonl (+ examples_report, examples_manifest, examples_preview, examples_rejected), example_selftest_report.txt, reports | generated; safe to rebuild except lot_splits.csv and splits_freeze.json (keep those). The examples_*.jsonl are the files that go to Colab for training |
| D:\gold_app\assistant\data\runs\ | evaluation results: eval_<system>_<split>.txt/.json, preds_*.jsonl (answers), run_ledger.jsonl (one line per scored run, hash-chained) | written by evaluate.py; never edit the ledger by hand (ledger.py verify checks it) |
| D:\gold_app\assistant\data\review\ | review_1_12.html (the page), review_1_12_sample.json (which 200), review_1_12_results_claude.json (Claude's ratings, reviewer named in the file), review_1_12_results_human.json (your spot-check, copied by review_import.py), spot_check_20.txt (which 20 to rate), review_1_12_summary.txt/.json | page by review_pack.py; summary by review_import.py; keep all of it, it is the evidence for step 1.12 |
| D:\gold_app\assistant\data\colab_pack.zip | the training package for Colab (contains Louvre photos) | PRIVATE: your Drive only, never shared or published |
| Desktop\egyptain lakehouse\1_Gold_Layer_Datasets, 2_Flattened_Gold_Layer_Dataset | Gold CSV files | read only |
| D:\data\bronze\ | raw Met / Cleveland / Louvre files, photos (images, images_extra), fingerprints (embeddings_all), louvre_photos\louvre_image_credits.csv | read only |
| D:\gold_app\viewer\data\ | Louvre title translation | read only |
| D:\gold_app\PROJECT_MAP.md, viewer\notes\viewer_guide.txt | the project map and the Viewer notes | read only |

## 2. The cloud workspace (temporary, where the code is first written and tested)
- /home/claude/assistant : working copy. Holds the 199 MB cards.jsonl built there; your computer builds its own.
- /mnt/user-data/uploads : read-only snapshots of your files, copied when needed. If it differs from your computer, your computer is right.
- /mnt/user-data/outputs/assistant : staging for files sent to your computer.

## 3. The plan documents (claude.ai)
- Arabic plan: https://claude.ai/artifact/K1pLDSbTVVxUXkM2ZZcqNk
- English plan: https://claude.ai/artifact/JpCrpFnYoB1noDSKZw9Ji6
- Known numbers to correct in both: "44,856 objects" means objects WITH photos (of 69,250); the 8,516 figure; visitors are English; training on Colab.

## 4. Never published
Louvre photos and anything that could rebuild them, finetune_out\*.pt, raw source files, course slides.
| D:\gold_app\assistant\notes\DEMO_GUIDE.md | what to run and say at the discussion (checks, start order, 7 questions, fallbacks, likely questions) | read the night before |
