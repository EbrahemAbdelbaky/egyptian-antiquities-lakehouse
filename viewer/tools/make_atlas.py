"""Make data/atlas.npz: a 2-D map of all objects (t-SNE of the fingerprints).  Run from the viewer folder:
   python tools/make_atlas.py --root D:\data\bronze --flat <gold_flat_artifact.csv> --out D:\gold_app\image_model_output
Needs scikit-learn.  The viewer works without this file (it then draws a simpler PCA map)."""
import argparse, os, sys, time, types
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import Viewer as V
ap = argparse.ArgumentParser()
ap.add_argument("--root", default=r"D:\data\bronze"); ap.add_argument("--emb", default=""); ap.add_argument("--flat", required=True)
ap.add_argument("--out", default=r"D:\gold_app\image_model_output"); ap.add_argument("--dest", default="")
a = ap.parse_args(); a.mock = True
e = V.Engine(a)
from sklearn.decomposition import PCA
from sklearn.manifold import TSNE
t0 = time.time()
X = PCA(n_components=50, random_state=0).fit_transform(e.O)
Y = TSNE(n_components=2, perplexity=35, init="pca", learning_rate="auto", random_state=0, n_jobs=-1, max_iter=900).fit_transform(X)
Y = (Y - Y.mean(0)) / Y.std(0)
dest = a.dest or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "atlas.npz")
os.makedirs(os.path.dirname(dest), exist_ok=True)
np.savez_compressed(dest, keys=np.array([str(k) for k in e.keys]), xy=Y.astype(np.float32))
print("atlas saved:", dest, Y.shape, "%.0f s" % (time.time() - t0))
