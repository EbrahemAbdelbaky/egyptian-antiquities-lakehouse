# Sample record cards (draft format, built from the real data)

Three objects, one per museum. Text after the label is the museum's own wording, unchanged.
A line starting with "→ English" is a project translation and is marked as such.
Credit lines and the photo are added by the app's code, never written by the model.

---------------------------------------------------------------------------

## Card 1: Met

```
[RECORD met:548942]
Museum: The Metropolitan Museum of Art, New York (United States)
Object number: 27.3.506
Title: Bowl of Grapes
Object name: Bowl, food, grapes
Department: Egyptian Art
Material: Pottery
Dimensions: diam. 7.5 cm (2 15/16in)
Date: ca. 1473–1458 BCE
Period: New Kingdom
Dynasty: Dynasty 18
Reign: Joint reign of Hatshepsut and Thutmose III
Place (the museum says "From"): Egypt; Upper Egypt, Thebes; Deir el-Bahri
Findspot: Tomb of Senenmut (TT 353); locus: Foundation deposit
Excavation: MMA excavations, 1926–27
On view: Gallery 116 (Met data dated 31 Jul 2026)
Acquired: 1927; credit line: Rogers Fund, 1927

DERIVED BY THE PROJECT (not the museum's words)
Era: New Kingdom (from the museum's period text, matched to our era table)
Ruler: not given as one ruler (the museum's reign text names a joint reign)
Site: Deir el-Bahri = Deir el-Bahari (Wikidata Q373909), exact match; 25.7375 N, 32.6075 E

NOT IN THIS DATASET: description, culture, classification
NOT RECORDED FOR THIS OBJECT: nothing missing among the fields the Met records

SOURCE: metmuseum.org/art/collection/search/548942 | data CC0 | image: public domain
PHOTO (added by the app): D:\data\bronze\images\met\548942.jpg
```

---------------------------------------------------------------------------

## Card 2: Cleveland

```
[RECORD cleveland:135656]
Museum: Cleveland Museum of Art (United States)
Accession number: 1959.186
Title: Talatat: Nefertiti Offers to the Aten
Type: Sculpture
Collection: Egypt - New Kingdom
Department: Egyptian and Ancient Near Eastern Art
Material: painted sandstone
Dimensions: Overall: 20.5 x 41.2 cm (8 1/16 x 16 1/4 in.)
Date: 1353–1347 BCE
Culture (the museum's own combined field): Egypt, Karnak, New Kingdom (1540–1069 BCE), Dynasty 18, reign of Akhenaten (1351–1334 BCE)
Find spot: East Karnak
Museum description: The son of Amenhotep III, Akenaten, brought about the short-lived "monotheistic" revolution in Egyptian religion near the end of Dynasty 18. The young king constructed a temple complex to the Aten, the Sun Disk, at Karnak—where this relief originated—before he moved his capital to El Amarna. For reasons unknown, the figure of the Queen Nefertiti appears in these reliefs far more often than that of the king. Ironically, the Aten temples were dismantled to be used as foundations and fill for adaptations to the Great Temple of Amun, whom the Aten had briefly displaced.
Did you know (museum): Just in front of her nostril is the ankh or symbol of life, being given to her by Aten the sun, so that she may breathe in the god's gift of life.
Provenance: Mrs. Paul Mallon, Paris, France, Sold to the Cleveland Museum of Art (-1959); The Cleveland Museum of Art, Cleveland, OH (1959-)
Current location: 107 Egyptian
Credit line: Purchase from the J. H. Wade Fund

DERIVED BY THE PROJECT (not the museum's words)
Era: New Kingdom (from the museum's culture text, matched to our era table)
Ruler: Akhenaten (Wikidata Q81794), from "reign of Akhenaten" in the culture field; exact match
Site: East Karnak -> Karnak (Wikidata Q189392); approximate-area match, so no coordinates are given

NOT IN THIS DATASET: nothing missing at the field level
NOT RECORDED FOR THIS OBJECT: inscriptions, creator

CLEANING LOG: material "painted sandstone; []" -> "painted sandstone" (an empty-list leftover removed)
LEFT OUT ON PURPOSE: exhibitions (the museum marks a 2008 exhibition "CURRENT")

SOURCE: clevelandart.org/art/1959.186 | CC0
PHOTO (added by the app): D:\data\bronze\images\cleveland\135656.jpg
```

---------------------------------------------------------------------------

## Card 3: Louvre

```
[RECORD louvre:cl010006582]
Museum: Musée du Louvre, Paris (France), Département des Antiquités égyptiennes
Inventory number: E 3023; N 2290; IM 2902
Title (museum, French): Le scribe accroupi
  -> English: The Seated Scribe   [project translation, not the museum's text]
Date (museum's text): -2675 / -2545  (IVe dynastie)
  -> English: 2675–2545 BCE (4th Dynasty)   [project rendering of the museum's own numbers]
Period (museum): IVe dynastie
Place (museum): Place of discovery : Saqqara-Nord
Location in the museum: Sully, [AE] Salle 635 - L'Ancien Empire, Vitrine 10   (data loaded 13 Nov 2026)
  -> English: Sully wing, room 635 (The Old Kingdom), case 10   [project translation]

DERIVED BY THE PROJECT (not the museum's words)
Era: Old Kingdom (from the museum's date and period text, matched to our era table)
Ruler: none recorded
Site: Saqqara-Nord -> Saqqara (Wikidata Q192134); approximate-area match, so no coordinates are given

NOT IN THIS DATASET: material, dimensions, description, provenance, credit line (the Louvre export has no such columns)
NOT RECORDED FOR THIS OBJECT: author

SOURCE: collections.louvre.fr/ark:/53355/cl010006582 | Etalab Open Licence | data loaded 13 Nov 2026
PHOTOS (added by the app, 2 views): D:\data\bronze\images\louvre\cl010006582.jpg, D:\data\bronze\images_extra\louvre\cl010006582_v2.jpg
PHOTO CREDIT (added by the app): © 2015 Musée du Louvre, Dist. GrandPalaisRmn / Christian Décamps
```

---------------------------------------------------------------------------

## What this shows (rules, one line each)

1. Three fixed blocks: the museum's record, what the project derived, what is missing.
2. "Not in this dataset" (the source has no such column) is kept apart from "not recorded for this object" (the column exists but is empty). The assistant answers each differently.
3. A derived value is shown only when the match is safe: a joint reign gives no ruler; an approximate-area site match gives no coordinates.
4. Cleaning steps and left-out fields are listed on the card, so each one is traceable.
5. The photo and the credit line are added by code from the image manifest; the model never writes them.
6. Louvre photos are shown like the other two museums, with the per-photo credit and permalink from louvre_image_credits.csv.
