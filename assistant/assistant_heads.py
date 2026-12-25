"""
assistant_heads.py  -  ONE file for the assistant's trained "heads" (Egyptian check + era / type / site / material).

The Gemma vision tower gives every photo a 256-number cleaned fingerprint (gemma_index_clean_post_whitened.npz).
A head is a small trained reader of that fingerprint.  Steps (run in this order, or just 'all'):

  prepare        label every collection photo (era, type, site, material) from gold_flat_artifact.csv      -> labels.csv
  train-predict  four heads (MLP + 15-nearest-neighbour vote); honest grouped test; final heads            -> heads_predict.joblib, results_predict.csv, confidence_table.csv
  train-gate     "is it Egyptian?" check: 8 MLPs on the cultures + a 3-signal logistic fusion (head, Gemma's one-word
                 culture answer, closeness to the collection) + the balanced cut-off, all chosen on web half 0 only    -> gate_head.joblib
  evaluate       the Egyptian check on web half 1 (never used for training or for the cut-off)            -> results_gate.csv, report.md
  all            the four steps above

The Viewer / gemma_analyze.py import this file:   from assistant_heads import Heads;  h = Heads.load(out_dir);  h.analyze(fp256)

Folder: assistant_heads_out/ (next to this file by default).  Needs: numpy pandas scikit-learn joblib.
"""
import argparse, hashlib, os, re, sys, time, warnings
import numpy as np
import pandas as pd
import joblib
from sklearn.decomposition import PCA
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedKFold
from sklearn.neural_network import MLPClassifier
warnings.filterwarnings("ignore")
HERE = os.path.dirname(os.path.abspath(__file__))
FIELDS = ["era", "type", "site", "material"]
NOT_SURE_ACC = 0.70      # a field answer is shown only when its confidence is one where the grouped test was right at least this often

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
    ("semi-precious stone",         r"carnelian|amethyst|lapis|turquoise|jasper|agate|garnet|feldspar|felspar|beryl|quartz\b|rock crystal|haematite|hematite|obsidian|chalcedony|onyx|malachite|amazonite|peridot"),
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



# =====================================================================================================  helpers
def l2(a):
    a = np.asarray(a, np.float32)
    return a / np.maximum(np.linalg.norm(a, axis=1, keepdims=True), 1e-12)


def wilson(k, n):
    from math import sqrt
    p = k / n; d = 1 + 1.96 ** 2 / n; c = (p + 1.96 ** 2 / (2 * n)) / d
    w = 1.96 * sqrt(p * (1 - p) / n + 1.96 ** 2 / (4 * n * n)) / d
    return 100 * (c - w), 100 * (c + w)


def knn_proba(Xtr, ytr, Xq, n_class, k=15, chunk=1000):
    Y = np.eye(n_class, dtype=np.float32)[ytr]
    out = np.zeros((len(Xq), n_class), np.float32)
    for s in range(0, len(Xq), chunk):
        S = Xq[s:s + chunk] @ Xtr.T
        part = np.argpartition(-S, k, axis=1)[:, :k]
        sim = np.take_along_axis(S, part, axis=1)
        w = 1.0 / np.maximum(1.0 - sim, 1e-3)
        out[s:s + chunk] = (w[:, :, None] * Y[part]).sum(1)
    return out / np.maximum(out.sum(1, keepdims=True), 1e-9)


class FieldHead:
    """MLP(1024) on the 256-number fingerprint, averaged with a 15-nearest-neighbour vote"""
    def __init__(self, seed=1):
        self.seed = seed

    def fit(self, X, y, classes):
        self.classes = list(classes)
        yi = np.array([self.classes.index(v) for v in y])
        self.sd = X.std(0) + 1e-9
        self.mlp = MLPClassifier((1024,), alpha=1e-2, early_stopping=True, max_iter=80, random_state=self.seed).fit(X / self.sd, yi)
        self.Xtr, self.ytr = X, yi
        return self

    def proba(self, X):
        C = len(self.classes)
        Pm = np.zeros((len(X), C), np.float32)
        Pm[:, self.mlp.classes_] = self.mlp.predict_proba(X / self.sd)
        return (Pm + knn_proba(self.Xtr, self.ytr, X, C)) / 2


def paths(a):
    o = a.out
    return {k: os.path.join(o, v) for k, v in dict(labels="labels.csv", pred="heads_predict.joblib", gate="gate_head.joblib",
            rp="results_predict.csv", ct="confidence_table.csv", rg="results_gate.csv", rep="report.md").items()}


