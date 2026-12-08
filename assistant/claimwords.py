"""claimwords.py - the word lists the claim checker (claimlib.py) uses.

Everything here was written for this project. It is plain data so you can read it, add to it
and argue with it. The checker also adds words taken from the cards themselves
(build_claim_lexicon.py -> data/claim_lexicon.json), so this file is only the stable core.

A word list does two jobs:
  * RECOGNISE: "this answer says limestone" (so the checker knows there is a claim to check);
  * SUPPORT:   "the card also says limestone" (so the claim is allowed).
A claim that the checker recognises and cannot find on the card is rejected.
"""

# ----- material words (phrases are fine). Colours are NOT here: a colour is something a
# photo shows, not something the record states. "lead" and "tin" are left out on purpose
# (they are also ordinary English words).
MATERIALS = """
faience steatite limestone pottery ceramic terracotta glass wood ebony cedar sycomore sycamore
acacia linen cotton wool silk leather papyrus reed straw gold gilded electrum silver bronze copper
copper-alloy iron brass stone metal travertine alabaster calcite granite granodiorite diorite
basalt sandstone quartzite greywacke schist slate marble porphyry serpentinite anhydrite flint
chert obsidian quartz rock-crystal carnelian amethyst jasper agate garnet beryl turquoise
lapis-lazuli hematite malachite feldspar amazonite ivory bone shell horn amber resin wax plaster
gesso stucco mortar mud mud-brick clay cartonnage paint painted pigment ink tempera varnish glaze
glazed inlay inlaid tapestry paste glass-paste gemstone jewel
""".split()

# A general word is supported when the card names any of its members
# ("stone" is fine when the card says limestone; "limestone" is NOT fine when the card says "stone").
HYPERNYMS = {
    "paint": "painted pigment tempera polychrome".split(),
    "glaze": "glazed".split(),
    "inlay": "inlaid".split(),
    "stone": """limestone granite granodiorite diorite basalt sandstone quartzite greywacke schist
                slate marble porphyry serpentinite anhydrite flint chert obsidian quartz travertine
                alabaster calcite steatite rock-crystal carnelian amethyst jasper agate garnet
                beryl turquoise lapis-lazuli hematite malachite feldspar amazonite""".split(),
    "metal": "gold gilded electrum silver bronze copper copper-alloy iron brass cupreous".split(),
    "ceramic": "pottery terracotta clay".split(),
    "wood": "ebony cedar sycomore sycamore acacia".split(),
    "gemstone": """carnelian amethyst jasper agate garnet beryl turquoise lapis-lazuli hematite
                   malachite amazonite quartz rock-crystal""".split(),
    "jewel": "carnelian amethyst jasper agate garnet beryl turquoise lapis-lazuli gold silver electrum".split(),
    # "gilded" says there is gold on it; a card that says gold or gold leaf supports it
    "gilded": "gold gilt gilding".split(),
    "painted": "paint pigment tempera polychrome".split(),
    "glazed": "glaze faience".split(),
    "inlaid": "inlay".split(),
}

# "textile" words: a card that names any of these supports the general word
for _g in ("textile", "fabric", "cloth"):
    HYPERNYMS[_g] = "linen cotton wool silk tapestry".split()

# Material words found in the data (claim_lexicon.json lists every token with its count) that I judged to
# be real materials. Tokens such as "head", "base", "ring", "original", "ancient" also occur in the
# Material fields; they are NOT materials and are not used. Add a word here to make it count.
DATA_MATERIAL_OK = """
ink breccia schist nacre silt gneiss gabbro syenite gypsum hornblende amber parchment boxwood limewood
gritstone chlorite mica onyx earthenware siltstone malachite soapstone chalcedony bitumen tamarisk rush
pine antler bark charcoal ochre samite tin
""".split()

# Place entries (from the data) that are ordinary words, not places
PLACE_BLACKLIST = """
valley basin modern temple village orange delta deir hill mound necropolis tomb desert region district
town city lake river island coast bank north south east west upper lower middle western eastern
northern southern central bourg jersey constantine dara keft tomas on
""".split()

