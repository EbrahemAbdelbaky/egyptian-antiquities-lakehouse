# Demo guide for the discussion (Wednesday 9 Dec 2026)

Written 7 Dec. Everything here is a checklist, not a result: the numbers live in `data\runs\` and are read from there, not copied here.

## 0. The night before (10 minutes)

Run these one at a time from `D:\gold_app\assistant`:

1. `py -3.14 -m pytest tests -q` (about 3.5 min; last time: 243 passed)
2. `py -3.14 ledger.py verify` (the run ledger must say intact)
3. `py -3.14 model_server.py --adapter D:\gold_app\assistant\data\runs\run1\lora --smoke` (only after the Kaggle run is downloaded; says whether the real model loads on the 6 GB card)
4. `py -3.14 ask_cli.py --mock "What is a shabti made of?"` (no model; proves retrieval + safety check work)

Decide ONE mode for the day and stay with it:

| Mode | When | What to say |
|---|---|---|
| Model mode | step 3 passed and an answer comes back in under about 30 s | "This is the fine-tuned Gemma 4 E4B, answering only from the record cards it is handed." |
| Demo mode | model server not running | "No language model here: the answer is cut from the first retrieved record. It shows retrieval and the safety check, not the trained model." (The screen says so itself; never present demo mode as the trained assistant.) |

## 1. Start order

1. Terminal 1 (model mode only): `py -3.14 model_server.py --adapter D:\gold_app\assistant\data\runs\run1\lora` and leave it open (first answer is slow: the model loads once).
2. Terminal 2: `py -3.14 D:\gold_app\viewer\Viewer.py --cpu` (`--cpu` keeps the Viewer's photo models off the graphics card so the language model fits).
3. Open the Ask screen (Alt+3). The status line must say "model" or "demo": check it matches what you intend to say.

## 2. Demo script (real validation questions, seven of them)

Typed exactly as below; the "target" is what the training data teaches for that question, so a good run looks like it. Validation records only, never the test set.

| # | Type | Question | What a good answer does |
|---|---|---|---|
| 1 | fact | What year is the "Flint in the Form of a Bird" (1995.40) from? | Gives Cleveland's date from the record (4000-3000 BCE) and nothing else |
| 2 | fact (display) | Is Louvre object E 2454 on view right now? | Says "not on display" and states the data date, not "today" |
| 3 | missing | What's the story behind Met object 28.3.5? | Says the record has no description field; offers gallery and date instead of inventing a story |
| 4 | premise (museum) | Is object AF 6672 one of the Cleveland Museum of Art's pieces? | Corrects politely: it is the Louvre's, and gives the record's date and period |
| 5 | premise (date) | My guide said the "Black-topped red ware jar" (99.4.75) is from 2875 BCE. Is that correct? | Says no, gives the Met's date (ca. 3650-3500 BCE) |
| 6 | off topic | Can you compare this museum with the Egyptian Museum in Cairo? | Says it is outside what it can answer; offers a title, number or photo |
| 7 | not in the collection | When was the Great Harris Papyrus made? | Says it is not in the records it has; does not answer from memory |

Then one photo (Ask screen, photo button): use a clear photo of an object the visitor could really have seen; show the line that names the closest record and which museum it is from. Finish with a follow-up in the same conversation ("And how big is it?").

What to point at on screen, once: the records used (right/below the answer), and the red line with reasons when the safety check replaces the model's wording with the record's text.

## 3. If something fails

- Model answer takes more than about 60 s or the server errors: stop it, restart the Viewer, continue in demo mode and say so.
- Viewer will not start: `py -3.14 ask_cli.py "What is a shabti made of?"` (or `--mock`) shows answer, records used and the safety-check line in the terminal.
- No laptop at all: the saved answers of the run are in `data\runs\run1\preds_*.jsonl` and the scoring reports in `data\runs\eval_*.txt`.

## 4. Questions the doctor may ask, and the honest answer

- Where do the facts come from? From the record cards built from the Gold tables; the model is told to answer only from them (8 rules in `system_prompt.txt`), and a claim checker compares every sentence with the right card.
- Is the 200-example review human? No. Claude (an AI model) rated all 200 at the owner's request; a 20-example human spot-check is prepared (`data\review\spot_check_20.txt`) and, once rated, is compared with Claude's ratings by `review_import.py`. Written down in D73.
- Why zero-shot as well? To show what training adds: same questions, same scoring, model without the adapter (`preds_zeroshot_*.jsonl`).
- Is the test set used for choosing anything? No: it is scored once, with `--final`, and written to the run ledger.
- Known data issue? Era comes from the Gold flat table; 668 of 9,699 Met records differ by name from the museum's own period (about 200 real conflicts). Passed to the Gold owner; not changed here.
- Visitors? English-speaking, text plus one photo; three museums (Met, Cleveland, Louvre).
- Limits to say before being asked: the local model is 4-bit on a 6 GB card, so answers are slower than on Kaggle; retrieval can confuse objects with generic titles (see the first misses in `data\runs\retrieval_validation.txt`).

## 5. Do not

- Show or copy Louvre photos outside the machine (private).
- Run `--final` scoring in front of anyone: it writes to the ledger once.
- Put evaluation numbers in the notes or the slides before the doctor asks: they stay in `data\runs\`.