def load_fp(a):
    z = np.load(a.index, allow_pickle=True)
    return l2(z["V"]), z["cid"].astype(str)


# =====================================================================================================  1. prepare
def cmd_prepare(a):
    os.makedirs(a.out, exist_ok=True)
    V, cid = load_fp(a)
    g = pd.read_csv(a.gold, encoding="utf-8-sig", dtype=str)
    g["museum"] = g["museum_name"].str.lower()
    g["text"] = g["object_type"].fillna("")
    if a.titles and os.path.exists(a.titles):
        tr = pd.read_csv(a.titles, encoding="utf-8-sig", dtype=str).drop_duplicates("title_fr").set_index("title_fr")["title_en"]
        lou = g["museum"] == "louvre"
        g.loc[lou, "text"] = g.loc[lou, "text"] + " | " + g.loc[lou, "text"].map(tr).fillna("")
    g["type"] = [coarse_type(m, t, c) for m, t, c in zip(g["museum"], g["text"], g["classification"].fillna(""))]
    g["type"] = g["type"].where(g["type"] != "other")
    g["era"] = g["era_name"].where(g["era_name"].isin(ERA_ORDER))
    g["site"] = g["site_wikidata_label"]
    med = g["medium"].fillna("") if "medium" in g.columns else pd.Series("", index=g.index)
    g["material"] = [coarse_material(m) if mu != "louvre" else None for m, mu in zip(med, g["museum"])]
    g["material"] = g["material"].where(g["material"] != "other")
    g["grp"] = [series_group(m, n) for m, n in zip(g["museum"], g["object_number"])]
    ix = pd.DataFrame({"row": np.arange(len(cid)), "cid": cid})
    ix["museum"] = ix["cid"].str.split(":").str[0]; ix["object_key"] = ix["cid"].str.split(":").str[1]
    j = ix.merge(g[["museum", "source_key", "era", "type", "site", "material", "grp", "object_number"]],
                 left_on=["museum", "object_key"], right_on=["museum", "source_key"], how="inner").drop(columns="source_key")
    j["obj"] = j["museum"] + "|" + j["object_key"]
    for f, mn in (("site", a.min_site), ("material", 40)):
        cnt = j.drop_duplicates("obj").groupby(f).size()
        j.loc[~j[f].isin(cnt[cnt >= mn].index), f] = np.nan
    j.to_csv(paths(a)["labels"], index=False)
    print("labels.csv: %d photos, %d objects" % (len(j), j["obj"].nunique()))
    print(j.drop_duplicates("obj").groupby("museum")[FIELDS].count().to_string())


def split_grouped(d, seed, frac=0.2):
    rng = np.random.RandomState(seed)
    groups = d["grp"].unique(); rng.shuffle(groups)
    per = d.drop_duplicates("obj").groupby("grp").size()
    te, tot = set(), 0
    for g_ in groups:
        if tot >= frac * per.sum(): break
        te.add(g_); tot += per[g_]
    m = d["grp"].isin(te).values
    return ~m, m


def to_objects(P, d):
    df = pd.DataFrame(P); df["obj"] = d["obj"].values
    Po = df.groupby("obj", sort=False).mean()
    first = d.drop_duplicates("obj").set_index("obj").loc[Po.index]
    return Po.values, first


