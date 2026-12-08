# Egyptian Antiquities Provenance Lakehouse

A university project in data mining and data warehousing. It brings the Egyptian collections of three museums (The Metropolitan Museum of Art, the Cleveland Museum of Art and the Louvre) into one SQL Server lakehouse (Bronze, Silver, Gold), links their rulers and find sites to Wikidata, and measures what the museum records do not say.

**Live site (Gold Explorer):** https://ebrahemabdelbaky.github.io/egyptian-antiquities-lakehouse/

## What is in this repository

| Folder | Content |
|---|---|
| `sql/01_bronze/` | Raw load of the three museums, Wikidata and Pleiades (SQL Server scripts E00-E08, image-job scripts, source notes). |
| `sql/02_silver/` | Cleaning, typing, 14 rules, links to Wikidata rulers and sites (`S_ALL_silver.sql` builds the layer). |
| `sql/03_gold/` | Star schema (`G01`-`G05`), gap views (`G06`), ML table (`G07`), flat dataset view with 51 columns (`G08`); `G_ALL_gold.sql` builds the whole layer. |
| `models/` | Site model, photo model (frozen DINOv2 and CLIP features), Egyptian check, evaluation scripts. |
| `assistant/` | Record-card assistant: cards, BM25 retrieval, claim checker, fine-tuning notebooks, evaluation (`evaluate.py`) and 262 tests. See `assistant/README.txt`. |
| `viewer/` | The Viewer (`Viewer.py` and its web pages) with the Ask screen of the assistant. |
| `results/assistant/` | Evaluation of the assistant on 1,370 test questions (fine-tuned and untrained), validation reference runs, claim-checker and retrieval reports, the 50-answer human check. |
| `docs/` | Dataset description, Gold report, EDA, data lineage, project map, licences. |
| `app/` | Gold Explorer, a Flutter web site. It reads one exported file (`assets/gold_data.json`) and calls no server. |
| `.github/workflows/` | Builds the site from `app/` and publishes it on GitHub Pages. |

## How to run

1. **Database** (SQL Server): run `sql/01_bronze/` E00 to E05, then `sql/02_silver/S_ALL_silver.sql`, then `sql/03_gold/G_ALL_gold.sql` and `G08_flat_dataset.sql`. Each Gold script ends with a table of checks that must all say OK.
2. **Models:** the scripts in `models/` read the Gold export and the photo features; paths are set at the top of each script or in its `--help`.
3. **Assistant and Viewer:** edit the paths in `assistant/config.toml`, then `python assistant/start_all.py` (language model, then Viewer, then browser). `--demo` starts without the language model and answers are cut from the records. The trained adapter (372 MB) is not in this repository.
4. **Tests:** `pytest assistant/tests` (262 tests).

## Headline results

| Part | Result |
|---|---|
| Gold dataset | 69,250 objects, 51 columns (Met 28,159, Louvre 39,710, Cleveland 1,381); 36,122 have no recorded site |
| Site model (objects acquired after 1926) | accuracy 0.481, top-3 0.763, against 0.181 for always answering "Other" |
| Photo model (lots never seen) | period 65.3%, kind of object 81.9%, material 71.0%, site 50.4% |
| Assistant (1,370 test questions) | 87.8% success against 65.7% untrained; 0 invented facts against 1.4% |

Not included, on purpose: museum photographs, the raw museum files, the trained adapter, the card and example files (over 250 MB) and the reference PDFs. They can be rebuilt with the scripts, or are available from the authors on request.

## Data sources and licences

- The Metropolitan Museum of Art Open Access (CC0 1.0) and Cleveland Museum of Art Open Access (CC0 1.0)
- Musée du Louvre, collections.louvre.fr (Etalab Open Licence; credit the Louvre; data loaded on 13 November 2026). Louvre images are not used.
- Wikidata (CC0) and Pleiades (CC BY 3.0, DOI 10.5281/zenodo.1193921)
- Fonts: TeX Gyre Pagella (GUST Font License), Carlito (SIL OFL 1.1), DejaVu Sans Mono (Bitstream Vera / DejaVu licence)

The full credits and the licence texts are on the page "Sources and licences" of the site and in `app/web/licenses/`. The site shows no museum image.

This project is not endorsed by, or connected to, the museums or the other data providers named above. The repository has no licence file yet: the licence of the code and of the derived data will be chosen when the project is complete.