PERIODS = """
predynastic prehistoric early-dynastic thinite old-kingdom middle-kingdom new-kingdom
first-intermediate-period second-intermediate-period third-intermediate-period
intermediate-period late-period saite persian ptolemaic roman byzantine coptic islamic
amarna ramesside hellenistic greco-roman archaic napatan meroitic kushite hyksos
naqada badarian
""".split()

DEITIES = """
amun amun-ra ra osiris isis horus hathor bastet anubis thoth ptah sekhmet sobek khnum geb seth
neith mut khonsu maat bes taweret atum aten apis serapis harpocrates nephthys sokar wadjet
nekhbet seshat meretseger montu hapi heqet anuket satet shu tefnut ammit renenutet imhotep
horakhty khepri
""".split()

RULERS = """
narmer aha djer djet den khasekhemwy djoser sneferu khufu djedefre khafre menkaure userkaf sahure
neferirkare niuserre unas teti pepi mentuhotep amenemhat senusret sobekneferu ahmose amenhotep
thutmose hatshepsut akhenaten nefertiti smenkhkare tutankhamun horemheb ramesses seti merneptah
siptah tausret setnakht sheshonq osorkon takelot psusennes pinedjem shabaka shebitku taharqa
tanutamun psamtik necho apries amasis nectanebo cambyses darius xerxes artaxerxes alexander
ptolemy arsinoe berenice cleopatra augustus tiberius caligula claudius nero vespasian trajan
hadrian
""".split()

PLACES = """
thebes luxor karnak memphis giza saqqara dahshur meidum lisht abydos amarna hermopolis asyut
akhmim dendera coptos edfu esna hierakonpolis elephantine aswan philae kom-ombo nubia kush napata
meroe buhen semna sinai fayum faiyum lahun hawara herakleopolis tanis bubastis tell-basta sais
mendes heliopolis alexandria naucratis deir-el-medina deir-el-bahari deir-el-bahri
valley-of-the-kings valley-of-the-queens medinet-habu ramesseum malkata beni-hasan el-bersha
meir qau badari naqada gebelein tod armant medamud kerma soleb cairo delta upper-egypt
lower-egypt middle-egypt syria palestine canaan levant mesopotamia babylon assyria persia greece
rome cyprus crete anatolia libya ethiopia punt sudan israel jerusalem lebanon byblos paris
london berlin turin florence
""".split()

# ----- WHAT HAPPENED to the object: found / given / bought. The card must use a word of the same
# kind (a field label counts: "Findspot" supports "found"). "From Thebes" does not support "found in Thebes".
EVENT_WORDS = {
    "found": "find", "discovered": "find", "unearthed": "find", "uncovered": "find", "excavated": "find",
    "donated": "gift", "donation": "gift", "donor": "gift", "bequest": "gift",
    "bequeathed": "gift",
    "purchased": "buy", "purchase": "buy", "bought": "buy",
}
EVENT_SUPPORT = {
    "find": "found discovered discovery findspot find excavation excavated unearthed uncovered locus excavate".split(),
    "gift": "gift donated donation donor bequest bequeathed presented".split(),
    "buy": "purchase purchased bought fund sold".split(),
}