# =====================================================================================================  2. train-predict
def cmd_train_predict(a):
    V, _ = load_fp(a)
    j = pd.read_csv(paths(a)["labels"], dtype={"object_key": str})
    rows, conf, final = [], [], {}
    for task in FIELDS:
        m = j[task].notna().values
        d = j[m].reset_index(drop=True); X = V[d["row"].values]
        classes = sorted(d[task].unique(), key=(lambda e: ERA_ORDER.index(e)) if task == "era" else None)
        accs = []
        for seed in range(1, a.seeds + 1):
            tr, te = split_grouped(d, seed)
            known = set(d[task][tr]); keep = d[task].isin(known).values & te
            cl = [c for c in classes if c in known]
            h = FieldHead(seed).fit(X[tr], d[task].values[tr], cl)
            Po, first = to_objects(h.proba(X[keep]), d[keep])
            pred = np.array(cl)[Po.argmax(1)]; ok = pred == first[task].values
            accs.append(ok.mean())
            top3 = np.mean([y in np.array(cl)[np.argsort(-p)[:3]] for y, p in zip(first[task].values, Po)])
            rows.append(dict(task=task, seed=seed, n_objects=len(ok), accuracy=ok.mean(), top3=top3,
                             majority_baseline=np.mean(first[task].values == d[task][tr].value_counts().index[0])))
            if seed == 1:
                c = pd.DataFrame(dict(conf=Po.max(1), ok=ok)); conf.append(c.assign(task=task))
            print("%-9s seed %d  accuracy %.3f  top3 %.3f  (%d test objects)" % (task, seed, ok.mean(), top3, len(ok)), flush=True)
        h = FieldHead(1).fit(X, d[task].values, classes)
        final[task] = h
    cf = pd.concat(conf)
    thr = {}
    for task in FIELDS:
        c = cf[cf.task == task].sort_values("conf")
        t_ = 1.0
        for cut in np.arange(0.2, 0.96, 0.02):
            s = c[c.conf >= cut]
            if len(s) >= 100 and s.ok.mean() >= NOT_SURE_ACC: t_ = float(cut); break
        thr[task] = t_
    ct = []
    for task in FIELDS:
        c = cf[cf.task == task]
        c = c.assign(bin=pd.cut(c.conf, [0, .3, .4, .5, .6, .7, .8, .9, 1.0001]))
        ct.append(c.groupby("bin", observed=True).agg(objects=("ok", "size"), accuracy=("ok", "mean")).reset_index().assign(task=task))
    pd.concat(ct).round(4).to_csv(paths(a)["ct"], index=False)
    pd.DataFrame(rows).round(4).to_csv(paths(a)["rp"], index=False)
    joblib.dump(dict(heads=final, not_sure_below=thr, era_order=ERA_ORDER, version=1), paths(a)["pred"], compress=3)
    print("not-sure thresholds:", thr)


# =====================================================================================================  3. train-gate
def gate_data(a):
    V, _ = load_fp(a)
    g = np.load(a.gate_emb, allow_pickle=True)
    P = [str(p) for p in g["paths"]]; F = l2(g["fp"])
    web = np.array(["\\web\\" in p or "/web/" in p for p in P])
    isE = np.array(["web_egypt" in p for p in P]).astype(int)
    half = np.array([int(hashlib.md5(re.split(r"[\\/]", p)[-1].encode()).hexdigest()[:8], 16) % 2 for p in P])
    pos = np.random.RandomState(0).choice(len(V), 4000, replace=False)
    return V[pos], F, P, web, isE, half


REJECT_WEIGHT = 0.6      # the balanced cut-off: rejecting a non-Egyptian photo counts 0.6, accepting an Egyptian one 0.4 (a non-Egyptian photo called Egyptian is the more visible failure)


def _best_cut(s, y):
    best = (-1, 0)
    for t in np.quantile(s, np.linspace(.02, .98, 97)):
        v = (1 - REJECT_WEIGHT) * (s[y == 1] >= t).mean() + REJECT_WEIGHT * (s[y == 0] < t).mean()
        if v > best[0]: best = (v, t)
    return float(best[1])


def balanced_cut(s, y, n_boot=60):
    """cut-off = the median of the best cut-offs over bootstrap resamples: the same on every run, not at the mercy of a few photos"""
    rng = np.random.RandomState(0); n = len(s); cuts = []
    for _ in range(n_boot):
        i = rng.randint(0, n, n)
        if y[i].min() == y[i].max(): continue
        cuts.append(_best_cut(s[i], y[i]))
    return float(np.median(cuts))


def word_flags(a, P):
    """1.0 where Gemma's culture question answered 'Egyptian' for the photo, 0.0 otherwise (or when there is no answer)"""
    if not os.path.exists(a.answers):
        return None, None
    t = pd.read_csv(a.answers, encoding="utf-8-sig")
    t = t[t["prompt"] == "culture"]
    ans = dict(zip(t["local_path"], t["text"].astype(str).str.strip()))
    has = np.array([p in ans for p in P])
    said = np.array([ans.get(p, "").lower().startswith("egypt") for p in P]).astype(float)
    return said, has


def culture_of(group):
    """the culture of a gate-photo folder name: the head learns the cultures themselves, not only 'Egyptian or not'"""
    g = group.lower()
    if "egypt" in g: return "egypt"
    if "near_east" in g or "islamic" in g: return "neareast"
    if "greek" in g: return "greek"
    if "roman" in g: return "roman"
    if "etrus" in g: return "etruscan"
    return "other"


