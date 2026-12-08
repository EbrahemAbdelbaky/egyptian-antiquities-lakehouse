"""Builds static/index.html from tools/index.template.html by inlining the SVG sprite made by make_art.py."""
import os, subprocess, sys
here = os.path.dirname(os.path.abspath(__file__))
subprocess.check_call([sys.executable, os.path.join(here, "make_art.py")])
tpl = open(os.path.join(here, "index.template.html"), encoding="utf-8").read()
sprite = open(os.path.join(here, "sprite.svg.txt"), encoding="utf-8").read()
open(os.path.join(here, "..", "static", "index.html"), "w", encoding="utf-8").write(tpl.replace("<!--SPRITE-->", sprite))
print("index.html built")