# ----- names that can be spelled in several ways. Both the card and the answer are folded to the
# left side's canonical form before they are compared (accents are already dropped).
ALIASES = {
    # rulers
    "ramses": "ramesses", "rameses": "ramesses", "ramesse": "ramesses", "ramesses": "ramesses",
    "amenophis": "amenhotep", "amenhotep": "amenhotep", "amenhotpe": "amenhotep",
    "thoutmosis": "thutmose", "tuthmosis": "thutmose", "thutmosis": "thutmose",
    "thotmes": "thutmose", "thutmose": "thutmose", "tuthmose": "thutmose",
    "hatchepsout": "hatshepsut", "hatshepsout": "hatshepsut", "hatchepsut": "hatshepsut",
    "hatshepsut": "hatshepsut",
    "akhenaton": "akhenaten", "akhenaten": "akhenaten", "akhnaton": "akhenaten",
    "tutankhamen": "tutankhamun", "toutankhamon": "tutankhamun", "tutankhamun": "tutankhamun",
    "toutankhamen": "tutankhamun",
    "sethi": "seti", "seti": "seti", "sety": "seti",
    "sesostris": "senusret", "senwosret": "senusret", "senusret": "senusret", "sesostri": "senusret",
    "amenemhet": "amenemhat", "amenemhat": "amenemhat", "amenemhatt": "amenemhat",
    "psammetique": "psamtik", "psammetichus": "psamtik", "psamtik": "psamtik",
    "psametik": "psamtik",
    "nectanebo": "nectanebo", "nectanebos": "nectanebo", "nectanebe": "nectanebo",
    "ptolemee": "ptolemy", "ptolemy": "ptolemy", "ptolemees": "ptolemy", "ptolemaios": "ptolemy",
    "cleopatre": "cleopatra", "cleopatra": "cleopatra",
    "kheops": "khufu", "cheops": "khufu", "khufu": "khufu",
    "chephren": "khafre", "khafre": "khafre", "khephren": "khafre",
    "mykerinos": "menkaure", "mycerinus": "menkaure", "menkaure": "menkaure",
    "djeser": "djoser", "zoser": "djoser", "djoser": "djoser",
    "chabaka": "shabaka", "shabaka": "shabaka", "chabako": "shabaka",
    "taharqa": "taharqa", "taharka": "taharqa", "taharqo": "taharqa",
    "chechonq": "sheshonq", "sheshonk": "sheshonq", "shoshenq": "sheshonq", "sheshonq": "sheshonq",
    "psousennes": "psusennes", "psusennes": "psusennes",
    "mentouhotep": "mentuhotep", "montouhotep": "mentuhotep", "mentuhotep": "mentuhotep",
    "nefertiti": "nefertiti", "nefertari": "nefertari", "nefertit": "nefertiti",
    "merenptah": "merneptah", "merneptah": "merneptah",
    # gods
    "amon": "amun", "amoun": "amun", "amun": "amun",
    "ra": "ra",
    "thot": "thoth", "thoth": "thoth",
    "khnoum": "khnum", "khnum": "khnum",
    "nout": "nut", "mout": "mut", "mut": "mut",
    "khonsou": "khonsu", "khonsu": "khonsu",
    "maat": "maat", "maât": "maat",
    "thoueris": "taweret", "thoeris": "taweret", "taweret": "taweret",
    "sekhmet": "sekhmet", "sachmis": "sekhmet",
    "sobek": "sobek", "sebek": "sobek", "souchos": "sobek",
    "hathor": "hathor", "hator": "hathor",
    "horus": "horus", "harsiesis": "horus",
    "nephthys": "nephthys", "nephtys": "nephthys",
    "anubis": "anubis", "anubi": "anubis",
    # places and their adjectives
    "thebes": "thebes", "theban": "thebes", "thebain": "thebes", "thebaine": "thebes",
    "thebaid": "thebes",
    "memphite": "memphis", "memphis": "memphis", "memphitic": "memphis",
    "nubian": "nubia", "nubia": "nubia",
    "saqqarah": "saqqara", "sakkara": "saqqara", "saqqara": "saqqara",
    "faiyum": "fayum", "fayoum": "fayum", "fayum": "fayum",
    "amarna": "amarna", "akhetaten": "amarna",
    "alexandrian": "alexandria",
    "naqada": "naqada", "nagada": "naqada", "nakada": "naqada",
    "elephantine": "elephantine", "assouan": "aswan", "assuan": "aswan", "aswan": "aswan",
    # periods (a few French/other spellings)
    "ptolemaic": "ptolemaic", "ptolemaique": "ptolemaic",
    "byzantine": "byzantine", "romain": "roman", "romaine": "roman",
    # words
    "wooden": "wood", "golden": "gold", "silvery": "silver", "ceramics": "ceramic",
    "gilt": "gilded", "gilding": "gilded", "sycamore": "sycomore",
    "centimetres": "cm", "centimeters": "cm", "centimetre": "cm", "centimeter": "cm",
    "millimetres": "mm", "millimeters": "mm", "millimetre": "mm", "millimeter": "mm",
    "metres": "m", "meters": "m", "metre": "m", "meter": "m",
    "kilograms": "kg", "kilogram": "kg", "kilos": "kg",
    "inches": "in", "inch": "in",
    # months
    "january": "jan", "february": "feb", "march": "mar", "april": "apr", "june": "jun",
    "july": "jul", "august": "aug", "september": "sep", "sept": "sep", "october": "oct",
    "november": "nov", "december": "dec",
    # French museum wording that means the same as an English word on our side
    "calcaire": "limestone", "granit": "granite", "gres": "sandstone", "bois": "wood",
    "albatre": "alabaster", "ivoire": "ivory", "argent": "silver", "cuivre": "copper",
    "verre": "glass", "basalte": "basalt", "schiste": "schist",
    "marbre": "marble", "ebene": "ebony", "cedre": "cedar", "coquille": "shell",
    "cornaline": "carnelian", "ambre": "amber", "platre": "plaster", "cuir": "leather", "roseau": "reed", "steatite": "steatite",
    "bronze": "bronze", "faience": "faience",
    "papyrus": "papyrus", "cartonnage": "cartonnage", "quartzite": "quartzite",
    "calcite": "calcite", "diorite": "diorite", "pate": "paste",
}