def gate_score(gh, X):
    """probability that the photo is Egyptian: the mean over the trained MLPs of the 'egypt' class"""
    out = []
    for m in gh["mlps"]:
        out.append(m.predict_proba(X)[:, list(m.classes_).index("egypt")])
    return np.mean(out, 0)


def mlp_gate(seed=0): return MLPClassifier((256,), alpha=1e-2, early_stopping=True, max_iter=100, random_state=seed)


def cmd_train_gate(a):
    Xp, F, P, web, y, half = gate_data(a)
    cul = np.array([culture_of(re.split(r"[\\/]", p)[-2]) for p in P])
    idx0 = np.where(web & (half == 0))[0]
    base_X = np.vstack([Xp, F[~web]]); base_y = np.r_[["egypt"] * len(Xp), cul[~web]]
    SEEDS = tuple(a.seed * 100 + s for s in range(8))             # 8 MLPs averaged
    def fit(ids):
        X = np.vstack([base_X, F[ids]]); Y = np.r_[base_y, cul[ids]]
        return dict(mlps=[mlp_gate(s).fit(X, Y) for s in SEEDS])
    oof = np.zeros(len(F))
    for tr, te in StratifiedKFold(5, shuffle=True, random_state=a.seed).split(idx0, y[idx0]):
        oof[idx0[te]] = gate_score(fit(idx0[tr]), F[idx0[te]])
    cut = balanced_cut(oof[idx0], y[idx0])
    gh = fit(idx0)
    # final check = a small logistic model on three signals: the head (out-of-fold on half 0), Gemma's one-word culture answer, and the closeness of the photo to the collection.
    # Fitted and cut off on the web half-0 photos Gemma was asked about; half 1 is never touched.
    V, _ = load_fp(a)
    close = np.concatenate([(F[i:i + 500] @ V.T).max(1) for i in range(0, len(F), 500)])
    said, has = word_flags(a, P)
    sel = idx0[has[idx0]] if has is not None else idx0[:0]
    fuse = {}
    from sklearn.linear_model import LogisticRegression
    from sklearn.model_selection import cross_val_predict
    if said is not None and len(sel) >= 300:
        lg = lambda p: np.log(np.clip(p, 1e-4, 1 - 1e-4) / (1 - np.clip(p, 1e-4, 1 - 1e-4)))
        for name, cols in (("hwc", lambda i: np.column_stack([lg(oof[i]), said[i], close[i]])), ("hc", lambda i: np.column_stack([lg(oof[i]), close[i]]))):
            Xs = cols(sel); lr = LogisticRegression(C=1.0, class_weight="balanced", max_iter=1000)
            ps = cross_val_predict(lr, Xs, y[sel], cv=StratifiedKFold(5, shuffle=True, random_state=1), method="decision_function")
            c = balanced_cut(ps, y[sel]); lr.fit(Xs, y[sel])
            fuse[name] = dict(coef=lr.coef_[0].tolist(), intercept=float(lr.intercept_[0]), cutoff=c)
            print("final check '%s' (%s): coefficients %s, cut-off %.3f, fitted on %d web half-0 photos" % (name, "head + Gemma word + closeness" if name == "hwc" else "head + closeness, used when the model server is off",
                  np.round(lr.coef_[0], 2), c, len(sel)))
    else:
        print("no culture answers found at %s: the head is used alone" % a.answers)
    joblib.dump(dict(mlps=gh["mlps"], cutoff=cut, fusion=fuse, close_all=None, version=4, classes=sorted(set(cul)),
                     trained_on="4000 collection photos + non-web negatives + web half 0; 8 MLPs on the cultures, averaged"), paths(a)["gate"], compress=3)
    print("gate head saved (8 MLPs), cut-off %.3f (chosen on web half 0 only)" % cut)


