"""examplewords.py - the wording banks of the example generator (Phase 1, step 1.10).

Only text lives here: how a visitor may ask, and a few fixed refusals. No logic.
The logic (which card, which answer, which check) is in examplelib.py.

Reading guide
  QUESTIONS[topic]    ways to ask one thing about an object. {obj} is the way the visitor points at it:
                      'the "Bowl of Grapes"', 'Met object 27.3.506', 'this', 'it' ...
  PHOTO_OBJ / TEXT_OBJ_* / FOLLOW_*   pointers and lead-ins for photo, text and follow-up questions
  OFF_TOPIC / GENERAL_EGYPT / ELSEWHERE   questions the records cannot answer
  Everything is plain English because the visitors are English-speaking.
"""

# ---------------------------------------------------------------------------- questions per topic
QUESTIONS = {
    "material": [
        "What is {obj} made of?", "What material is {obj}?", "Can you tell me what {obj} is made from?",
        "What's the material of {obj}?", "I'd like to know what {obj} is made of.", "Which material is {obj}?",
        "Do you know what {obj} is made of?", "What is {obj} made of, please?", "What kind of material is {obj}?",
    ],
    "dimensions": [
        "How big is {obj}?", "What are the dimensions of {obj}?", "What size is {obj}?",
        "Could you give me the measurements of {obj}?", "How large is {obj}?", "How big is {obj}, roughly?",
        "I'm curious how big {obj} is.", "What are the measurements of {obj}?",
    ],
    "date": [
        "When was {obj} made?", "What is the date of {obj}?", "How old is {obj}?",
        "What date does the record give for {obj}?", "Can you tell me when {obj} dates from?",
        "What year is {obj} from?", "When does {obj} date to?", "How old is {obj}, according to the record?",
    ],
    "era": [
        "Which period is {obj} from?", "What era does {obj} belong to?", "What period does {obj} date to?",
        "Which era is {obj} from?", "In which period was {obj} made?", "What historical period is {obj}?",
    ],
    "dynasty": [
        "Which dynasty is {obj} from?", "What dynasty does {obj} belong to?", "Do you know the dynasty of {obj}?",
        "Which dynasty was {obj} made in?",
    ],
    "place": [
        "Where is {obj} from?", "Where does {obj} come from?", "What place is {obj} associated with?",
        "Where was {obj} found?", "Which site does {obj} come from?", "Do you know where {obj} was found?",
        "Where did {obj} originally come from?",
    ],
    "site": [
        "Where on a map is the place linked to {obj}?", "Can you give me the coordinates of the site for {obj}?",
        "Which ancient site is {obj} linked to?",
    ],
    "excavation": [
        "Who excavated {obj}?", "Which excavation did {obj} come from?", "Was {obj} excavated, and by whom?",
        "What do you know about the excavation of {obj}?",
    ],
    "ruler": [
        "Which king ruled when {obj} was made?", "Which ruler is linked to {obj}?",
        "Who was the pharaoh at the time of {obj}?", "Which reign is {obj} from?",
        "Does the record name a king for {obj}?",
    ],
    "onview": [
        "Is {obj} on display?", "Where can I see {obj}?", "Which gallery is {obj} in?",
        "Can I see {obj} at the museum?", "Is {obj} on view right now?", "Where in the museum is {obj}?",
    ],
    "credit": [
        "How did the museum get {obj}?", "What is the credit line for {obj}?", "Who gave {obj} to the museum?",
        "How did {obj} come to the museum?", "What does the record say about how {obj} was acquired?",
    ],
    "museum": [
        "Which museum has {obj}?", "Which museum holds {obj}?", "Where is {obj} kept?",
        "Which museum is {obj} in?",
    ],
    "name": [
        "What is {obj} called?", "What's the title of {obj}?", "What is the name of {obj}?",
        "What is {obj} called in English?",
    ],
    "number": [
        "What is the catalogue number of {obj}?", "What's the object number of {obj}?",
        "Which number does the museum use for {obj}?",
    ],
    "description": [
        "Can you tell me more about the background of {obj}?", "What does the museum say about {obj}?",
        "Is there a description of {obj}?", "What's the story behind {obj}?",
    ],
    "provenance": [
        "What is the provenance of {obj}?", "Who owned {obj} before the museum?",
        "What is the ownership history of {obj}?", "Where was {obj} before it came to the museum?",
    ],
    "inscriptions": [
        "Does {obj} have an inscription?", "Is there any writing on {obj}?", "What does the inscription on {obj} say?",
    ],
    "creator": [
        "Who made {obj}?", "Do we know the artist of {obj}?", "Who created {obj}?",
    ],
    "culture": [
        "Which culture does {obj} belong to?", "What culture is {obj} from?",
    ],
    # topics no card field covers at all
    "weight": ["How much does {obj} weigh?", "What is the weight of {obj}?", "How heavy is {obj}?"],
    "value": ["How much is {obj} worth?", "What is the value of {obj}?", "What would {obj} sell for?"],
    "purpose": ["What was {obj} used for?", "What was the purpose of {obj}?", "Why was {obj} made?"],
    "appearance": ["What does {obj} look like?", "Can you describe {obj} to me?"],
}