# Words that may be written with a capital in the middle of a sentence without being a claim
# (card label words are added automatically from the card).
SAFE_CAPS = """
egypt egyptian egyptians egyptology egyptologist egyptologists nile pharaoh pharaohs king queen
prince princess god goddess lord lady mr mrs ms dr professor sir saint st museum gallery room
hall wing case record records dataset data card photo image picture credit source english french
bce ce bc ad cc0 cc ok yes no hello hi thanks please sorry however note also met mma dynasty dynasties kingdom period empire
according although since because while instead still then when where which these those
""".split()

# Tiny function words: never a name, whatever their capitalisation
STOPWORDS = """
a an the of and or in on at to for from by with without de du des la le les el al il ibn bin
is are was were be been it its this that these those there here as if but so not no
""".split()

# ----- facts that can be missing from a record: if the card has no such field, an answer that
# talks about it (and does not say "the record does not give it") is rejected.
# label_keys: the card labels that count as "this field exists"
TOPICS = {
    "provenance": {
        "label_keys": ("provenance",),
        "trigger": r"\bprovenance\b|\bprevious(?:ly)? owne\w+|\bformerly (?:owned|belonged|in the collection)|"
                   r"\bownership history\b|\bcollector\b",
    },
    "credit line": {
        "label_keys": ("credit line",),
        "trigger": r"\bfunded by\b|\bcredit line\b",
    },
    "acquisition": {
        "label_keys": ("acquired", "credit line", "provenance"),
        "trigger": r"\bacquired\b|\bacquisition\b|\bjoined the (?:collection|museum)\b|"
                   r"\bentered the (?:collection|museum)\b",
    },
    "inscriptions": {
        "label_keys": ("inscriptions",),
        "trigger": r"\binscri\w+|\btext reads\b|\bcartouche\b",
    },
    "culture": {
        "label_keys": ("culture",),
        "trigger": r"\bculture\b",
    },
    "workshop": {
        "label_keys": ("artist", "creator", "author", "patron", "photographer"),
        "trigger": r"\bworkshop\b|\batelier\b|\bsculptor\b|\bmaster craftsman\b",
    },
    "dimensions": {
        "label_keys": ("dimensions",),
        "trigger": r"\b(?:small|large|tiny|huge|massive|miniature|monumental|colossal|life-?size|"
                   r"palm-sized|hand-sized|tall|towering)\b",
    },
}

