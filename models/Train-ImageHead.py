#!/usr/bin/env python3
"""
Train-ImageHead.py
==================
Egyptian Antiquities Provenance Lakehouse - the "photo -> period / kind of object / excavation site" model trained on ALL THREE museums
(Met + Cleveland + Louvre).

What it does
    * DINOv2 stays FROZEN (the fingerprints already exist: embeddings_all).  What is trained is a light "head" on top of the fingerprints:
      a small neural net + a nearest-neighbour vote, averaged.  (Fine-tuning the big model itself did not help: see finetune_out.)
    * Four questions (the first three are the same words for the three museums):
        era   - the 13 periods of dim_era (from the museum's year range; 'Undated' is left out)
        type  - about 28 coarse kinds of object (shabti, amulet, scarab, vessel ...), made by keyword rules over the museum's own type words
                (Louvre: French + the project's English glossary).  The rules are OURS: see TYPE_RULES.
        site  - the findspot, as the English Wikidata label (Saqqara, Deir el-Bahari ...), only sites with at least --min-site objects
        material - about 17 coarse materials (faience, limestone, wood ...) read from the museum's 'medium' words.  Met + Cleveland ONLY:
                   the Louvre table has no material column, so the Louvre is never used to train or to test this one.
    * One photo is never trusted alone: the answer for an OBJECT is the average over its photos.
    * Photos that are the same file for several different objects (placeholder pictures) are thrown away first, as in Eval-Retrieval.py.

How it is tested (the honest part - every number is on OBJECTS the model never saw)
    random   : 20% of the objects held out at random                       -> the optimistic number (twins of one find are on both sides)
    grouped  : 20% of the acquisition lots / inventory series held out     -> the strict number (new lots, same museums)
    museum   : train on two museums, test on the third (three times)       -> the strictest number (a museum it has never seen)
    The reported numbers come with the 'majority' baseline (always answer the most common class) so they mean something.
    Extra checks: which sites exist in two museums (the only fair test of 'site'), and how easily a photo gives away its MUSEUM
    (if that is easy, a model can cheat by recognising the museum instead of the object).

Run (PowerShell):
    py -3.14 D:\\gold_app\\Train-ImageHead.py
    py -3.14 D:\\gold_app\\Train-ImageHead.py --quick          (grouped test + final model only; about a third of the time)
    py -3.14 D:\\gold_app\\Train-ImageHead.py --tasks material --add            (only the new questions, ADDED to the existing image_head_final.joblib)
    py -3.14 D:\\gold_app\\Train-ImageHead.py --suggest-era    (no training: a period suggestion for every Louvre object that has a photo but no date)
Needs: numpy, pandas, scikit-learn, joblib.  No GPU.  It only READS the fingerprints and the Gold table and WRITES --out.
"""
import argparse
import os
import re
import sys
import time
import warnings

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
warnings.filterwarnings("ignore")

try:
    import numpy as np
    import pandas as pd
    import joblib
    import sklearn
    from sklearn.decomposition import PCA
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import f1_score
    from sklearn.neural_network import MLPClassifier
except ImportError as e:
    print("A package is missing: %s\nRun:  pip install numpy pandas scikit-learn joblib" % (e.name or e))
    sys.exit(1)

MUSEUMS = ["met", "cleveland", "louvre"]          # the order everywhere: the Louvre last
MIN_MATERIAL = 40                                           # a material needs at least this many objects to be a class
ERA_ORDER = ["Prehistoric and Predynastic", "Early Dynastic Period", "Old Kingdom", "First Intermediate Period", "Middle Kingdom",
             "Second Intermediate Period", "New Kingdom", "Third Intermediate Period", "Late Period", "Ptolemaic Period", "Roman Period",
             "Byzantine Period", "Islamic Period and later"]