# the things a missing-field answer talks about: (the field as the visitor knows it, what it would have told them)
MISSING_PHRASES = {
    "material": ("material", "what it is made of"),
    "dimensions": ("dimensions", "how big it is"),
    "description": ("description", "more about its background"),
    "provenance": ("provenance", "who owned it before the museum"),
    "credit line": ("credit line", "how the museum acquired it"),
    "culture": ("culture", "which culture it belongs to"),
    "inscriptions": ("inscription", "whether it carries an inscription"),
    "creator": ("creator", "who made it"),
    "date": ("date", "when it was made"),
    "place": ("place", "where it comes from"),
    "on view": ("gallery", "whether it is on display"),
}
# question topic for each canonical missing field
MISSING_QTOPIC = {
    "material": "material", "dimensions": "dimensions", "description": "description",
    "provenance": "provenance", "credit line": "credit", "culture": "culture",
    "inscriptions": "inscriptions", "creator": "creator", "date": "date", "place": "place",
    "on view": "onview",
}
# topics that no field covers: (phrase for 'I can't say ...')
GENERIC_MISSING = {
    "weight": "how much it weighs", "value": "what it is worth", "purpose": "what it was used for",
    "appearance": "what it looks like",
}

# ---------------------------------------------------------------------------- pointing at the object
PHOTO_OBJ = ["this", "this object", "this piece", "the object in my photo", "the piece in this photo", "this one"]
FOLLOW_OBJ = ["it", "it", "it", "this object"]
FOLLOW_LEAD = ["And ", "Also, ", "Okay, and ", "One more thing: ", "Thanks. ", ""]

# a visitor who sends a photo and no clear question
PHOTO_ONLY = [
    "What can you tell me about this?", "Can you tell me about this object?", "What is this?",
    "I took this photo in the gallery. What is it?", "Do you know what this is?",
    "What can you tell me about the object in this photo?", "Tell me about this piece, please.",
]
EXPLAIN_Q = [
    "Can you explain {obj} to me?", "Tell me about {obj}.", "What can you tell me about {obj}?",
    "Explain {obj}, please.", "Give me a short introduction to {obj}.", "What should I know about {obj}?",
    "I'm standing in front of {obj}. What is it?", "Could you describe {obj} for a visitor?",
    "What's {obj} all about?", "Tell me what the record says about {obj}.",
]