# =====================================================================================================  4. evaluate
def cmd_evaluate(a):
    Xp, F, P, web, y, half = gate_data(a)
    gh = joblib.load(paths(a)["gate"])
    s = gate_score(gh, F); t1 = web & (half == 1)
    ok = s >= gh["cutoff"]
    ta, n1 = ok[t1 & (y == 1)].sum(), (t1 & (y == 1)).sum()
    tr, n0 = (~ok)[t1 & (y == 0)].sum(), (t1 & (y == 0)).sum()
    r = dict(test="Egyptian check, web half 1", n_egyptian=n1, n_other=n0, accept_egyptian=100 * ta / n1, accept_ci_lo=wilson(ta, n1)[0], accept_ci_hi=wilson(ta, n1)[1],
             reject_other=100 * tr / n0, reject_ci_lo=wilson(tr, n0)[0], reject_ci_hi=wilson(tr, n0)[1], auroc=roc_auc_score(y[t1], s[t1]))
    rows_ = [r]
    said, has = word_flags(a, P)
    V, _ = load_fp(a)
    close = np.concatenate([(F[i:i + 500] @ V.T).max(1) for i in range(0, len(F), 500)])
    fz = gh.get("fusion") or {}
    okf = ok
    if "hwc" in fz and said is not None and has[t1].all():
        lg = lambda p: np.log(np.clip(p, 1e-4, 1 - 1e-4) / (1 - np.clip(p, 1e-4, 1 - 1e-4)))
        f = np.column_stack([lg(s), said, close]) @ np.array(fz["hwc"]["coef"]) + fz["hwc"]["intercept"]
        def row_(name, okx):
            ta2, tr2 = okx[t1 & (y == 1)].sum(), (~okx)[t1 & (y == 0)].sum()
            return dict(test=name, n_egyptian=n1, n_other=n0, accept_egyptian=100 * ta2 / n1, accept_ci_lo=wilson(ta2, n1)[0], accept_ci_hi=wilson(ta2, n1)[1],
                        reject_other=100 * tr2 / n0, reject_ci_lo=wilson(tr2, n0)[0], reject_ci_hi=wilson(tr2, n0)[1], auroc=roc_auc_score(y[t1], f[t1]))
        okf = f >= fz["hwc"]["cutoff"]
        rows_.append(row_("FINAL: balanced cut-off (head + Gemma word + closeness)", okf))
    pd.DataFrame(rows_).round(3).to_csv(paths(a)["rg"], index=False)
    lines = ["# Assistant heads - results", "", "## Egyptian check (web half 1: %d Egyptian, %d other; cut-off chosen on half 0)" % (n1, n0),
             "accepts Egyptian %.1f%% [%.1f-%.1f]   rejects other %.1f%% [%.1f-%.1f]   AUROC %.3f" % (r["accept_egyptian"], r["accept_ci_lo"], r["accept_ci_hi"],
             r["reject_other"], r["reject_ci_lo"], r["reject_ci_hi"], r["auroc"]), ""]
    if len(rows_) > 1:
        q2 = rows_[1]
        lines += ["FINAL check, balanced cut-off (head + Gemma word + closeness): accepts Egyptian %.1f%% [%.1f-%.1f]   rejects other %.1f%% [%.1f-%.1f]   AUROC %.3f" % (q2["accept_egyptian"], q2["accept_ci_lo"], q2["accept_ci_hi"], q2["reject_other"], q2["reject_ci_lo"], q2["reject_ci_hi"], q2["auroc"]), ""]
    gp = np.array([re.split(r"[\\/]", p)[-2] for p in P])
    okc = okf
    lines += ["## Per kind of photo (web half 1): share judged right, head alone / final check"]
    for g_ in sorted(set(gp[t1])):
        mm = t1 & (gp == g_)
        lines.append("%-30s n=%3d   %.1f%% / %.1f%%" % (g_, mm.sum(), 100 * ((ok == (y == 1))[mm]).mean(), 100 * ((okc == (y == 1))[mm]).mean()))
    lines.append("")
    if os.path.exists(paths(a)["rp"]):
        rp = pd.read_csv(paths(a)["rp"]).groupby("task").agg(accuracy=("accuracy", "mean"), sd=("accuracy", "std"), top3=("top3", "mean"), baseline=("majority_baseline", "mean"), n=("n_objects", "mean"))
        lines += ["## Prediction (grouped test, mean of seeds)", rp.round(3).to_string(), ""]
    open(paths(a)["rep"], "w", encoding="utf-8").write("\n".join(lines))
    print("\n".join(lines))