# --------------------------------------------------------------------------- the kind of object, in the same words for the three museums
# First match wins.  The patterns read English AND French words.  Cleveland has its own 'classification' (CLEVELAND below).
TYPE_RULES = [
    ("modern copy or cast",   r"facsimile|replica|reproduction|forgery|\bfake\b|\bfaux\b|\bcasts?\b|plaster"),
    ("jar label",             r"jar label"),
    ("mummy label",           r"mummy label|mummy tag|étiquette de momie"),
    ("papyrus",               r"papyrus"),
    ("ostracon",              r"ostrac|ostrak"),
    ("shabti",                r"shabti|ushabti|serviteur fun"),
    ("canopic jar",           r"canopic|canope"),
    ("scarab",                r"scarab|scaraboid|scaraboïd|cowroid"),
    ("seal or sealing",       r"\bseals?\b|sealing|sceau|cachet|\bbulle\b|bulla"),
    ("model or mould",        r"\bmold|\bmould|moule|\bmodel\b|\bmodels\b|modèle|maquette|trial piece|sculptor"),
    ("amulet",                r"amulet|oudjat|wedjat|udjat"),
    ("coin",                  r"\bcoins?\b|monnaie|tetradrachm|tétradrachme|drachm|obol|denarius|didrachm|statère|numismat"),
    ("foundation deposit",    r"foundation|fondation"),
    ("coffin or mask",        r"coffin|cercueil|sarcophag|mummy case|cartonnage|\bmask|masque|mummy board|\blid of"),
    ("stela",                 r"\bstela|\bstele|stèle|false door|fausse porte"),
    ("relief or wall block",  r"relief|talatat|paroi|\bwall\b|mural|frieze|frise|fresco|\bblock\b|\bbloc\b"),
    ("statue",                r"statue|statuette|sculpture|\bheads?\b|\btête|\bbust|buste|sphinx|torso|portrait|colossal|\bgroup\b"),
    ("figurine",              r"figurine|\bfigures?\b|\bdoll\b|poupée|\bidol"),
    ("jewellery",             r"bead|perle|necklace|collier|\brings?\b|bague|bracelet|earring|boucle d.oreille|pendant|pendentif|jewel|bijou|armlet|anklet|diadem|crown|couronne|pectoral|collar|gorget|clasp|fermoir|\bstrings?\b|spacer|usekh|menat|girdle|ceinture|hairpin|épingle|earplug|\bpin\b|\bbuttons?\b"),
    ("vessel",                r"\bjars?\b|\bvases?\b|vase |bowl|\bbol\b|\bdish|\bcup\b|\bcoupe\b|\bpot\b|jarre|flacon|cruche|bouteille|alabastr|vessel|beaker|bottle|flask|amphor|\blamps?\b|lampe|kohl|\bplate\b|assiette|platter|ewer|aiguière|situla|tazza|ointment|unguent|pyxis|goblet|offering stand|basin|bassin|\bjug\b|pottery|ceramic|céramique|sherd|tesson|couvercle|\blid\b|\bjarlet|\bstand\b|support|gobelet|écuelle|\btasse|\bpichet|\bverre\b|\bglass\b|krater|cratère|chalice|calice|juglet|bilbil|balsamar|aryball|incense|censer|brûle-parfum|strainer|passoire|\bcruet|oenochoe|rhyton|\bholder"),
    ("textile",               r"linen|textile|tissu|cloth|garment|tunic|tapestry|embroider|shroud|linceul|bandelette|wrapping|\brobe\b|sandal|\bmat\b|\brope\b|\bcord\b|\bwig\b|perruque|cheveux|hair|\bnet\b|filet"),
    ("tool or weapon",        r"\btools?\b|knife|couteau|sickle|faucille|arrowhead|pointe de flèche|chisel|ciseau|\bblade|\blame\b|\baxe\b|hache|adze|herminette|weapon|\barme\b|dagger|poignard|spear|\blance\b|harpoon|\bhook|hameçon|needle|aiguille|\bawl\b|poinçon|spindle|fuseau|whorl|fusaïole|\bhoe\b|\bpick\b|\bsaw\b|scraper|grattoir|\bflake|éclat|flint|silex|\bmace\b|massue|\bbow\b|\barc\b|shield|bouclier|spatula|spatule|\bweights?\b|poids|\bscale\b|balance|\bruler?\b|outil|implement|\barrows?\b|\bflèche|\bax\b|mallet|maillet|grinding|whetstone|polisher|polissoir|burin|\bcore\b|nucleus|bifacial|plumb|fil à plomb|\bbit\b|\bnail\b|\bclou\b|\bpeg\b|hammer|marteau|pestle|pilon|mortar|mortier|grinder|meule|quern"),
    ("toiletry or palette",   r"mirror|miroir|\brazor|rasoir|\bcomb\b|peigne|tweezers|pince|palette|\bspoon|cuillère|cosmetic|fard|tattoo"),
    ("game or music",         r"\bgames?\b|\bjeu\b|\bjeux\b|senet|draught|\bdice?\b|music|sistr|flute|\bharp\b|clapper|castanet|rattle|hochet|\btoy|jouet|gaming|pion\b|playing"),
    ("furniture or wood",     r"furniture|meuble|\bchair|stool|tabouret|\bbed\b|\blit\b|\bbox\b|coffret|boîte|\bchest\b|cabinet|headrest|appuie-tête|\bwood|\bbois\b|casket|\bstaff\b|bâton|sceptre|scepter|\bcane\b"),
    ("funerary equipment",    r"funerary|funéraire|mummy|momie|burial|\boffering|offrande|\bheart\b|\bcœur\b|pillow|\bcones?\b|\bcône|wesekh|bandage|embalm|momification|natron"),
    ("architectural element", r"\btiles?\b|\btuile|carreau|inlay|incrustation|architectur|column|colonne|lintel|linteau|capital|chapiteau|\bdoor|\bporte\b|\bstud\b|rosette|plaque|plaquette|\bbrick|brique|ceiling|plafond|\bfloor|\bslab\b|dalle|pavement|\bbase\b|socle|pedestal|piédestal|obelisk|obélisque|naos|shrine|chapelle|niche|\bgate"),
    ("writing or drawing",    r"manuscript|calligraph|drawing|dessin|painting|peinture|photograph|\bprint|\bbook|\blivre|tablet|tablette|inscription|graffit|\bsketch|\bnote|\bletter|lettre|stamp|\btitle|\btext\b|\btexte"),
]
_TYPE_RX = [(n, re.compile(p, re.I)) for n, p in TYPE_RULES]
CLEVELAND = {"Textile": "textile", "Embroidery": "textile", "Tapestry": "textile", "Garment": "textile", "Funerary Equipment": "funerary equipment",
             "Sculpture": "statue", "Jewelry": "jewellery", "Tools and Equipment": "tool or weapon", "Amulets": "amulet", "Vessels": "vessel",
             "Scarabs": "scarab", "Seals": "seal or sealing", "Glyptic": "seal or sealing", "Cosmetic Objects": "toiletry or palette", "Ceramic": "vessel",
             "Coins": "coin", "Manuscript": "writing or drawing", "Calligraphy": "writing or drawing", "Drawing": "writing or drawing",
             "Painting": "writing or drawing", "Photograph": "writing or drawing", "Arms and Armor": "tool or weapon",
             "Furniture and woodwork": "furniture or wood", "Wood": "furniture or wood", "Forgery": "modern copy or cast", "Glass": "vessel"}


