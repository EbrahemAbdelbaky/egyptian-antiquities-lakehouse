# Licence check for the public site (Gold Explorer)

Checked on 21 November 2026 against the pages listed under "Where each statement comes from". This is a practical check, not legal advice.

## What the site publishes
The site is a static page set. It carries one exported file (gold_data.json, about 1.5 MB) that holds:
- counts and percentages computed by this project (the gap views, the ruler and period tables, the quality checks);
- small samples of museum records (title, object number, object type, date text): 45 rows of the fact table, 40 of the model table and up to 2 examples per museum per ruler (652 rows);
- Wikidata labels, descriptions, Q numbers and coordinates of rulers and sites; Pleiades is used only to match places.
The site shows **no museum image** and loads none (no image link, no hot-linking). It links only to Wikidata item pages.

## Verdict per source

| Source | Licence | What the site must do |
|---|---|---|
| The Met (Open Access data) | CC0 1.0 (public domain dedication). Commercial use and redistribution allowed without permission. | Nothing required. We credit it anyway. The CC0 covers the data file, not the images: images of works under copyright are not open. We show none. |
| Cleveland Museum of Art (Open Access) | CC0 1.0 for data and for the images of public-domain works. | Nothing required. We credit it anyway. |
| Louvre (collections.louvre.fr, "Export .csv") | Texts and data of the object records: Etalab Open Licence (commercial reuse allowed). **Images are not covered** (medium images only for private, scientific and educational use; commercial use is licensed through Rmn-GP). | **Credit is required**: name the Musée du Louvre, name the source (collections.louvre.fr) and state the date of the last update of the data. The credit must not suggest that the Louvre endorses the project. Show no Louvre image (the site shows none). |
| Wikidata (rulers and sites, via SPARQL) | CC0 (main, property and lexeme namespaces). | Nothing required. We credit it anyway. |
| Pleiades (places) | CC BY 3.0. | **Attribution is required.** Cite the dataset with its authors (Tom Elliott, Richard Talbert, Roger Bagnall, Jeffrey Becker, Sarah Bond, Sean Gillies, Lindsay Holman, Ryan Horne, Gabe Moss, Adam Rabinowitz, Elizabeth Robinson, Brian Turner) and a DOI. The release that was loaded is not recorded in the project, so the site cites the DOI of the whole series (10.5281/zenodo.1193921, all releases) and the download date; a numbered release is 4.0.1 = 10.5281/zenodo.14828116 (6 Feb 2025) or 4.1 = 10.5281/zenodo.15540082 (28 May 2025). The authors also ask people who reuse the data to tell pleiades.admin@nyu.edu. |
| Fonts: TeX Gyre Pagella | GUST Font License (LPPL-based). Free to use and embed. | It asks that a modified font take another name. Our files are subsets, so their internal name was changed to "Gold Serif" (21 Nov 2026; glyph shapes and metrics unchanged). Keep the licence text with the site. |
| Fonts: Carlito | SIL Open Font License 1.1 **with the Reserved Font Name "Carlito"** (the first line of its OFL.txt). A subset is a modified version, so it must not be called Carlito. | Our subset files were renamed "Gold Sans" (21 Nov 2026; checked: same glyph order, same metrics, identical rendering). Keep the copyright line inside the files and ship the OFL text with them. An earlier version of this note said Carlito had no reserved name: that was wrong. |
| Fonts: DejaVu Sans Mono | Bitstream Vera / DejaVu licence (free to use, embed and redistribute). | Keep the copyright notice ("Copyright (c) 2003 by Bitstream, Inc.; DejaVu changes are in public domain"). |

## The project's own work
The site, the code and the derived tables (links, scores, the ML table) are ours. The derived data inherit the strictest source: the only one with a condition is the Louvre credit (and Pleiades attribution), so the exported JSON can be shared with those two credits and nothing else. Suggested licence for the code: MIT. Suggested licence for the derived data: CC BY 4.0 (it satisfies both credits). The choice belongs to the team.

