# Egyptian Antiquities Provenance Lakehouse - project map

> Note: this map describes the full working folder. Earlier-stage experiment scripts listed below (image-model and gate experiments) are not part of this repository; the scripts included here are the ones in `assistant/`, `data_pipeline/` and `viewer/`.


Updated on 4 December 2026 after the image-model work and the clean-up. It describes what is where **today**. Old versions that
have a newer copy were removed (to the Recycle Bin) on 4 December; nothing in this file refers to them any more.

## 1. The places

| Place | What it holds | Touch it? |
|---|---|---|
| `D:\gold_app` | all Python code of the models, the Viewer (Image Lab), the Gold Explorer (Flutter), the model outputs | yes, carefully: commands use these paths |
| `D:\data\bronze` | raw downloads, museum photos, photo fingerprints ("embeddings"), the Louvre download | only through the scripts |
| `D:\data\gate` | everything for the "Is this an Egyptian museum piece?" check: non-Egyptian photos, web photos, fingerprints, prompt banks | no (the gate training reads it) |
| `D:\data\EgyptianAntiquitiesLakehouse` | the SQL of the lakehouse: `00_lab`, `01_bronze`, `02_silver`, `03_gold` | **no** |
| `...\Desktop\egyptain lakehouse` | the finished Gold deliverables: Gold CSVs (`1_`, `2_`), the PDF reports (`3_` to `8_`) | the Gold CSVs are read-only sources (Tutor and Eval read them) |
| `...\Desktop\Doctor_Evaluation_Pack` | the pack for the doctor: README, EDA, training, results, diagram, lineage (rebuilt 4 Dec 2026 from the final results) | rebuild it from the files below, do not edit by hand |
| `...\Desktop\data mining` | course slides and the Arabic study notes / talk scripts | not part of the release |
| Desktop `OPEN_VIEWER.bat`, `OPEN_PDFS.bat` | start the Viewer with the right files; open the report PDFs in one window | - |

## 2. `D:\gold_app` file by file

**Scripts**

| File | Job | Writes |
|---|---|---|
| `Embed-Images.py` | photo fingerprints (DINOv2, CLIP) | `embeddings*\<model>.npz` |
| `Merge-Embeddings.py` | joins the Met+Cleveland set and the Louvre set | `bronze\embeddings_all`, `embeddings_all_clip` |
| `Eval-Retrieval.py` | which fingerprint model to use (Met + Cleveland test: DINOv2 small / base / large, CLIP-B/16) | `retrieval_*.csv` |
| `Eval-Neighbors.py` | same-object search, neighbour agreement, fusion with the site model (3 museums) | `image_model_output_v3` |
| `Tutor.py` | explains a photo from its neighbours; `--calibrate` | `tutor_calibration.json`, `object_neighbors_top5.csv` |
| `Train-ImageHead.py` | the trained heads on frozen fingerprints: period, kind, site, material; `--features dino / clip / both` (the deployed head is `both`) | `image_head_output` (final), `features_compare\*` |
| `Train-SiteFusion.py` | site = photo head + record trees (new lots: 80.9% vs 79.5% record-only, 49.2% photo-only) | `site_fusion_output` |
| `Train-SiteModel.py` | the site model from the Gold record | `site_model_output` |
| `EgyptGate.py` | runtime of the Egyptian check (numpy only); the Viewer imports it | - |
| `Train-EgyptGate.py` | check version 1; **its helper functions are imported by version 2: keep it** | `gate_output_trial` |
| `Train-EgyptGate2.py` | check version 2 (the one in use) | `gate_output_v2` (and `gate_output_v3` with `--louvre`) |
| `Eval-WebSet.py` | tests a gate on the web photos | `*_web_report.md`, scores |
| `Finetune-Clip.py` | the fine-tuning experiment (did not help; kept as evidence) | `finetune_out` |
| `Compare-Features.py` | prints DINOv2 / CLIP / both side by side | `features_compare\summary.csv` |
| `RUN_CLIP_ALL.bat` | one command: CLIP fingerprints of all photos, join, the three head runs, comparison (restart-safe) | see above |
| `run_gold_explorer.bat` | starts the Gold Explorer | - |