# =====================================================================================================  the class the Viewer uses
class Heads:
    """h = Heads.load(folder);  h.analyze(fp256)  ->  {'egyptian': bool, 'egypt_score': float, 'fields': {field: {'answer','confidence','top3','sure'}}}"""
    @classmethod
    def load(cls, folder=None):
        folder = folder or os.path.join(HERE, "assistant_heads_out")
        self = cls()
        import __main__                      # the heads were pickled while this file ran as a script: let joblib find the class again
        if not hasattr(__main__, "FieldHead"):
            __main__.FieldHead = FieldHead
        self.p = joblib.load(os.path.join(folder, "heads_predict.joblib"))
        self.g = joblib.load(os.path.join(folder, "gate_head.joblib"))
        self.table = {}                       # field -> [(low, high, accuracy)] : how often answers this sure were right on lots never seen
        cp = os.path.join(folder, "confidence_table.csv")
        if os.path.exists(cp):
            for r in pd.read_csv(cp).itertuples():
                lo, hi = [float(x) for x in re.findall(r"[\d.]+", r.bin)[:2]]
                self.table.setdefault(r.task, []).append((lo, hi, float(r.accuracy)))
        return self

    def measured(self, field, conf):
        for lo, hi, acc in self.table.get(field, []):
            if lo < conf <= hi:
                return acc
        return None

    def egyptian(self, fp, word=None, closeness=None):
        """word: True / False = Gemma's one-word culture answer is / is not 'Egyptian' (None = not asked);
           closeness: the best similarity of the photo to any collection photo (None = unknown).  With a closeness the final check is used, else the head alone."""
        s = float(gate_score(self.g, l2(np.atleast_2d(fp)))[0])
        fz = self.g.get("fusion") or {}
        if closeness is not None and fz:
            h_ = float(np.log(np.clip(s, 1e-4, 1 - 1e-4) / (1 - np.clip(s, 1e-4, 1 - 1e-4))))
            m = fz["hwc"] if (word is not None and "hwc" in fz) else fz.get("hc")
            if m:
                x = [h_] + ([1.0 if word else 0.0] if (word is not None and "hwc" in fz) else []) + [float(closeness)]
                f = float(np.dot(m["coef"], x) + m["intercept"])
                self.last = dict(head=s, word=word, closeness=float(closeness), score=f, cutoff=m["cutoff"])
                return f >= m["cutoff"], f
        self.last = dict(head=s, word=word, closeness=closeness, score=s, cutoff=self.g["cutoff"])
        return s >= self.g["cutoff"], s

    def predict(self, fp):
        x = l2(np.atleast_2d(fp)); out = {}
        for f, h in self.p["heads"].items():
            pr = h.proba(x)[0]; o = np.argsort(-pr)[:3]
            out[f] = dict(answer=h.classes[o[0]], confidence=float(pr[o[0]]), top3=[(h.classes[i], float(pr[i])) for i in o],
                          sure=bool(pr[o[0]] >= self.p["not_sure_below"][f]), measured_accuracy=self.measured(f, float(pr[o[0]])))
        return out

    def analyze(self, fp):
        e, s = self.egyptian(fp)
        return dict(egyptian=e, egypt_score=s, fields=self.predict(fp) if e else {})


# =====================================================================================================  main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["prepare", "train-predict", "train-gate", "evaluate", "all"])
    ap.add_argument("--index", default=r"D:\data\gemma_index\gemma_index_clean_post_whitened.npz")
    ap.add_argument("--gold", default=r"D:\FINAL_DELIVERY_2\05 Flatten Gold Dataset\gold_flat_artifact.csv")
    ap.add_argument("--titles", default=r"D:\gold_app\viewer\data\louvre_title_full_en.csv")
    ap.add_argument("--gate-emb", dest="gate_emb", default=r"D:\data\gemma_index\gate_embeddings.npz")
    ap.add_argument("--answers", default=r"D:\data\gemma_index\gate_prompts_answers.csv", help="Gemma's one-word culture answers for the web photos (used to fuse the word with the head)")
    ap.add_argument("--out", default=os.path.join(HERE, "assistant_heads_out"))
    ap.add_argument("--min-site", type=int, default=40)
    ap.add_argument("--seeds", type=int, default=3)
    ap.add_argument("--seed", type=int, default=0, help="changes the random start of the gate head (to measure how stable the result is)")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    steps = ["prepare", "train-predict", "train-gate", "evaluate"] if a.step == "all" else [a.step]
    fn = dict(prepare=cmd_prepare, **{"train-predict": cmd_train_predict, "train-gate": cmd_train_gate}, evaluate=cmd_evaluate)
    for s in steps:
        t = time.time(); print("\n=== %s" % s, flush=True); fn[s](a); print("(%.0f s)" % (time.time() - t))


if __name__ == "__main__":
    main()