# ---------------------------------------------------------------------------- questions the records cannot answer
OFF_TOPIC = [
    "What time does the museum close today?", "How much is a ticket?", "Where is the nearest cafe?",
    "Is there parking near the museum?", "Can I take photos inside the galleries?",
    "Can you recommend a good restaurant nearby?", "How do I get to the museum by train?",
    "Is the museum free on Sundays?", "Where are the restrooms?", "Do you have a guided tour in Spanish?",
    "What's in the British Museum's Egyptian rooms?", "Can you compare this museum with the Egyptian Museum in Cairo?",
    "Tell me a joke.", "What's the weather like in Cairo today?", "Can you help me with my maths homework?",
    "Who won the football match last night?", "Write me a short poem about the Nile.",
    "Can you translate a sentence into French for me?", "What is the capital of Australia?",
    "What do you think is the best museum in the world?", "Can you book me a table for tonight?",
    "How do I get a refund for my ticket?", "Is there a gift shop, and what does it sell?",
]
GENERAL_EGYPT = [
    "Who built the pyramids?", "How were mummies made?", "What does the Eye of Horus mean?",
    "Who was Cleopatra?", "What is the oldest pyramid in Egypt?", "How did the Egyptians write hieroglyphs?",
    "Why did ancient Egyptians worship cats?", "What caused the end of the Old Kingdom?",
    "Who was the most powerful pharaoh?", "How long did it take to build the Great Pyramid?",
    "What is the Book of the Dead?", "Who discovered Tutankhamun's tomb?",
]
# objects held elsewhere (so they are not in these records); each is checked against the cards before use
ELSEWHERE = [
    "the Rosetta Stone", "the bust of Nefertiti", "Tutankhamun's gold funerary mask", "the Narmer Palette",
    "the Palermo Stone", "the Turin Royal Canon", "the Papyrus of Ani", "the Merneptah Stele",
    "the Great Harris Papyrus", "the Ebers Papyrus", "the Amarna Letters", "the Book of the Dead of Hunefer",
    "the Sphinx of Taharqa", "the Colossi of Memnon", "the Abu Simbel colossi", "the Gayer-Anderson Cat",
    "the Statue of Khafre in Cairo", "the Mask of Khufu", "the Pyramid Texts of Unas",
]
ELSEWHERE_Q = [
    "Tell me about {name}.", "What is {name} made of?", "When was {name} made?", "Where can I see {name}?",
    "Is {name} in this museum?", "What can you tell me about {name}?", "How big is {name}?",
]