**Folders**

| Folder | What | Status |
|---|---|---|
| `viewer\` | the Image Lab: `Viewer.py`, `Depth3D.py`, `static\`, `data\`, `tools\`, `notes\viewer_guide.txt` (the one description of every screen and number) | live. Since 4 Dec 2026 Identify shows one answer per line (the head's) with the five closest objects as the evidence |
| `gold_explorer\` | the Flutter Gold Explorer (`lib\`, `assets\`, `web\`); `build\` and `.dart_tool\` are made by Flutter | live |
| `image_head_output\` | the final head (`image_head_final.joblib`, reads DINOv2 + CLIP-L/14 side by side), report, confidence table, era suggestions for undated Louvre objects, per-museum labels, `RUN_INFO.txt` | live: the Viewer reads it (`--head`; it also needs `--clip-emb`) |
| `image_head_both\` | the output of the full `--features both` run: identical files to `image_head_output\` | duplicate; safe to delete (kept until you decide) |
| `image_model_output_v3\` | neighbours, same-object search, agreement, fusion, tutor calibration (3 museums) | live: the Viewer and the Tutor read it |
| `site_fusion_output\` | the site fusion results and the suggestions for objects without a site | live |
| `site_model_output\` | the site model: tables + two `.joblib` files | live |
| `gate_output_v2\` | **the deployed gate** (`egypt_gate.npz`, cut-off 0.317), report, groups, ablation, web-photo test | live |
| `gate_output_v3\` | gate with the Louvre in the collection: web test 78.2 balanced vs 80.3 for v2 | experiment, **not adopted**; kept as evidence |
| `gate_output_trial\` | gate version 1 (it learned the museum's photographing style) | superseded; kept as evidence |
| `finetune_out\` | report, scores and log of the fine-tuning | kept as evidence |
| `features_compare\` | made by `RUN_CLIP_ALL.bat`: head with DINOv2 / CLIP / both | evidence of the quick CLIP test (4 Dec); `both\image_head_final.joblib` is the quick-run head, replaced by the full-run head in `image_head_output` |
| `export\` | `gold_data.json` for the Explorer + the SQL / PowerShell that make it | live |
| `notes\` | `licences.md`, `api_version_backlog.md` | keep (goes to the release docs) |

Removed on 4 Dec 2026 (all have a newer copy): `image_model_output` (replaced by `_v3`), `viewer\v15_louvre`, the nine old Viewer backups in `_archive`,
`gate_output_v2_web_with_louvre` (same content as `gate_output_v2`), `Cleanup-Project.ps1` (one-time script), all `__pycache__`, the old
`Desktop\Egyptian Antiquities Provenance Lakehouse.zip`, and the old retrieval copies in the pack and in `6_Modeling`.

## 3. `D:\data\bronze`

- Raw sources: `met_objects.csv.txt`, `met_objects_clean.tsv`, `cleveland_objects.csv`, `louvre_objects.csv` (+ `louvre_parts\`), `pleiades_places.csv`, `wikidata_sites.csv`, `wikidata_pharaohs.csv`. Re-downloadable, **not for GitHub**.
- Photos: `images\{met,cleveland,louvre}`, `images_extra\...`. **Never on GitHub** (Louvre terms). The Louvre download is in `louvre_photos\`. It was **stopped on purpose at about 85.5%** (final set, decided 4 Dec 2026; nothing is downloading); 3,034 placeholder photos are dropped by the models.
- Fingerprints: `embeddings\` (Met + Cleveland), `embeddings_louvre\`, `embeddings_all\` (the three museums joined; the Viewer reads `dinov2-base.npz` here), `embeddings_all_clip\` (DINOv2 + CLIP-L/14, made by `RUN_CLIP_ALL.bat`), `embeddings_zs_sample\` (CLIP-L/14 of an Egyptian sample, read by gate v2), `embeddings_louvre_partial\` (**still needed**: it is the default `--dino` of `Train-EgyptGate2.py`, the set gate v2 was trained with).
- `tools\`: `Check-Env.py`, `Check-Images.py`, `Get-ExtraViews.py`, `Get-GateData.py`, `Get-CommonsSets.py`, `Get-EgyptImages.ps1`, `Make-LouvreJobsPartial.py`. Paths inside are absolute: `py -3.14 D:\data\bronze\tools\Check-Images.py`.
- Left in the root on purpose: the raw files the SQL loaders read by exact name, `image_jobs.csv`, `image_log.csv`, the extra-views files, and the Louvre download scripts.

## 4. `D:\data\gate`

`images\` and `web\` (photos), `gate_jobs.csv`, `gate_images.csv`, `web_exclude.csv`, `gate_data_report.txt`; fingerprints `embeddings\` (gate v2), `embeddings_web\` (web test), `embeddings_zs_l14\`, `embeddings_trial\` (gate v1 only); prompt banks `prompt_bank_l14.npz` (**used by v2**), `prompt_bank_b16.npz` and `prompt_bank_l14_mirror.npz` (not used by v2); `Make-PromptBank.py`.

## 5. What the numbers are (short; the full text is in `viewer\notes\viewer_guide.txt` and the evaluation PDF)

New lots = whole lots / inventory series held out, the number to quote. 80,816 photos, 44,856 objects (Met 13,005, Cleveland 1,371, Louvre 30,480).
Period 65.3%, kind 81.9%, site 50.4% (commonest answer 17.7%), material 71.0% (18.6%) (head = DINOv2 + CLIP-L/14; the DINOv2-only head gave 63.9 / 81.3 / 47.0 / 70.4).
New museum (strictest): period 47.3 / 30.6 / 37.8 (Met / Cleveland / Louvre), site near chance. Same-object search over 3 museums: 0.411 at 1, 0.524 at 5, 0.566 at 10.
Egyptian check (gate v2): held-out museums 84.6% accepted / 79.4% rejected, AUROC 0.912; web photos 83.5 / 77.2.

## 6. Still open (your decision, nothing here moves by itself)

1. **CLIP in the head: done (4 Dec 2026).** The full test favoured DINOv2 + CLIP-L/14 (better in 18 of 20 comparisons, equal in 1, worse in 1: period on a new Louvre, 40.0 to 37.8), so it is deployed and every document was refreshed. The Viewer needs the CLIP file (`--clip-emb`, default path is right) and the Egyptian check on. The site + record test (Train-SiteFusion.py) still uses the DINOv2-only photo head and was not repeated.
2. `met_objects_clean.tsv` (335 MB) is read by no script or SQL file that was checked.
3. `S_ALL_silver.sql` and `G_ALL_gold.sql` are older (by minutes) than the numbered parts; not compared yet.
4. Names to fix at release time only (commands use them today): the folder `egyptain lakehouse` (typo), `Data_Lineage_Diagram.png.png`, `D6_gold_documentation_gap .sql`, `louvre_part_01.csv.csv`.
5. `data mining\dis\...\Doctor_Talk_Script_Full.pdf` (28 Nov) still tells the old image story ("DINOv2 without training"); the new Arabic speaking notes (`Modeling_Speaking_Notes_AR.pdf`) replace that part.
6. Publishing (hosting, GitHub release, paper) is on hold until you say.

## 7. Never publish

Louvre photos and anything derived from them that could rebuild a photo; `gold_explorer\.dart_tool\chrome-device`; `finetune_out\*.pt`; the course slides; the raw source files (link to the sources instead); `*.joblib` and `*.npz` belong in Releases / Zenodo, not in the git history.
