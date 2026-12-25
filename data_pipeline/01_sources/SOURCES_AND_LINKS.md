# Raw Datasets: sources and links

The raw data is exactly as it came from each source. Nothing is cleaned here.
This folder holds the raw files exactly as downloaded (CSV), the scripts that fetch or merge them, and the links of every source. The SQL scripts in the Bronze folder load them into SQL Server.

| Source | What we took | Link | Licence |
|---|---|---|---|
| Met Museum Open Access | MetObjects.csv (all objects, filtered to Egypt in Silver) | https://github.com/metmuseum/openaccess | CC0 1.0 |
| Met Collection API | image links | https://metmuseum.github.io/ | public-domain images only |
| Cleveland Museum of Art Open Access | objects table | https://www.clevelandart.org/open-access-api | CC0 |
| Cleveland on GitHub | data file | https://github.com/ClevelandMuseumArt/openaccess | CC0 |
| Louvre collections | CSV export of the Egyptian department | https://collections.louvre.fr | see terms below |
| Louvre terms of use | | https://collections.louvre.fr/en/page/cgu | text and data: Etalab, credit the source; images restricted |
| Wikidata Query Service | rulers (pharaohs) and sites, by SPARQL | https://query.wikidata.org | CC0 |
| Wikidata licensing | | https://www.wikidata.org/wiki/Wikidata:Licensing | CC0 |
| Pleiades gazetteer | ancient places | https://pleiades.stoa.org/downloads | CC BY 3.0 |
| Pleiades on Zenodo | same data, citable record | https://zenodo.org/records/14828116 | CC BY 3.0 |

The SPARQL query for the rulers is in `W1_wikidata_rulers_query.txt`.

## Raw files in this folder

| File | Content |
|---|---|
| met_objects.csv.txt | Met MetObjects.csv, original |
| cleveland_objects.csv | Cleveland objects |
| louvre_objects.csv | Louvre objects (merged exports) |
| Export-LouvreList.csv | Louvre list export (input to the merge) |
| wikidata_pharaohs.csv | rulers from Wikidata |
| wikidata_sites.csv | sites from Wikidata |
| pleiades_places.csv | Pleiades places |
| image_jobs.csv | the list of photos to download (one row per photo) |
| image_log.csv | download result per photo |
| image_check.csv, image_check_extra.csv | checks on the downloaded photos |
| extra_views_jobs.csv, extra_views_log.csv, extra_views_sample_list.csv, extra_views_sample_log.csv | extra photo views (jobs and results) |

The photos themselves (83,850 files) are not copied here because of size. They stay in `D:\data\bronze\images`.
