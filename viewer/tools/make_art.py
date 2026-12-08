"""Generates the hand-drawn Egyptian motifs as SVG (no font dependency, works offline)."""
import math, os
OUT = os.path.join(os.path.dirname(__file__), "..", "static")
GOLD, GOLD_L, GOLD_D = "#E3B94C", "#F6DC85", "#9C7218"
TURQ, TURQ_D = "#2CC2B2", "#118279"
LAP, LAP_L, LAP_D = "#1F4FA8", "#3A72D6", "#1d1109"
CARN, CARN_D = "#D5553F", "#8E2A1C"
IVORY = "#F5EEDB"

def feather(x, y, L, w, ang, fill, stroke=LAP_D):
    # a rounded feather hanging from (x,y), rotated by ang degrees (0 = straight down)
    return ('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="%.1f" fill="%s" stroke="%s" stroke-width="0.9" transform="rotate(%.1f %.1f %.1f)"/>'
            % (x - w / 2, y, w, L, w / 2.2, fill, stroke, ang, x, y))

def wing(side):
    s = side
    parts = []
    x0, y0, x1, y1 = 200 + s * 34, 54, 200 + s * 196, 30            # upper edge: from the disc to the raised tip
    def edge(t):
        return (x0 + (x1 - x0) * t, y0 + (y1 - y0) * t - 9 * math.sin(math.pi * t))
    # tier 3 (long flight feathers) drawn first so shorter rows overlap their roots
    n3 = 15
    for i in range(n3):
        t = i / (n3 - 1); x, y = edge(t * 0.98 + 0.01)
        L = 44 + 30 * t; col = [GOLD, LAP_L, GOLD, TURQ][i % 4] if i % 2 == 0 else [CARN, LAP, CARN][i % 3]
        parts.append(feather(x, y + 8, L, 11, s * (6 + 18 * t), col))
    n2 = 17
    for i in range(n2):
        t = i / (n2 - 1); x, y = edge(t * 0.98 + 0.01)
        L = 22 + 14 * t; col = [TURQ, GOLD, LAP_L][i % 3]
        parts.append(feather(x, y + 5, L, 9.5, s * (4 + 14 * t), col))
    n1 = 19
    for i in range(n1):
        t = i / (n1 - 1); x, y = edge(t * 0.98 + 0.01)
        parts.append(feather(x, y + 1, 15, 8.5, s * (2 + 10 * t), [LAP_L, TURQ_D][i % 2]))
    pts = " ".join("%.1f,%.1f" % edge(k / 30) for k in range(31))
    parts.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="3" stroke-linecap="round"/>' % (pts, GOLD_L))
    return "".join(parts)

def uraeus(s):
    x = 200 + s * 40
    return ('<path d="M%.1f 108 C%.1f 94 %.1f 84 %.1f 70" fill="none" stroke="%s" stroke-width="6" stroke-linecap="round"/>' % (x, x + s * 9, x - s * 7, x, GOLD)
            + '<ellipse cx="%.1f" cy="63" rx="7.5" ry="10" fill="%s" stroke="%s" stroke-width="1.6"/>' % (x, TURQ, GOLD)
            + '<circle cx="%.1f" cy="55" r="4.2" fill="%s" stroke="%s" stroke-width="1"/>' % (x, CARN, GOLD_L))

def behdet():
    return ('<symbol id="behdet" viewBox="0 0 400 118">' + wing(-1) + wing(1) + uraeus(-1) + uraeus(1)
            + '<circle cx="200" cy="52" r="30" fill="%s" stroke="%s" stroke-width="2.4"/>' % (GOLD, GOLD_D)
            + '<circle cx="200" cy="52" r="21" fill="%s" stroke="%s" stroke-width="1.6"/>' % (CARN, CARN_D)
            + '<circle cx="193" cy="45" r="6" fill="#F08A74" opacity=".7"/>'
            + '<path d="M170 76 Q200 94 230 76" fill="none" stroke="%s" stroke-width="3" stroke-linecap="round"/>' % GOLD
            + '</symbol>')

def wedjat():
    return ('<symbol id="wedjat" viewBox="0 0 130 100">'
            '<path d="M8 30 Q50 -2 108 24" fill="none" stroke="currentColor" stroke-width="8" stroke-linecap="round"/>'
            '<path d="M12 50 Q48 22 104 44 Q62 68 12 50 Z" fill="none" stroke="currentColor" stroke-width="5" stroke-linejoin="round"/>'
            '<circle cx="58" cy="46" r="13" fill="currentColor"/><circle cx="58" cy="46" r="5" fill="#1D1109"/>'
            '<path d="M104 44 L122 40" stroke="currentColor" stroke-width="5" stroke-linecap="round"/>'
            '<path d="M40 62 L40 84" stroke="currentColor" stroke-width="6" stroke-linecap="round"/>'
            '<path d="M70 62 Q92 70 86 86 Q78 96 66 88 Q60 82 66 76" fill="none" stroke="currentColor" stroke-width="5" stroke-linecap="round"/>'
            '</symbol>')