# ---------------------------------------------------------------------------- fixed refusals
REFUSE_OFF_TOPIC = [
    "I can only help with the Egyptian objects in the records I have from the Met, the Cleveland Museum of Art and the Louvre, so I can't answer that. If you give me an object's title or number, or send a photo, I can tell you what its record says.",
    "That's outside what I can help with: I answer questions about the Egyptian objects in the Met, Cleveland and Louvre records. Send me a photo or an object's title or number and I'll tell you what the record says.",
    "Sorry, I can't help with that one. I work from the museums' records of Egyptian objects (the Met, the Cleveland Museum of Art and the Louvre). Ask me about a particular object, by name, number or photo, and I'll answer from its record.",
]
REFUSE_GENERAL = [
    "I answer from the museums' records of their own objects rather than from general knowledge, and none of the records I have covers that. If you tell me which object you're looking at, by title, number or photo, I can tell you what its record says.",
    "That's a general question, and I only answer from the records of the objects in the Met, Cleveland and Louvre collections, not from memory. Tell me about an object you're looking at and I'll tell you what its record says.",
    "I don't have a record that answers that, and I keep to what the records say instead of answering from memory. If you point me to an object, by title, number or photo, I can tell you what its record says.",
]
REFUSE_ELSEWHERE = [
    "I can't find {name} in the records I have, so I can't tell you about it. My records cover the Egyptian objects of the Met, the Cleveland Museum of Art and the Louvre only. If you meant a different object, give me its title or number.",
    "None of the records I have is about {name}, so I won't answer from memory. I only have records for the Egyptian objects of the Met, the Cleveland Museum of Art and the Louvre. If you have an object's title or number, I can look at its record.",
    "{Name} is not in the records I have (the Met, the Cleveland Museum of Art and the Louvre), so I can't say anything about it. Tell me an object from those collections and I'll answer from its record.",
]
ELSEWHERE_WITH_CARDS = [
    "{Name} isn't in the records I have, and the records shown with your question are about other objects, so I won't answer from them. I only have records for the Egyptian objects of the Met, the Cleveland Museum of Art and the Louvre. If you have a title or an object number, I'll look at that record.",
    "I can't find {name} here: none of the records I was given is about it. I only answer from the records of the Met, the Cleveland Museum of Art and the Louvre. Give me a title or object number and I'll answer from that record.",
]
REFUSE_BLURRY = {
    "blur": [
        "I can't match this photo to a record: it is too blurry for me to tell the object. Could you send a sharper photo, or tell me the title or object number from the label?",
        "This photo is too blurry for me to find a matching record, and I don't want to guess. A sharper photo, or the title or number on the label, would let me find it.",
    ],
    "crop": [
        "I can't match this photo to a record: it is cropped too tightly for me to tell which object it is. Could you send a wider photo of the whole object, or the title or number from the label?",
        "The photo is cropped so closely that I can't tell which object it is, so I can't pick a record. A wider shot, or the title or object number from the label, would help.",
    ],
    "dark": [
        "I can't match this photo to a record: it is too dark for me to tell the object. Could you send a brighter photo, or the title or object number from the label?",
        "This photo is too dark for me to find a matching record, and I'd rather not guess. A brighter photo, or the title or number on the label, would help.",
    ],
}
REFUSE_NOMATCH_PHOTO = [
    "I can't find a record that matches this photo among the records I was given, so I won't guess what it is. If you can tell me the title or object number from the label, I'll look at that record, or you can try another photo.",
    "None of the records I have fits this photo, so I can't tell you about it. Could you send another photo, or the title or number from the label?",
    "I wasn't given a record that fits this photo, and I don't want to describe an object I can't match. The title or object number from the label would let me find it.",
]
REFUSE_OUTSIDE_PHOTO = [
    "I can't match this to any record: it doesn't look like an object from the Met, Cleveland or Louvre Egyptian collections that I have records for, so I won't guess. If you're looking at one of their objects, send a photo of it or tell me its title or number.",
    "This doesn't match any record I have, and I only answer about the Egyptian objects of the Met, the Cleveland Museum of Art and the Louvre. If you meant one of their objects, try another photo or give me its title or number.",
]
NO_RECORDS_TEXT = "(no record matched this question)"
NO_RECORDS_PHOTO = "(no record matched this photo with enough confidence)"

