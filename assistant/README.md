# assistant

Ma'at: retrieval of record cards, a fine-tuned Gemma 4 E4B that answers only from the cards, a claim checker, and photo heads (period, object type, findspot, material, Egyptian check).

Nothing here writes to Gold, Silver or Bronze; the sources are only read.

## Main parts

| Part | Files |
|---|---|
| Record cards | `cardlib.py`, `build_cards.py` |
| Claim checker | `claimlib.py`, `claimwords.py`, `build_claim_lexicon.py`, `check_answers.py` |
| Training examples and splits | `examplelib.py`, `build_examples.py`, `splitlib.py`, `build_splits.py` |
| Fine-tuning | `colab_train.ipynb`, `kaggle_train.ipynb`, `make_train_package.py` |
| Evaluation | `evaluate.py`, `evallib.py`, `eval_protocol.json`, `score_run.py`, `results/` |
| Serving | `model_server.py`, `ask_api.py`, `ask_engine.py`, `start_all.py` |
| Photo analysis | `gemma_analyze.py`, `gemma_vision.py`, `assistant_heads.py`, `eval_gemma_*.py`, `train_gemma_gate.py` |
| Tests | `tests/` (run `python -m pytest tests -q`) |

## Typical run

```bash
python build_cards.py                 # record cards from Gold
python build_splits.py                # train / validation / test split by acquisition lot
python build_claim_lexicon.py         # materials, places and rulers used by the checker
python build_examples.py              # training examples
python -m pytest tests -q             # tests
python model_server.py --adapter <path to adapter>
```

The step-by-step development log, with the exact commands and timings, is in `notes/pipeline_log.txt`. Design decisions are in `notes/decisions.md`.