# Phrases that say "the record does not give this" (or "you said ..."): a clause that contains one of
# them states no fact of its own, so the names and numbers inside it are not checked.
ABSTAIN = (
    r"(?:\b(?:does|do|did)\s*(?:not|n't)\s+(?:say|mention|record|list|give|state|include|specify|tell|"
    r"name|describe|identify|provide|note|indicate|have|contain|know|show|cover|support))"
    r"|(?:\b(?:is|are|was|were)\s*(?:not|n't)\s+(?:recorded|listed|mentioned|stated|given|specified|"
    r"included|available|known|documented|identified|named|noted|provided|clear|certain|said))"
    r"|(?:\bno\s+(?:record|information|data|mention|detail|details|indication|evidence|way|source|"
    r"documentation))"
    r"|(?:\bno\s+single\b)"
    r"|(?:\bno\s+(?:date|material|place|dimensions?|size|inscriptions?|donor|credit|provenance|creator|artist|"
    r"maker|ruler|dynasty|era|period|findspot|gallery)\b)"
    r"|(?:\bnot\s+in\s+(?:the|this|our|its|that)\s+(?:record|dataset|data|card|database))"
    r"|(?:\b(?:cannot|can't|can not|could not|couldn't|unable to)\s+(?:say|tell|confirm|determine|verify|"
    r"find|identify|state|give|provide|know|see))"
    r"|(?:\bdon't\s+know|\bdo not know|\bunknown\b|\bunclear\b|\bnot\s+sure\b|\bnothing\s+(?:about|in|on)\b)"
    r"|(?:\b(?:you|your)\s+(?:mentioned|asked|said|wrote|suggested|described|assumed|referred|wondered)"
    r"|\byou(?:'ve| have)\s+(?:mentioned|said|asked)|\bas you\s+(?:said|mentioned|asked)|\bthe question\b)"
)

# A clause is cut at these words: what follows a "but" or a guess is a new clause and is checked.
CLAUSE_BREAK = (
    r";|—| - |\b(?:but|however|although|though|yet|whereas|while|except|probably|likely|perhaps|"
    r"possibly|presumably|maybe|most likely|typically|usually|generally|around|roughly|approximately|"
    r"would be|might be|may be|could be|i would guess|i'd guess|i think|i suppose)\b"
)

HEDGES = r"\b(?:probably|possibly|perhaps|presumably|likely|reportedly|said to|may|might|apparently|" \
         r"thought to|believed|attributed|uncertain|uncertainly|suggest\w*|about|around|roughly|" \
         r"approximately|circa|ca\.?|c\.|nearly|almost|or later|or earlier|estimated)\b"

APPROX = r"\b(?:about|around|roughly|approximately|nearly|almost|some|circa|ca\.?|c\.|close to)\b"

ORDINAL_WORDS = {
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7,
    "eighth": 8, "ninth": 9, "tenth": 10, "eleventh": 11, "twelfth": 12, "thirteenth": 13,
    "fourteenth": 14, "fifteenth": 15, "sixteenth": 16, "seventeenth": 17, "eighteenth": 18,
    "nineteenth": 19, "twentieth": 20, "twenty-first": 21, "twenty-second": 22,
    "twenty-third": 23, "twenty-fourth": 24, "twenty-fifth": 25, "twenty-sixth": 26,
    "twenty-seventh": 27, "twenty-eighth": 28, "twenty-ninth": 29, "thirtieth": 30,
    "thirty-first": 31,
}

# Louvre museum text in French: words that carry a material or a place we want to match
# against English answers are handled through ALIASES above.

# ----- evaluative / superlative words: "famous", "unique", "the finest" are claims about the object that
# a record rarely makes. Allowed only if the word is on the card.
EVALUATIVE = """
famous famed renowned celebrated unique rare rarest oldest largest biggest finest masterpiece iconic
important significant exceptional unparalleled priceless
""".split()