# ---------------------------------------------------------------------------- wrong-premise lead-ins (visitor side)
PREMISE_Q = {
    "museum": [
        "Is {obj} one of {wrong}'s pieces? I'd like to know about it.",
        "I read that {obj} is in {wrong}. Can you tell me about it?",
        "Which gallery of {wrong} is {obj} in?",
    ],
    "material": [
        "Why is {obj} made of {wrong}?", "{Obj} is made of {wrong}, isn't it?",
        "I assume {obj} is made of {wrong}. Am I right?",
    ],
    "date": [
        "{Obj} is from about {wrong}, right?", "Is it true that {obj} dates to {wrong}?",
        "My guide said {obj} is from {wrong}. Is that correct?",
    ],
    "dynasty": [
        "{Obj} is from {wrong}, isn't it?", "Is {obj} from {wrong}?",
        "I thought {obj} belonged to {wrong}. Is that right?",
    ],
    "ruler": [
        "{Obj} was made under {wrong}, wasn't it?", "Was {obj} made for {wrong}?",
        "I read that {obj} is from the time of {wrong}. Is that so?",
    ],
    "place": [
        "{Obj} comes from {wrong}, doesn't it?", "Was {obj} found at {wrong}?",
        "I was told {obj} is from {wrong}. Is that right?",
    ],
}
WRONG_MATERIALS = ["granite", "basalt", "bronze", "silver", "alabaster", "marble", "ivory", "glass", "iron", "gold", "wood", "limestone", "faience", "sandstone", "bone", "stone"]
WRONG_PLACES = ["Alexandria", "Amarna", "Abu Simbel", "Memphis", "Thebes", "Saqqara", "Giza", "Aswan", "Luxor", "Abydos", "Karnak", "Philae"]
# places that lie in the same area: a card that names one of them does not contradict a visitor who names another
PLACE_REGIONS = {
    "thebes": ["thebes", "theban", "luxor", "karnak", "qurna", "deir el-bahri", "bahari", "medinet habu", "malqata", "malkata", "valley of the kings",
               "valley of the queens", "asasif", "deir el-medina", "ramesseum", "dra abu", "el-tarif", "tod", "armant", "kom el-hettan"],
    "memphis": ["memphis", "memphite", "saqqara", "giza", "dahshur", "lisht", "abusir", "meidum", "mit rahina", "mit rahineh", "sakkara", "heliopolis", "cairo"],
    "aswan": ["aswan", "philae", "elephantine", "abu simbel", "kom ombo", "nubia", "nubian", "kerma", "kush", "edfu", "esna", "gebel el-silsila"],
    "amarna": ["amarna", "akhetaten", "tell el-amarna", "hermopolis", "ashmunein", "meir", "asyut", "beni hasan", "el-bersheh", "minya"],
    "alexandria": ["alexandria", "delta", "tanis", "bubastis", "sais", "tell ", "fayum", "faiyum", "hawara", "lahun", "kahun", "illahun"],
    "abydos": ["abydos", "naqada", "nagada", "dendera", "coptos", "qift", "hiw", "badari", "el-amra", "abadiya"],
}
# which area each wrong place belongs to
WRONG_PLACE_REGION = {"Alexandria": "alexandria", "Amarna": "amarna", "Abu Simbel": "aswan", "Memphis": "memphis", "Thebes": "thebes",
                      "Saqqara": "memphis", "Giza": "memphis", "Aswan": "aswan", "Luxor": "thebes", "Abydos": "abydos", "Karnak": "thebes",
                      "Philae": "aswan"}
# a ruler and the dynasty he or she belongs to (a visitor's wrong ruler must be 3+ dynasties away from the card's)
WRONG_RULERS = {"Khufu": 4, "Djoser": 3, "Hatshepsut": 18, "Thutmose III": 18, "Amenhotep III": 18, "Akhenaten": 18, "Tutankhamun": 18,
                "Seti I": 19, "Ramesses II": 19, "Cleopatra VII": 32, "Mentuhotep II": 11, "Senusret III": 12, "Psamtik I": 26}
ERA_DYNASTIES = {"Early Dynastic Period": (1, 2), "Old Kingdom": (3, 6), "First Intermediate Period": (7, 10), "Middle Kingdom": (11, 13),
                 "Second Intermediate Period": (14, 17), "New Kingdom": (18, 20), "Third Intermediate Period": (21, 25),
                 "Late Period": (26, 31), "Ptolemaic Period": (32, 32), "Roman Period": (33, 40)}

# short asks, for a question that wants two things at once
SHORT_ASK = {
    "material": "what it is made of", "dimensions": "how big it is", "date": "when it was made",
    "era": "which period it is from", "place": "where it is from", "onview": "whether it is on display",
    "credit": "how the museum acquired it", "ruler": "which ruler it is linked to", "dynasty": "which dynasty it belongs to",
}
MULTI_Q = [
    "Can you tell me {a} and {b} for {obj}?", "For {obj}, I'd like to know {a} and {b}.",
    "Two questions about {obj}: {a}, and {b}?", "What do you know about {obj}? I want to know {a} and {b}.",
]

# ---------------------------------------------------------------------------- misc
POLITE_TAIL = [" Thanks!", " Thank you.", " Please.", ""]
