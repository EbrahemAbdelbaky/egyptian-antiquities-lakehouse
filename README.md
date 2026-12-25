# Egyptian Antiquities Provenance Lakehouse and Ma'at

A documented data lakehouse that unifies Egyptian antiquities from three museums, and **Ma'at**, a museum-visitor assistant that answers from the record of each object, checks its own claims against that record, and analyses photographs.

Graduation project, Department of Artificial Intelligence, Faculty of Computer Science and Engineering, New Mansoura University.

| | |
|---|---|
| **Team** | Ebrahim Abdelbaky Ebrahim, Habiba Ahmed Elsalamouni, Ashraqat Ashraf Ahmed |
| **Supervisors** | Dr. Omar El-Zeki, Eng. Ghada Kamel |

## Why

Museums describe their Egyptian collections in different ways, and many records have no findspot, ruler or date. This project puts the records of the Metropolitan Museum of Art, the Cleveland Museum of Art and the Louvre into one structure (Bronze, Silver, Gold on SQL Server), links them to Wikidata, and builds an assistant on one open model (Gemma 4 E4B) that only says what the record supports.

**Gold dataset:** 69,250 objects, 51 columns (28,159 Met, 39,710 Louvre, 1,381 Cleveland).

## Architecture

```mermaid
flowchart LR
    S[Met, Cleveland, Louvre, Wikidata] --> B[Bronze: raw rows]
    B --> Si[Silver: 20 cleaned tables]
    Si --> G[Gold: 7 tables]
    G --> C[Record cards]
    C --> R[Retrieval]
    R --> M[Gemma 4 E4B, fine-tuned]
    M --> K[Claim checker]
    K --> A[Answer]
    P[Photo] --> F[Gemma fingerprint]
    F --> H[Heads: period, type, findspot, material]
    F --> E[Egyptian check]
```

## Results

Measured on data held out from training (split by acquisition lot, three seeds for the photo heads).

| Part | Result |
|---|---|
| Chat answers, 300 test questions | 91.7% correct after fine-tuning, 60.7% before. The claim checker found no invented fact |
| Photo heads, top-1 / top-3 | Period 63.7 / 86.8, object type 80.4 / 90.9, findspot 52.3 / 69.4, material 79.8 / 92.5 (%) |
| When the findspot guess is confident | About 30% of objects, about 89% of those correct |
| Egyptian check | Accepts 79.9% of Egyptian photos, rejects 87.4% of others (AUROC 0.915) |

Findspot is the hardest task (chance is 11 to 17%), because more than half of the objects have no recorded site.

## Repository layout

```
data_pipeline/   Bronze, Silver and Gold SQL scripts and exports; how each source is obtained
assistant/       Record cards, retrieval, claim checker, fine-tuning notebooks, photo heads,
                 evaluation, tests and results
viewer/          Web interface (Viewer.py, static files, build tools)
docs/            Data lineage, dataset description, Gold report, EDA report, project map
```

Each folder has its own README.

## Getting started

Requirements: SQL Server, Python 3.14 (3.11 or newer should work), and a GPU with about 6 GB for the language model.

```bash
pip install -r requirements.txt
```

1. Obtain the raw data following `data_pipeline/01_sources/SOURCES_AND_LINKS.md`.
2. Build Bronze, Silver and Gold with the scripts in `data_pipeline/02_bronze`, `03_silver`, `04_gold` (in that order).
3. Build the record cards and run the tests: see `assistant/README.md`.
4. Start the assistant and the viewer with `assistant/start_all.py`.

Paths in the scripts follow the original Windows layout (`D:\gold_app`); change them in `assistant/config.toml` and the script arguments for your machine.

## What is not in this repository

Raw museum data, the Gold tables, photographs, the fine-tuned adapter and the trained heads are not stored here, because of size and museum licences. The scripts rebuild everything except the photographs and the trained weights.

## Licences

The code is released under the MIT Licence (`LICENSE`). The museum data keeps its own terms:

| Source | Licence |
|---|---|
| Metropolitan Museum of Art | Open Access |
| Cleveland Museum of Art | Open Access |
| Louvre | Museum terms of use; photographs are used under the university's licence and are not redistributed |
| Wikidata | CC0 |

## Citation

See `CITATION.cff`. The paper will be added to this repository when it is final.