## Open points
1. **Date of the Louvre data.** Done: the Bronze load log says the Louvre file was loaded on 13 November 2026 (16:09), the Pleiades file the same day (11:33). The export itself was made by hand from collections.louvre.fr shortly before; the site states the load date.
2. **Pleiades release.** Not recorded in the project (the notes point to Zenodo record 14828116 = 4.0.1, but the file name is not kept). The site cites the series DOI and the download date from the Bronze load log (query below); if the loaded file turns out to be a numbered release, cite that release instead.
3. **Image flag.** Gold marks Louvre images as "Restricted (not downloaded)" and the site shows none; if images are ever added, only the Met and Cleveland public-domain images can be shown.
4. **Fonts.** Done: the three licence texts are in `web/licenses/` (OFL-Carlito.txt, GUST-FONT-LICENSE.txt, LICENSE-DejaVu.txt, with a README), and the sans and serif subsets were renamed Gold Sans and Gold Serif. DejaVu Sans Mono keeps its name (its licence only forbids the words Bitstream and Vera in a modified copy's name).
5. **Names.** The Louvre credit must not read as an endorsement; the page wording below respects that.

```sql
-- date every source was last loaded into Bronze (use it as "data exported / downloaded on ...")
SELECT l.source_name, l.rows_loaded, l.loaded_at, l.message
FROM bronze.load_log l
WHERE l.status = N'SUCCESS'
  AND l.load_id = (SELECT MAX(x.load_id) FROM bronze.load_log x WHERE x.source_name = l.source_name AND x.status = N'SUCCESS')
ORDER BY l.source_name;
```

## Text for the "Sources and licences" section of the site (English)

**Data sources.** Museum records come from the open data of The Metropolitan Museum of Art (Open Access, CC0 1.0), the Cleveland Museum of Art (Open Access, CC0 1.0) and the Musée du Louvre (collections.louvre.fr, Etalab Open Licence; data exported from that site and loaded into the project on 13 November 2026). Rulers and ancient sites are linked to Wikidata (CC0). Places used for matching come from Pleiades (Pleiades Datasets, Elliott, Talbert, Bagnall et al., DOI 10.5281/zenodo.1193921, loaded into the project on 13 November 2026, CC BY 3.0).

**Images.** This site shows no museum images. Louvre images are not open by licence; Met and Cleveland images are open only for public-domain works.

**Independence.** This is a student project. It is not endorsed by, or connected to, the museums or the other data providers named above. The numbers describe how the open records are documented; they are not statements about the collections themselves.

**Fonts.** TeX Gyre Pagella (GUST Font License, subset renamed Gold Serif), Carlito (SIL Open Font License 1.1, subset renamed Gold Sans), DejaVu Sans Mono (Bitstream Vera / DejaVu licence).

## Where each statement comes from
- Met: metmuseum.org/policies/image-resources (CC0 for the dataset; images of public-domain works only).
- Cleveland: clevelandart.org/open-access (CC0 for data; images only for public-domain works).
- Louvre: collections.louvre.fr/en/page/cgu (Etalab for texts, credit and update date; images excluded).
- Wikidata: wikidata.org/wiki/Wikidata:Licensing (CC0 for the structured data).
- Pleiades: zenodo.org/records/14828116 and the 4.1 record (CC BY 3.0, authors, DOIs; the series DOI 10.5281/zenodo.1193921 is listed on the record page).
- Fonts: GUST Font License text (CTAN), github.com/googlefonts/carlito (OFL-1.1), font name tables of the files in assets/fonts.

## Models used by the photo model (added 28 November 2026)

These are not published by the site. They matter if the Viewer or the photo model is published or shared. The weights are downloaded from Hugging Face when the app runs; the project does not redistribute them.

| Model | Licence | Checked against | What to do |
|---|---|---|---|
| DINOv2-base (`facebook/dinov2-base`), the model in use | Apache License 2.0: use, modification and redistribution allowed, commercial use included | The model card on Hugging Face and Meta's DINOv2 repository, which says code and weights are Apache 2.0 (Meta changed the licence from CC-BY-NC to Apache 2.0 in August 2023, so older copies may still say non-commercial) | Cite the model and the paper (Oquab et al., DINOv2, arXiv 2304.07193) and name the licence. If the weights are ever redistributed, ship the Apache 2.0 text |
| DINOv2-small and DINOv2-large | Same release as the base model | Covered by Meta's repository statement; their own model cards were not opened | Used in the evaluation comparison only, not by the app |
| CLIP ViT-B/16 (`openai/clip-vit-base-patch16`) | MIT | Pages that mirror the weights state MIT; the licence line on OpenAI's own page was not seen | Used in the evaluation comparison only, not by the app |
| Depth Anything V2 Small | Apache-2.0, as noted when the depth effect was built | Not re-checked on 28 November 2026 | Used by the Viewer's depth effect, which is switched off in the interface at the moment |

**How this was checked.** Through web search excerpts of the model cards and of Meta's repository: Hugging Face pages cannot be opened from the build environment. Before publishing, open the DINOv2-base model page, read the licence line, and keep a screenshot with the date.

**The model licence does not cover the photos.** They follow each museum's terms (see "Open points", item 3): only Met and Cleveland images of public-domain works may be shown, and the Louvre's images are not open. The photo model uses Met and Cleveland photos only; none from the Louvre were downloaded.
