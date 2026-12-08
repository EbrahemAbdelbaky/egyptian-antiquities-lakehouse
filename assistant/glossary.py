"""glossary.py - small French -> English tables for the Louvre card.

These words are NOT the museum's text. They were written for this project and are
labelled "project translation" on the card. If a phrase is not in a table, the
card keeps the French original and shows no English line for it (never a guess).
"""

# Rooms of the Egyptian department at the Louvre (the part after "Salle N - ").
LOUVRE_ROOM_THEME = {
    "Matériaux et techniques": "Materials and techniques",
    "La parure": "Adornment",
    "Livre des Morts": "Book of the Dead",
    "De l'an mille à la première domination perse": "From the year one thousand to the first Persian domination",
    "Animaux et dieux": "Animals and gods",
    "Les tombes": "Tombs",
    "Le temple": "The temple",
    "Le Nouvel Empire - Le temps des Ramsès": "The New Kingdom - The age of the Ramesses",
    "Le parvis du temple nord": "The forecourt of the north temple",
    "Le Nil": "The Nile",
    "Les dieux et la magie": "Gods and magic",
    "L'écriture et les scribes": "Writing and scribes",
    "Le Moyen Empire": "The Middle Kingdom",
    "Crypte d'Osiris": "Crypt of Osiris",
    "Les loisirs": "Leisure",
    "Le Nouvel Empire - De la reconquête à Aménophis III": "The New Kingdom - From the reconquest to Amenhotep III",
    "La maison et le mobilier": "The house and furniture",
    "Des derniers pharaons égyptiens à Cléopâtre": "From the last Egyptian pharaohs to Cleopatra",
    "L'époque de Nagada": "The Naqada period",
    "L'Ancien Empire": "The Old Kingdom",
    "L'époque thinite": "The Thinite period",
    "Les sarcophages": "Sarcophagi",
    "Les travaux des champs": "Work in the fields",
    "La momie": "The mummy",
    "Le Nouvel Empire - Toutankhamon et ses successeurs": "The New Kingdom - Tutankhamun and his successors",
    "Le Nouvel Empire - Au temps d'Akhénaton et de Néfertiti": "The New Kingdom - In the time of Akhenaten and Nefertiti",
    "Les chapelles": "The chapels",
    "Crypte du sphinx": "Crypt of the Sphinx",
}

# Period words inside the brackets of the Louvre "Date" text, e.g. "(Nouvel Empire)".
LOUVRE_PERIOD = {
    "basse époque": "Late Period",
    "époque romaine": "Roman period",
    "nouvel empire": "New Kingdom",
    "époque ptolémaïque": "Ptolemaic period",
    "époque ramesside": "Ramesside period",
    "troisième période intermédiaire": "Third Intermediate Period",
    "deuxième période intermédiaire": "Second Intermediate Period",
    "première période intermédiaire": "First Intermediate Period",
    "époque thinite": "Thinite period",
    "époque byzantine": "Byzantine period",
    "moyen empire": "Middle Kingdom",
    "ancien empire": "Old Kingdom",
    "paléolithique supérieur": "Upper Palaeolithic",
}

LOUVRE_PERIOD_PREFIX = {"début": "early", "milieu": "mid", "fin": "late"}
