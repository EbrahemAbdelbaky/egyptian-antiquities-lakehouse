# Egyptian Antiquities Provenance Lakehouse and the Ma'at assistant

Graduation project, Faculty of Computer Science & Engineering (Department of Artificial Intelligence), New Mansoura University.

**Team:** Ebrahim Abdelbaky Ebrahim, Habiba Ahmed Elsalamouni, Ashraqat Ashraf Ahmed
**Supervisors:** Dr. Omar El-Zeki, Eng. Ghada Kamel

## What this is
Museums record Egyptian antiquities in different ways, and many records lack a findspot, a ruler or a date.
This project (1) unifies the records of the Metropolitan Museum of Art, the Cleveland Museum of Art and the Louvre in one documented lakehouse (Bronze, Silver, Gold on SQL Server), linked to Wikidata and Pleiades, and (2) builds **Ma'at**, an assistant on one open model (Gemma 4 E4B) that answers from the record of the object, checks its own claims against that record, and analyses photographs.

Gold dataset: 69,250 objects, 51 columns (28,159 Met, 39,710 Louvre, 1,381 Cleveland).

Measured results (details in the paper):

| Part | Result |
|---|---|
| Chat answers (300 test questions) | 91.7% correct after fine-tuning, 60.7% before; no invented fact found by the claim checker |
| Photo heads, top-1 / top-3 | period 63.7 / 86.8, object type 80.4 / 90.9, findspot 52.3 / 69.4, material 79.8 / 92.5 (%) |
| Egyptian check | accepts 79.9% of Egyptian photos, rejects 87.4% of others (AUROC 0.915) |

## Layout
```
data_pipeline/   01_sources (how the raw data is obtained), 02_bronze, 03_silver, 04_gold (SQL and export scripts)
assistant/       retrieval, record cards, claim checker, evaluation, training notebooks, photo heads, tests, results
viewer/          the web interface (Viewer.py and static/)
docs/            data lineage, dataset description, Gold report, EDA report, project map
```

## What is not in this repository
Raw museum data, the Gold tables, photographs, the fine-tuned adapter and the trained heads are not stored here (size and museum licences).
`data_pipeline/01_sources/SOURCES_AND_LINKS.md` lists where each source comes from; the SQL scripts rebuild Bronze, Silver and Gold from them.
Louvre photographs are used under the university's licence and are not redistributed.

## Running
See `assistant/README.txt` and `viewer/README.txt`. In short: build the Gold database with the scripts in `data_pipeline/`, then start the assistant and the viewer with `assistant/start_all.py`.

## Data licences
Metropolitan Museum of Art: Open Access. Cleveland Museum of Art: Open Access. Louvre: see the museum's terms of use. Wikidata: CC0. Pleiades: CC BY.