def ankh():
    return ('<symbol id="ankh" viewBox="0 0 24 38"><ellipse cx="12" cy="10" rx="6.2" ry="8.2" fill="none" stroke="currentColor" stroke-width="3.2"/>'
            '<path d="M2.5 21 H21.5 M12 19 V37" stroke="currentColor" stroke-width="3.4" stroke-linecap="round" fill="none"/></symbol>')

def feather_sym():
    return ('<symbol id="feather" viewBox="0 0 20 52"><path d="M10 1 C19 12 18 30 10 42 C2 30 1 12 10 1Z" fill="%s" stroke="%s" stroke-width="1.2"/>' % (GOLD, GOLD_D)
            + '<path d="M10 4 V50" stroke="%s" stroke-width="1.8" stroke-linecap="round"/>' % GOLD_D
            + ''.join('<path d="M10 %d L%d %d M10 %d L%d %d" stroke="%s" stroke-width=".9"/>' % (y, 10 - w, y - 5, y, 10 + w, y - 5, GOLD_D)
                      for y, w in ((14, 5), (21, 7), (28, 7), (35, 5))) + '</symbol>')

def cubit():
    ticks = "".join('<path d="M%d 8 V%d" stroke="currentColor" stroke-width="2"/>' % (6 + i * 9, 20 if i % 4 == 0 else 15) for i in range(11))
    return ('<symbol id="cubit" viewBox="0 0 108 30"><rect x="2" y="6" width="104" height="22" rx="2" fill="none" stroke="currentColor" stroke-width="3"/>' + ticks + '</symbol>')

def scarab():
    return ('<symbol id="scarab" viewBox="0 0 64 56"><ellipse cx="32" cy="32" rx="17" ry="20" fill="currentColor"/>'
            '<path d="M32 12 V52 M17 30 H47" stroke="#1D1109" stroke-width="2"/>'
            '<circle cx="32" cy="10" r="7" fill="currentColor"/>'
            '<path d="M16 22 L4 14 M15 34 L2 36 M17 46 L6 54 M48 22 L60 14 M49 34 L62 36 M47 46 L58 54" stroke="currentColor" stroke-width="3.4" stroke-linecap="round"/></symbol>')

def cartouche():
    return ('<symbol id="cartouche" viewBox="0 0 40 56"><rect x="7" y="3" width="26" height="46" rx="13" fill="none" stroke="currentColor" stroke-width="3.2"/>'
            '<path d="M3 52 H37" stroke="currentColor" stroke-width="3.6" stroke-linecap="round"/>'
            '<circle cx="20" cy="14" r="3" fill="currentColor"/><path d="M14 25 H26 M14 32 H26 M17 39 H23" stroke="currentColor" stroke-width="2.6" stroke-linecap="round"/></symbol>')

def scroll_sym():
    return ('<symbol id="scroll" viewBox="0 0 48 56"><path d="M12 8 H38 V46 H12 Z" fill="none" stroke="currentColor" stroke-width="3" stroke-linejoin="round"/>'
            '<ellipse cx="12" cy="8" rx="5" ry="5" fill="none" stroke="currentColor" stroke-width="3"/><ellipse cx="38" cy="46" rx="5" ry="5" fill="none" stroke="currentColor" stroke-width="3"/>'
            '<path d="M18 17 H32 M18 24 H32 M18 31 H28" stroke="currentColor" stroke-width="2.6" stroke-linecap="round"/></symbol>')

def star(cx, cy, r, fill):
    pts = []
    for k in range(10):
        a = -math.pi / 2 + k * math.pi / 5; rr = r if k % 2 == 0 else r * 0.42
        pts.append("%.1f,%.1f" % (cx + rr * math.cos(a), cy + rr * math.sin(a)))
    return '<polygon points="%s" fill="%s"/>' % (" ".join(pts), fill)