def coarse_type(museum, text, classification=""):
    if museum == "cleveland" and classification in CLEVELAND:
        return CLEVELAND[classification]
    for name, rx in _TYPE_RX:
        if rx.search(text or ""):
            return name
    return "other"


def series_group(museum, number):
    """The acquisition lot / inventory series of an object, so that 'twins' of one find stay on the same side of a test.
       Met '26.7.1234' -> '26.7' (year.lot);  Cleveland '1914.594' -> '1914';  Louvre 'E 6679; MG 2504' -> 'E66' (inventory number // 100)."""
    n = str(number)
    if museum == "met":
        p = n.split(".")
        return "met|" + (".".join(p[:2]) if len(p) >= 2 else n)
    if museum == "cleveland":
        return "cle|" + n.split(".")[0]
    m = re.match(r"^\s*([A-Za-z]+)\s*(\d+)", n)
    if m:
        return "lou|%s%d" % (m.group(1).upper(), int(m.group(2)) // 100)
    return "lou|" + re.sub(r"\d", "", n)[:6]


# --------------------------------------------------------------------------- the material, from the 'medium' words (Met + Cleveland; the Louvre has none)
MATERIAL_RULES = [
    ("steatite",                    r"steatite"),
    ("faience",                     r"faience|fayence|egyptian blue|\bfrit\b|\bpaste\b"),
    ("glass",                       r"\bglass\b"),
    ("semi-precious stone",         r"carnelian|amethyst|lapis|turquoise|jasper|agate|garnet|feldspar|felspar|beryl|quartz|rock crystal|haematite|hematite|obsidian|chalcedony|onyx|malachite|amazonite|peridot"),
    ("ivory, bone or shell",        r"ivory|\bbone\b|\bhorn\b|\bshell\b|tortoise|tusk|antler|eggshell"),
    ("gold or silver",              r"\bgold\b|\bsilver\b|electrum"),
    ("copper alloy or other metal", r"bronze|copper|cupreous|\bbrass\b|\biron\b|\blead\b|\btin\b|\bmetal\b"),
    ("textile",                     r"linen|\bwool\b|cotton|\bsilk\b|tapestry|textile|\bflax\b|embroider|tabby|weave"),
    ("papyrus or paper",            r"papyrus|\bpaper\b|parchment|vellum"),
    ("wood",                        r"\bwood|cedar|ebony|acacia|sycamore|tamarisk|\bfir\b|\bpine\b|\bbox\b"),
    ("pottery or clay",             r"pottery|ceramic|terracotta|terra cotta|\bclay\b|\bmud\b|earthenware|\bmarl\b|\bware\b|sherd|\bbrick|\bfired\b|slip"),
    ("limestone",                   r"limestone|\bchalk\b"),
    ("travertine (alabaster)",      r"travertine|alabaster|calcite"),
    ("flint or chert",              r"flint|chert"),
    ("other stone",                 r"sandstone|granite|granodiorite|basalt|diorite|quartzite|schist|greywacke|siltstone|marble|gneiss|dolerite|breccia|porphyry|\bstone\b|\bslate\b|andesite|anorthosite|metagraywacke|graywacke|serpentin|anhydrite|gabbro|syenite|gritstone|mortar|conglomerate|tuff"),
    ("plaster or cartonnage",       r"plaster|gesso|stucco|cartonnage|\bgypsum\b"),
    ("plant fibre or leather",      r"leather|\breed\b|\brush\b|\bpalm\b|basket|\brope\b|fibre|fiber|straw|grass|\bcord\b|\bhide\b"),
]
_MAT_RX = [(n, re.compile(p, re.I)) for n, p in MATERIAL_RULES]


def coarse_material(text):
    """first rule that matches the museum's 'medium' words; None when there is nothing to read; 'other' when no rule matches (dropped later)"""
    t = (text or "").strip()
    if not t or t.lower() in ("unknown", "[]", "nan"):
        return None
    for n, rx in _MAT_RX:
        if rx.search(t):
            return n
    return "other"


# --------------------------------------------------------------------------- data
def l2(a):
    a = a.astype(np.float32)
    return a / np.maximum(np.linalg.norm(a, axis=1, keepdims=True), 1e-12)


def index_hash(emb):
    """(number of photos, a short hash of their file names) of the fingerprint index: the Viewer uses it to be sure it loads the SAME rows the head was trained on"""
    import hashlib
    folder = emb if os.path.isdir(emb) else os.path.dirname(emb)
    ix = pd.read_csv(os.path.join(folder, "dinov2-base_index.csv"), encoding="utf-8-sig", dtype=str, keep_default_na=False)
    return len(ix), hashlib.md5("\n".join(ix["file"].astype(str)).encode("utf-8")).hexdigest()


def load_features(folder, features, ix):
    """the fingerprint matrix, one row per photo of the index.  dino = DINOv2-base cls+mean (the Viewer's fingerprint); clip = CLIP-L/14; both = the two, each normalised, side by side"""
    z = np.load(os.path.join(folder, "dinov2-base.npz"))
    X = l2(np.hstack([l2(z["cls"]), l2(z["mean"])]))
    if features == "dino":
        return X
    cn, ci = os.path.join(folder, "clip-l14.npz"), os.path.join(folder, "clip-l14_index.csv")
    for p_ in (cn, ci):
        if not os.path.exists(p_):
            raise SystemExit("File not found: %s  (run Embed-Images.py --model clip-l14 and Merge-Embeddings.py with --models dinov2-base clip-l14 first)" % p_)
    cix = pd.read_csv(ci, encoding="utf-8-sig", dtype=str, keep_default_na=False)
    if len(cix) != len(ix) or not (cix["file"].values == ix["file"].values).all() or not (cix["md5"].values == ix["md5"].values).all():
        raise SystemExit("clip-l14_index.csv is not the same list of photos, in the same order, as dinov2-base_index.csv: the two fingerprints cannot be put side by side.")
    C = l2(np.load(cn)["emb"])
    return C if features == "clip" else l2(np.hstack([X, C]))


def load_photos(emb, gold_csv, titles_csv, min_site, features="dino"):
    folder = emb if os.path.isdir(emb) else os.path.dirname(emb)
    npz = os.path.join(folder, "dinov2-base.npz")
    idx = os.path.join(folder, "dinov2-base_index.csv")
    for p in (npz, idx, gold_csv):
        if not os.path.exists(p):
            raise SystemExit("File not found: %s" % p)
    ix = pd.read_csv(idx, encoding="utf-8-sig", dtype=str, keep_default_na=False)
    X = load_features(folder, features, ix)                                  # dino = the same fingerprint as the Viewer: cls + mean
    if len(ix) != len(X):
        raise SystemExit("The index has %d rows but the fingerprints %d." % (len(ix), len(X)))
    ix["row"] = np.arange(len(ix))
    ix["obj"] = ix["museum"] + "|" + ix["object_key"]
    n_obj = ix.groupby("md5")["obj"].nunique()
    shared = ix["md5"].isin(n_obj[n_obj > 1].index) | (ix["ok"].astype(str) != "1")
    print("photos: %d, thrown away (unreadable or the same file for several objects): %d" % (len(ix), shared.sum()), flush=True)
    ix = ix[~shared]

    g = pd.read_csv(gold_csv, encoding="utf-8-sig", dtype=str)
    g["museum"] = g["museum_name"].str.lower()
    g["text"] = g["object_type"].fillna("")
    if titles_csv and os.path.exists(titles_csv):
        tr = pd.read_csv(titles_csv, encoding="utf-8-sig", dtype=str).drop_duplicates("title_fr").set_index("title_fr")["title_en"]
        lou = g["museum"] == "louvre"
        g.loc[lou, "text"] = g.loc[lou, "text"] + " | " + g.loc[lou, "text"].map(tr).fillna("")
    else:
        print("(no English Louvre glossary found: the Louvre types are read from the French words only)")
    g["type"] = [coarse_type(m, t, c) for m, t, c in zip(g["museum"], g["text"], g["classification"].fillna(""))]
    g["type"] = g["type"].where(g["type"] != "other")
    g["era"] = g["era_name"].where(g["era_name"].isin(ERA_ORDER))
    g["site"] = g["site_wikidata_label"]
    med = g["medium"].fillna("") if "medium" in g.columns else pd.Series("", index=g.index)
    g["material"] = [coarse_material(m) if mu != "louvre" else None for m, mu in zip(med, g["museum"])]   # the Louvre table has no material column
    g["material"] = g["material"].where(g["material"] != "other")                                         # 'something else' is not an answer
    g["grp"] = [series_group(m, n) for m, n in zip(g["museum"], g["object_number"])]
    j = ix.merge(g[["museum", "source_key", "era", "type", "site", "material", "grp", "object_number"]], left_on=["museum", "object_key"],
                 right_on=["museum", "source_key"], how="inner").reset_index(drop=True)
    cnt = j.drop_duplicates("obj").groupby("site").size()
    j.loc[~j["site"].isin(cnt[cnt >= min_site].index), "site"] = np.nan
    cm = j.drop_duplicates("obj").groupby("material").size()
    j.loc[~j["material"].isin(cm[cm >= MIN_MATERIAL].index), "material"] = np.nan
    Xs = X[j["row"].values]
    print("photos used: %d of %d objects: %s" % (len(j), j["obj"].nunique(), j.drop_duplicates("obj")["museum"].value_counts().to_dict()), flush=True)
    return j, Xs


# --------------------------------------------------------------------------- the head: a small neural net + a nearest-neighbour vote
def knn_proba(Xtr, ytr, Xq, n_class, k=15, chunk=1000):
    Y = np.eye(n_class, dtype=np.float32)[ytr]
    out = np.zeros((len(Xq), n_class), np.float32)
    for s in range(0, len(Xq), chunk):
        S = Xq[s:s + chunk] @ Xtr.T
        part = np.argpartition(-S, k, axis=1)[:, :k]
        sim = np.take_along_axis(S, part, axis=1)
        w = 1.0 / np.maximum(1.0 - sim, 1e-3)                              # near photos count more (cosine distance weighting)
        out[s:s + chunk] = (w[:, :, None] * Y[part]).sum(1)
    return out / np.maximum(out.sum(1, keepdims=True), 1e-9)


class Head:
    """PCA(512) -> standardise -> MLP(1024)   averaged with   a 15-nearest-neighbour vote on the full fingerprints."""

    def __init__(self, seed, pca_dim=512):
        self.seed, self.pca_dim = seed, pca_dim

    def fit(self, X, y, classes, pca=None):
        self.classes = list(classes)
        yi = np.array([self.classes.index(v) for v in y])
        self.pca = pca or PCA(self.pca_dim, random_state=self.seed).fit(X[::3])
        Z = self.pca.transform(X)
        self.sd = Z.std(0) + 1e-9
        self.mlp = MLPClassifier((1024,), alpha=1e-2, early_stopping=True, max_iter=80, random_state=self.seed).fit(Z / self.sd, yi)
        self.Xtr, self.ytr = X, yi
        return self

    def predict_proba(self, X):
        C = len(self.classes)
        Pm = np.zeros((len(X), C), np.float32)
        Pm[:, self.mlp.classes_] = self.mlp.predict_proba(self.pca.transform(X) / self.sd)
        Pk = knn_proba(self.Xtr, self.ytr, X, C)
        return (Pm + Pk) / 2, Pm, Pk


def to_objects(P, dd):
    """photo-level probabilities -> one row per object (the mean over its photos)"""
    df = pd.DataFrame(P)
    df["obj"] = dd["obj"].values
    Po = df.groupby("obj", sort=False).mean()
    first = dd.drop_duplicates("obj").set_index("obj").loc[Po.index]
    return Po.values, first


def score(Po, first, task, classes, base_class, tag):
    y = first[task].values
    cl = np.array(classes)
    pred = cl[Po.argmax(1)]
    top3 = np.mean([yy in cl[np.argsort(-p)[:3]] for yy, p in zip(y, Po)])
    r = dict(protocol=tag, task=task, n_objects=len(y), accuracy=np.mean(pred == y), top3=top3,
             macro_f1=f1_score(y, pred, average="macro"), majority_baseline=np.mean(y == base_class))
    if task == "era":
        pos = {e: i for i, e in enumerate(ERA_ORDER)}
        r["within_one_era"] = np.mean([abs(pos[a] - pos[b]) <= 1 for a, b in zip(y, pred)])
    for m in MUSEUMS:
        sel = first["museum"].values == m
        r["acc_" + m] = np.mean(pred[sel] == y[sel]) if sel.sum() >= 20 else np.nan
        r["n_" + m] = int(sel.sum())
    return r, pred


def split_random(d, rng, frac=0.2):
    objs = d["obj"].unique()
    rng.shuffle(objs)
    te = set(objs[: int(len(objs) * frac)])
    m = d["obj"].isin(te).values
    return ~m, m


def split_grouped(d, rng, frac=0.2):
    groups = d["grp"].unique()
    rng.shuffle(groups)
    per = d.drop_duplicates("obj").groupby("grp").size()
    te, tot, target = set(), 0, frac * per.sum()
    for g_ in groups:
        if tot >= target:
            break
        te.add(g_)
        tot += per[g_]
    m = d["grp"].isin(te).values
    return ~m, m


# --------------------------------------------------------------------------- a period suggestion for the Louvre objects that have a photo but no date
def suggest_era(a, j, X):
    """Uses the SAVED era head (no training).  The result is a list for an expert to check: it is NOT a finding and is not entered into the Gold layer."""
    jfile = os.path.join(a.out, "image_head_final.joblib")
    if not os.path.exists(jfile):
        raise SystemExit("Not found: %s - train first." % jfile)
    jb = joblib.load(jfile)
    n_rows, ihash = index_hash(a.emb)
    if jb.get("n_rows") != n_rows or jb.get("index_hash") != ihash:
        raise SystemExit("The saved head was trained on a different list of photos than --emb.")
    t = jb["tasks"]["era"]
    classes = t["classes"]
    pos = np.full(n_rows, -1, np.int64)
    pos[j["row"].values] = np.arange(len(j))
    Xtr = X[pos[t["train_rows"]]]
    und = j[(j["museum"] == "louvre") & j["era"].isna()].reset_index(drop=True)
    Xu = X[(j["museum"] == "louvre").values & j["era"].isna().values]
    print("Louvre photos of objects with no period: %d (objects: %d)" % (len(und), und["obj"].nunique()), flush=True)
    Pm = np.zeros((len(Xu), len(classes)), np.float32)
    Pm[:, t["mlp"].classes_] = t["mlp"].predict_proba(t["pca"].transform(Xu) / t["sd"])
    Pk = knn_proba(Xtr, t["train_labels"], Xu, len(classes))
    Po, first = to_objects((Pm + Pk) / 2, und)
    order = np.argsort(-Po, axis=1)[:, :3]
    top = np.take_along_axis(Po, order, axis=1)
    g = pd.read_csv(a.gold, encoding="utf-8-sig", dtype=str)
    g = g[g["museum_name"].str.lower() == "louvre"].set_index("source_key")
    out = pd.DataFrame(dict(object_number=first["object_number"].values, source_key=first.index.str.split("|").str[1].values,
                            n_photos=und.groupby("obj", sort=False).size().loc[first.index].values))
    for i in range(3):
        out["period_%d" % (i + 1)] = np.array(classes)[order[:, i]]
        out["confidence_%d" % (i + 1)] = top[:, i].round(3)
    for c in ("title", "object_name", "object_type", "date_text", "period_text"):
        out[c] = out["source_key"].map(g[c]) if c in g.columns else ""
    cfile = os.path.join(a.out, "confidence_table.csv")
    out["bin"] = pd.cut(out["confidence_1"], [0, .3, .4, .5, .6, .7, .8, .9, 1.0001]).astype(str)
    if os.path.exists(cfile):
        ct = pd.read_csv(cfile)
        ct = ct[ct["task"] == "era"].set_index("bin")["accuracy"]
        out["measured_accuracy_of_dated_objects_at_this_confidence"] = out["bin"].map(ct).round(3)
    out = out.drop(columns="bin").sort_values("confidence_1", ascending=False)
    path = os.path.join(a.out, "era_suggestions_undated_louvre.csv")
    out.to_csv(path, index=False, encoding="utf-8-sig")
    print("written: %s (%d objects)" % (path, len(out)))
    c = out["confidence_1"]
    print("confidence of the first suggestion: median %.2f; share >= 0.9: %.1f%%; share < 0.5: %.1f%%" % (c.median(), 100 * (c >= 0.9).mean(), 100 * (c < 0.5).mean()))
    tp = os.path.join(a.out, "test_predictions_era_grouped.csv")
    if os.path.exists(tp):
        tt = pd.read_csv(tp)
        tl = tt[tt["museum"] == "louvre"]["confidence"]
        print("for comparison, the DATED Louvre test objects: median %.2f; share >= 0.9: %.1f%%; share < 0.5: %.1f%%" % (tl.median(), 100 * (tl >= 0.9).mean(), 100 * (tl < 0.5).mean()))
    print("suggested periods:\n%s" % out["period_1"].value_counts().to_string())
    return 0


# --------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description="Train the photo -> era / type / site head on the three museums and test it honestly.")
    ap.add_argument("--emb", default=r"D:\data\bronze\embeddings_all", help="folder with dinov2-base.npz + dinov2-base_index.csv (Met + Cleveland + Louvre)")
    ap.add_argument("--gold", default=r"C:\Users\ebrahem\OneDrive\Desktop\egyptain lakehouse\2_Flattened_Gold_Layer_Dataset\gold_flat_artifact.csv")
    ap.add_argument("--titles", default=r"D:\gold_app\viewer\data\louvre_title_full_en.csv", help="the project's English glossary of the Louvre titles (optional)")
    ap.add_argument("--out", default=r"D:\gold_app\image_head_output")
    ap.add_argument("--tasks", nargs="*", default=["era", "type", "site", "material"], choices=["era", "type", "site", "material"])
    ap.add_argument("--features", default="dino", choices=["dino", "clip", "both"], help="which fingerprint the head reads: dino (default, what the Viewer uses), clip (CLIP-L/14) or both side by side. clip/both need --emb to hold clip-l14.npz as well")
    ap.add_argument("--add", action="store_true", help="add the --tasks to the EXISTING image_head_final.joblib / results.csv / confidence_table.csv in --out instead of replacing them")
    ap.add_argument("--suggest-era", action="store_true", help="no training and no test: write a period suggestion for every Louvre object with a photo and no date, from the saved head")
    ap.add_argument("--min-site", type=int, default=40, help="a site needs at least this many objects to be a class (default 40)")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--quick", action="store_true", help="grouped test + the final model only")
    ap.add_argument("--no-final", action="store_true", help="do not train/save the final model on all data")
    a = ap.parse_args()
    t0 = time.time()
    os.makedirs(a.out, exist_ok=True)
    j, X = load_photos(a.emb, a.gold, a.titles, a.min_site, a.features)
    if a.suggest_era:
        return suggest_era(a, j, X)
    LAB = ["era", "type", "site", "material"]
    j.drop_duplicates("obj").groupby("museum")[LAB].count().to_csv(os.path.join(a.out, "labels_per_museum.csv"))
    print("labelled objects per museum:\n%s" % j.drop_duplicates("obj").groupby("museum")[LAB].count().reindex(MUSEUMS).to_string(), flush=True)

    rows, preds, conf_rows = [], [], []
    final = {}
    for task in a.tasks:
        d = j[j[task].notna()].reset_index(drop=True)
        Xd = X[j[task].notna().values]
        classes = sorted(d[task].unique(), key=(lambda e: ERA_ORDER.index(e)) if task == "era" else None)
        print("\n=== %s: %d classes, %d objects, %d photos" % (task, len(classes), d["obj"].nunique(), len(d)), flush=True)
        protocols = []
        rng = np.random.RandomState(a.seed)
        if not a.quick:
            protocols.append(("random", split_random(d, rng)))
        protocols.append(("grouped", split_grouped(d, rng)))
        if not a.quick:
            for m in MUSEUMS:
                te = (d["museum"] == m).values
                if d.loc[te, "obj"].nunique() >= 100 and d.loc[~te, "obj"].nunique() >= 100:
                    protocols.append(("museum:" + m, (~te, te)))
        for tag, (tr, te) in protocols:
            ts = time.time()
            dtr, dte = d[tr], d[te]
            if task in ("site", "material"):                                # a class the training side has never seen cannot be answered: keep only the others
                known = set(dtr[task])
                keep = dte[task].isin(known).values
                share = dte[~dte["obj"].duplicated()][task].isin(known).mean()
            else:
                keep, share = np.ones(len(dte), bool), 1.0
            if keep.sum() == 0:
                continue
            tr_classes = sorted(dtr[task].unique(), key=(lambda e: ERA_ORDER.index(e)) if task == "era" else None)
            head = Head(a.seed).fit(Xd[tr], dtr[task].values, tr_classes)
            P, Pm, Pk = head.predict_proba(Xd[te][keep])
            dk = dte[keep]
            base = dtr.drop_duplicates("obj")[task].value_counts().index[0]
            for name, PP in (("MLP + kNN", P), ("MLP only", Pm), ("kNN only", Pk)):
                Po, first = to_objects(PP, dk)
                r, pred = score(Po, first, task, tr_classes, base, tag)
                r["head"] = name
                r["share_of_test_objects_answerable"] = share
                rows.append(r)
                if name == "MLP + kNN":
                    print("  %-14s acc %.3f  top3 %.3f  macroF1 %.3f  | majority %.3f | %s  (%.0fs)" % (tag, r["accuracy"], r["top3"], r["macro_f1"],
                          r["majority_baseline"], ", ".join("%s %s" % (m[:3], pct(r["acc_" + m]) or "-") for m in MUSEUMS), time.time() - ts), flush=True)
                    if tag == "grouped":
                        out = pd.DataFrame(dict(obj=first.index, museum=first["museum"].values, object_number=first["object_number"].values,
                                                truth=first[task].values, predicted=np.array(tr_classes)[Po.argmax(1)], confidence=Po.max(1).round(4)))
                        out.to_csv(os.path.join(a.out, "test_predictions_%s_grouped.csv" % task), index=False)
                        out["ok"] = out["truth"] == out["predicted"]
                        out["bin"] = pd.cut(out["confidence"], [0, .3, .4, .5, .6, .7, .8, .9, 1.0001])
                        cb = out.groupby("bin", observed=True).agg(objects=("ok", "size"), accuracy=("ok", "mean")).reset_index()
                        cb.insert(0, "task", task)
                        conf_rows.append(cb)
                    if task == "site" and tag.startswith("museum:"):        # the fair test of 'site': only sites that exist in BOTH museums
                        both = dtr.drop_duplicates("obj")[task].value_counts()
                        oth = d[~tr & ~te].drop_duplicates("obj")
                        sh = set(dk.drop_duplicates("obj")[task].value_counts()[lambda s: s >= 25].index) & set(both[both >= 25].index)
                        sel = first[task].isin(sh).values
                        if sel.sum():
                            pr = np.array(tr_classes)[Po.argmax(1)]
                            rows.append(dict(protocol=tag + " (sites in both sides only)", task=task, head=name, n_objects=int(sel.sum()), accuracy=np.mean(pr[sel] == first[task].values[sel]),
                                             top3=np.mean([yy in np.array(tr_classes)[np.argsort(-p)[:3]] for yy, p in zip(first[task].values[sel], Po[sel])]),
                                             majority_baseline=np.mean(first[task].values[sel] == pd.Series(first[task].values[sel]).value_counts().index[0]),
                                             note="sites: " + ", ".join(sorted(sh))))
        if not a.no_final:
            ts = time.time()
            head = Head(a.seed).fit(Xd, d[task].values, classes)
            final[task] = dict(classes=classes, mlp=head.mlp, pca=head.pca, sd=head.sd, train_rows=d["row"].values, train_labels=head.ytr)
            print("  final model on all %d objects trained (%.0fs)" % (d["obj"].nunique(), time.time() - ts), flush=True)

    # does a photo give away its museum? (the shortcut to watch)
    gfile = os.path.join(a.out, "museum_giveaway.csv")
    if a.add and os.path.exists(gfile):
        acc_m = float(pd.read_csv(gfile)["accuracy"].iloc[0])               # unchanged by the new questions: read the earlier number
    else:
        dd = j.reset_index(drop=True)
        rng = np.random.RandomState(a.seed)
        tr, te = split_grouped(dd, rng)
        pca = PCA(256, random_state=a.seed).fit(X[tr][::3])
        Z = pca.transform(X)
        sdv = Z[tr].std(0) + 1e-9
        lr = LogisticRegression(C=0.1, max_iter=300).fit(Z[tr] / sdv, dd["museum"].values[tr])
        Pm = lr.predict_proba(Z[te] / sdv)
        Po, first = to_objects(Pm, dd[te])
        acc_m = np.mean(np.array(lr.classes_)[Po.argmax(1)] == first["museum"].values)
        pd.DataFrame([dict(test="which museum does a photo come from? (new lots)", accuracy=acc_m, majority=first["museum"].value_counts(normalize=True).iloc[0])]).to_csv(gfile, index=False)
        print("\nthe museum of a photo is guessed right for %.1f%% of objects (always saying '%s' would give %.1f%%)" % (
            100 * acc_m, first["museum"].value_counts().index[0], 100 * first["museum"].value_counts(normalize=True).iloc[0]), flush=True)

    res = pd.DataFrame(rows)
    rfile, cfile, jfile = (os.path.join(a.out, n) for n in ("results.csv", "confidence_table.csv", "image_head_final.joblib"))
    if a.add and os.path.exists(rfile):
        old = pd.read_csv(rfile)
        res = pd.concat([old[~old["task"].isin(a.tasks)], res], ignore_index=True)
    first_cols = ["task", "protocol", "head", "n_objects", "accuracy", "top3", "within_one_era", "macro_f1", "majority_baseline", "share_of_test_objects_answerable"]
    res = res[[c for c in first_cols if c in res.columns] + [c for c in res.columns if c not in first_cols]]
    res.round(4).to_csv(os.path.join(a.out, "results.csv"), index=False)
    if conf_rows:
        cb = pd.concat(conf_rows)
        if a.add and os.path.exists(cfile):
            oc = pd.read_csv(cfile)
            cb = pd.concat([oc[~oc["task"].isin(a.tasks)], cb], ignore_index=True)
        cb.round(4).to_csv(cfile, index=False)
    if final:
        n_rows, ihash = index_hash(a.emb)
        if a.add and os.path.exists(jfile):
            jb = joblib.load(jfile)
            if jb.get("n_rows") != n_rows or jb.get("index_hash") != ihash:
                raise SystemExit("The existing %s was trained on a different list of photos than --emb. Run without --add." % jfile)
            jb["tasks"].update(final)
            jb["version"] = 2
            jb["built_extra"] = time.strftime("%Y-%m-%d %H:%M")
            joblib.dump(jb, jfile, compress=3)
        else:
            joblib.dump(dict(version=2, built=time.strftime("%Y-%m-%d %H:%M"), n_rows=n_rows, index_hash=ihash, embedding={"dino": "dinov2-base cls+mean", "clip": "clip-l14", "both": "dinov2-base cls+mean + clip-l14"}[a.features], features=a.features, recipe="PCA512 -> MLP(1024) averaged with 15-NN (cosine, distance weights)",
                             museums=MUSEUMS, era_order=ERA_ORDER, tasks=final, sklearn=sklearn.__version__), jfile, compress=3)
    write_report(a, res, j, acc_m, time.time() - t0)
    print("\nDone in %.0f s.  Results: %s" % (time.time() - t0, os.path.join(a.out, "image_head_report.md")))
    return 0


def pct(v):
    return "" if v is None or v != v else "%.1f%%" % (100 * v)


def write_report(a, res, j, acc_m, secs):
    L = ["# Photo -> period / kind of object / site / material, trained on the museums", "",
         ("Built %s in %.0f minutes. " % (time.strftime("%Y-%m-%d %H:%M"), secs / 60) if not a.add else "%s was ADDED (%s, %.0f minutes) to an earlier run: the other tasks are from that run. " % (" + ".join(a.tasks), time.strftime("%Y-%m-%d %H:%M"), secs / 60)) +
         "DINOv2-base stays frozen; the head is a small neural net averaged with a 15-nearest-neighbour vote (MLP + kNN).", ""]
    o = j.drop_duplicates("obj")
    L += ["## Data", "", "| museum | objects with photos | photos | period labelled | type labelled | site labelled | material labelled |", "|---|---|---|---|---|---|---|"]
    for m in MUSEUMS:
        s = o[o["museum"] == m]
        L.append("| %s | %d | %d | %d | %d | %d | %d |" % (m, len(s), (j["museum"] == m).sum(), s["era"].notna().sum(), s["type"].notna().sum(), s["site"].notna().sum(),
                                                            s["material"].notna().sum()))
    L += ["", "Only the photos that were downloaded are used: the Louvre list was downloaded to about 85.5%%, and every number below is about that part. "
          "Photos that are the same file for several objects were removed. Labels: period = the museum's year range placed in dim_era ('Undated' left out); "
          "type = keyword rules of this project over the museum's own words (the Louvre's English words are the project's glossary, not the museum's); "
          "site = English Wikidata label, sites with at least %d objects only; "
          "material = keyword rules over the 'medium' words, Met + Cleveland only (the Louvre table has no material), classes with at least %d objects." % (a.min_site, MIN_MATERIAL), ""]
    names = {"era": "Period (13 classes)", "type": "Kind of object (about 28 classes)", "site": "Excavation site", "material": "Material (Met + Cleveland only)"}
    for task in [t for t in ("era", "type", "site", "material") if t in set(res["task"])]:
        r = res[(res["task"] == task) & (res["head"] == "MLP + kNN")]
        if r.empty:
            continue
        L += ["## %s" % names[task], "", "| test | objects | right answer | right answer is in the first 3 | %s macro-F1 | always answering the most common class | Met | Cleveland | Louvre |" %
              ("within one period |" if task == "era" else ""), "|---|---|---|---|%s---|---|---|---|---|" % ("---|" if task == "era" else "")]
        for _, x in r.iterrows():
            L.append("| %s | %d | **%s** | %s | %s%s | %s | %s | %s | %s |" % (x["protocol"], x["n_objects"], pct(x["accuracy"]), pct(x["top3"]),
                     (pct(x.get("within_one_era")) + " | ") if task == "era" else "", pct(x.get("macro_f1")), pct(x["majority_baseline"]),
                     pct(x.get("acc_met")), pct(x.get("acc_cleveland")), pct(x.get("acc_louvre"))))
        L.append("")
        notes = r[r["note"].notna()] if "note" in r.columns else r.iloc[0:0]
        for _, x in notes.iterrows():
            L.append("* %s: %s" % (x["protocol"], x["note"]))
        L += ["", "Net alone, vote alone, and both averaged (grouped test):", "", "| head | right answer | first 3 |", "|---|---|---|"]
        for _, x in res[(res["task"] == task) & (res["protocol"] == "grouped")].iterrows():
            L.append("| %s | %s | %s |" % (x["head"], pct(x["accuracy"]), pct(x["top3"])))
        L.append("")
    L += ["## How to read this", "",
          "* **random**: objects held out at random. Optimistic: other objects of the same find are on the training side.",
          "* **grouped**: whole acquisition lots / inventory series held out (Met year.lot, Cleveland year, Louvre inventory number // 100). The number to quote.",
          "* **museum:X**: trained on the other two museums, tested on X. The strictest test; it also shows what a NEW museum would score.",
          "* The 'most common class' column is what a model scores with no photo at all. A result is only worth something above it.",
          "* For **site**, a test object whose site the training side has never seen cannot be answered; those are left out (the share kept is in results.csv). "
          "The fair test of site is the line 'sites in both sides only': sites that have at least 25 objects in both museums.",
          "* A photo gives away its museum (right for %.1f%% of objects, new lots). So a high accuracy inside one mixed test can be partly 'recognise the museum'. "
          "Compare the grouped number with the museum:X numbers: if they are far apart, that is the shortcut." % (100 * acc_m),
          "* The settings of the head were chosen once on a grouped split of the period task with another random seed; the numbers here use a different split. "
          "Treat the first decimal as noise.", "",
          "Files: results.csv (every number), test_predictions_<task>_grouped.csv (every test object: truth, answer, confidence), confidence_table.csv (accuracy by confidence), "
          "labels_per_museum.csv, museum_giveaway.csv, image_head_final.joblib (the head trained on all objects, for the Viewer).", ""]
    with open(os.path.join(a.out, "image_head_report.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L))


if __name__ == "__main__":
    sys.exit(main())