# ----- ordinary-word claims about use, role and setting. Each word is supported if the card has the word
# itself or a word of its family (a "shabti" or a "coffin" is funerary; a "king" implies "royal").
# These are judgments, written once, to be argued with: edit the families here.
_FUN = "funerary burial tomb coffin sarcophagus mummy mummiform shabti ushabti canopic mummification mastaba necropolis".split()
_ROY = "king queen pharaoh royal prince princess reign ruler".split()
DOMAIN = {
    "funerary": _FUN, "burial": _FUN, "buried": _FUN, "tomb": _FUN + ["chapel"], "mummified": _FUN,
    "temple": "temple shrine sanctuary".split(), "shrine": "temple shrine sanctuary".split(),
    "pyramid": ["pyramid"], "palace": ["palace"], "necropolis": _FUN, "cemetery": _FUN,
    "mastaba": ["mastaba"], "sanctuary": "temple shrine sanctuary".split(),
    "ritual": "ritual ceremony ceremonial offering offer libation votive".split(),
    "ceremonial": "ritual ceremony ceremonial offering libation votive".split(),
    "ceremony": "ritual ceremony ceremonial offering libation votive".split(),
    "votive": "votive offering dedicated dedication".split(),
    "offering": "offering offer votive libation".split(),
    "religious": "religious sacred temple shrine god goddess ritual divine deity".split(),
    "sacred": "religious sacred temple shrine god goddess ritual divine deity".split(),
    "worship": "worship worshipper adorant temple shrine god goddess ritual".split(),
    "worshipper": "worshipper adorant worship".split(), "worshipped": "worship worshipper adorant".split(),
    "magic": "magic magical amulet spell".split(), "magical": "magic magical amulet spell".split(),
    "protective": "protection protective amulet".split(), "protection": "protection protective amulet".split(),
    "amulet": "amulet talisman".split(), "talisman": "amulet talisman".split(),
    "cosmetic": "cosmetic kohl palette".split(),
    "jewelry": "jewelry jewellery necklace bracelet pectoral ring amulet bead earring collar anklet armlet".split(),
    "jewellery": "jewelry jewellery necklace bracelet pectoral ring amulet bead earring collar anklet armlet".split(),
    "royal": _ROY, "king": _ROY, "queen": "queen royal consort pharaoh".split(), "pharaoh": _ROY,
    "prince": _ROY, "princess": _ROY,
    "priest": "priest priestess".split(), "priestess": "priest priestess".split(),
    "scribe": ["scribe"], "nobleman": "noble nobleman official vizier".split(),
    "noble": "noble nobleman official vizier".split(), "official": "official vizier overseer".split(),
    "vizier": ["vizier"], "soldier": "soldier warrior army military".split(),
    "servant": "servant shabti ushabti".split(),
    "god": "god goddess deity divine".split(), "goddess": "god goddess deity divine".split(),
    "deity": "god goddess deity divine".split(), "divine": "god goddess deity divine".split(),
    "worn": "wear worn necklace bracelet pectoral ring amulet bead earring collar anklet armlet".split(),
    "wore": "wear worn necklace bracelet pectoral ring amulet bead earring collar anklet armlet".split(),
    "belonged": ["belong", "belonged", "owner", "owned"],
    "owned": ["owner", "owned", "belong", "belonged"], "owner": ["owner", "owned", "belong", "belonged"],
    "dedicated": "dedicated dedication votive".split(),
}

# ----- words that describe what a PHOTO shows. A record rarely says them, so they are warnings by default
# (the photo may show them); a draft written from the card alone, without the photo, may not use them.
VISUAL = """
depict depicts depicted depicting wearing wears holding holds seated standing kneeling crouching
striding crown headdress wig beard kilt necklace decorated carved engraved incised
blue green red black white yellow brown grey gray pink purple orange
""".split()

# ----- "alone / only" next to a ruler: a joint reign is not a single reign
ALONE = r"\b(?:alone|sole|solely|only|by (?:himself|herself)|on (?:his|her) own|single (?:ruler|king|queen|pharaoh))\b"