def glyph(name, cx, cy):
    # small stroked hieroglyph-like signs, drawn in a 24 x 30 box centred on (cx, cy)
    g = {
      "ankh":  '<ellipse cx="0" cy="-8" rx="5" ry="6.6"/><path d="M-8 2 H8 M0 0 V14"/>',
      "djed":  '<path d="M0 -14 V14 M-6 14 H6 M-6 -11 H6 M-7 -6 H7 M-6 -1 H6"/>',
      "was":   '<path d="M0 -11 V11 M0 -11 Q8 -15 7 -8 M0 11 L-5 15 M0 11 L5 15"/>',
      "nu":    '<path d="M-10 -8 l4 -4 l4 4 l4 -4 l4 4 l4 -4 M-10 0 l4 -4 l4 4 l4 -4 l4 4 l4 -4 M-10 8 l4 -4 l4 4 l4 -4 l4 4 l4 -4"/>',
      "ra":    '<circle cx="0" cy="0" r="9"/><circle cx="0" cy="0" r="2.4"/>',
      "neb":   '<path d="M-11 -3 Q0 15 11 -3 Z"/>',
      "reed":  '<path d="M0 -14 C8 -4 8 6 0 14 C-8 6 -8 -4 0 -14 Z M0 -12 V12"/>',
      "eye":   '<path d="M-11 0 Q0 -10 11 0 Q0 10 -11 0 Z"/><circle cx="0" cy="0" r="3.2"/><path d="M-3 8 V14"/>',
      "lotus": '<path d="M0 -11 C-6 -4 -6 4 0 10 C6 4 6 -4 0 -11 Z M-3 9 C-11 5 -12 -2 -10 -7 M3 9 C11 5 12 -2 10 -7"/>',
      "akhet": '<path d="M-12 8 H12 M-8 8 A8 8 0 0 1 8 8 M0 -6 V-1 M-9 -3 L-6 0 M9 -3 L6 0"/>',
    }[name]
    return '<g transform="translate(%.1f %.1f)" fill="none" stroke="%s" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">%s</g>' % (cx, cy, GOLD, g)

def wall_svg():
    # a temple wall: columns of signs separated by thin rules, as on a painted pillar. Tile 264 x 264.
    order = ["ankh", "reed", "nu", "was", "eye", "ra", "djed", "neb", "lotus", "akhet"]
    cols, rows, cw, rh = 5, 6, 52.8, 44
    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="264" height="264" viewBox="0 0 264 264">']
    for c in range(cols + 1):
        out.append('<path d="M%.1f 0 V264" stroke="%s" stroke-width=".9" opacity=".55"/>' % (c * cw, GOLD))
    for c in range(cols):
        for r in range(rows):
            name = order[(c * 3 + r * 7 + (c * r) % 4) % len(order)]
            out.append(glyph(name, c * cw + cw / 2, r * rh + rh / 2))
    out.append('</svg>')
    return "".join(out)

def lotus_frieze():
    # tile 72 x 30: an open lotus, a bud, joined by a running line
    lotus = ('<g transform="translate(18 2)"><path d="M0 0 C-5 6 -5 14 0 20 C5 14 5 6 0 0Z" fill="%s" stroke="%s" stroke-width="1"/>' % (TURQ, TURQ_D)
             + '<path d="M-3 18 C-14 14 -17 6 -15 -1 C-8 2 -4 9 -3 18Z" fill="%s" stroke="%s" stroke-width="1"/>' % (GOLD, GOLD_D)
             + '<path d="M3 18 C14 14 17 6 15 -1 C8 2 4 9 3 18Z" fill="%s" stroke="%s" stroke-width="1"/>' % (GOLD, GOLD_D)
             + '<path d="M-10 22 L10 22 L8 28 L-8 28Z" fill="%s"/></g>' % CARN)
    bud = ('<g transform="translate(54 6)"><path d="M0 0 C-6 7 -5 14 0 18 C5 14 6 7 0 0Z" fill="%s" stroke="%s" stroke-width="1"/>' % (CARN, CARN_D)
           + '<path d="M0 18 V28" stroke="%s" stroke-width="2"/></g>' % TURQ_D)
    line = '<path d="M0 29 H72" stroke="%s" stroke-width="2"/>' % GOLD
    return '<svg xmlns="http://www.w3.org/2000/svg" width="72" height="30" viewBox="0 0 72 30">' + line + lotus + bud + '</svg>'

sprite = ('<svg xmlns="http://www.w3.org/2000/svg" width="0" height="0" style="position:absolute" aria-hidden="true" focusable="false"><defs>'
          + behdet() + wedjat() + ankh() + feather_sym() + cubit() + scarab() + cartouche() + scroll_sym() + '</defs></svg>')
os.makedirs(OUT, exist_ok=True)
open(os.path.join(OUT, "wall.svg"), "w").write(wall_svg())
open(os.path.join(OUT, "frieze.svg"), "w").write(lotus_frieze())
open(os.path.join(os.path.dirname(__file__), "sprite.svg.txt"), "w").write(sprite)
print("sprite bytes", len(sprite))
