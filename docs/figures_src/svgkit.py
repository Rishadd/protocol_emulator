"""Tiny SVG toolkit for the user-manual figures (same look as docs/images/fig_*.svg)."""
import html

FONT = "DejaVu Sans, Verdana, Arial, sans-serif"
INK, MUT, LINE = "#1c2733", "#5c6670", "#2b3a4a"
PAL = {  # name: (fill, stroke)
    "orange": ("#fde8d0", "#c46a12"),
    "yellow": ("#fff3c4", "#b08a00"),
    "blue": ("#dbe8fb", "#2a5db0"),
    "green": ("#dff3e3", "#2f8a4a"),
    "red": ("#fbdcdc", "#b03a3a"),
    "purple": ("#ece0f7", "#7a4fb0"),
    "grey": ("#eef1f4", "#7b8794"),
    "white": ("#ffffff", "#2b3a4a"),
}


def esc(s):
    return html.escape(str(s), quote=False)


class Fig:
    def __init__(self, w, h, title):
        self.w, self.h, self.title = w, h, title
        self.p = []

    def text(self, x, y, s, size=11, weight="normal", fill=INK, anchor="middle", italic=False):
        st = ' font-style="italic"' if italic else ""
        self.p.append(f'<text x="{x:g}" y="{y:g}" font-family="{FONT}" font-size="{size}" text-anchor="{anchor}" font-weight="{weight}" fill="{fill}"{st}>{esc(s)}</text>')

    def lines_text(self, x, y, lines, size=11, gap=14, weight="normal", fill=INK, anchor="middle"):
        for i, s in enumerate(lines):
            w = "bold" if (i == 0 and weight == "bold") else "normal"
            self.text(x, y + i * gap, s, size, w, fill, anchor)

    def box(self, x, y, w, h, color="white", lines=(), size=11, bold_first=True, rx=6, dash=False, sw=1.4):
        fill, stroke = PAL[color]
        d = ' stroke-dasharray="5 3"' if dash else ""
        self.p.append(f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}/>')
        n = len(lines)
        gap = size + 3
        y0 = y + h / 2 - (n - 1) * gap / 2 + size / 3
        for i, s in enumerate(lines):
            self.text(x + w / 2, y0 + i * gap, s, size, "bold" if (bold_first and i == 0) else "normal")

    def line(self, x1, y1, x2, y2, stroke=LINE, w=1.6, dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.p.append(f'<line x1="{x1:g}" y1="{y1:g}" x2="{x2:g}" y2="{y2:g}" stroke="{stroke}" stroke-width="{w}"{d}/>')

    def arrow(self, x1, y1, x2, y2, stroke=LINE, w=1.6, both=False):
        a = ' marker-end="url(#ah)"' + (' marker-start="url(#ah)"' if both else "")
        self.p.append(f'<line x1="{x1:g}" y1="{y1:g}" x2="{x2:g}" y2="{y2:g}" stroke="{stroke}" stroke-width="{w}"{a}/>')

    def poly(self, pts, stroke=LINE, w=1.8, fill="none"):
        s = " ".join(f"{x:g},{y:g}" for x, y in pts)
        self.p.append(f'<polyline points="{s}" fill="{fill}" stroke="{stroke}" stroke-width="{w}" stroke-linejoin="round"/>')

    def rect(self, x, y, w, h, fill, stroke="none", sw=1, rx=0, opacity=1):
        self.p.append(f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}" opacity="{opacity}"/>')

    def circle(self, x, y, r, color="white"):
        fill, stroke = PAL[color]
        self.p.append(f'<circle cx="{x:g}" cy="{y:g}" r="{r}" fill="{fill}" stroke="{stroke}" stroke-width="1.4"/>')

    def wave(self, x0, ytop, hgt, edges, t_end, ts, color="#2a5db0", w=2.0, name=None, name_x=None):
        """edges = [(t, level)] sorted, first at t = 0; time units scaled by ts (pixels per unit)."""
        ylo, yhi = ytop + hgt, ytop
        pts = []
        prev = None
        for t, lv in edges:
            x = x0 + t * ts
            y = yhi if lv else ylo
            if prev is not None:
                pts.append((x, prev))
            pts.append((x, y))
            prev = y
        pts.append((x0 + t_end * ts, prev))
        self.poly(pts, color, w)
        if name:
            self.text(name_x if name_x is not None else x0 - 10, ytop + hgt / 2 + 4, name, 12, "bold", INK, "end")

    def vline(self, x, y1, y2, color="#9aa5b1", dash="3 3"):
        self.line(x, y1, x, y2, color, 1, dash)

    def bracket(self, xa, xb, y, label, color=MUT, size=10, up=False):
        d = -1 if up else 1
        self.p.append(f'<path d="M{xa:g},{y:g} L{xa:g},{y + 7 * d:g} L{xb:g},{y + 7 * d:g} L{xb:g},{y:g}" fill="none" stroke="{color}" stroke-width="1.2"/>')
        self.text((xa + xb) / 2, y - 12 if up else y + 22, label, size, "normal", color)

    def save(self, path):
        head = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" height="{self.h}"><title>{esc(self.title)}</title>'
                f'<defs><marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{LINE}"/></marker></defs>'
                f'<rect x="0.75" y="0.75" width="{self.w - 1.5:g}" height="{self.h - 1.5:g}" rx="12" fill="#ffffff" stroke="#c9d1d9" stroke-width="1.5"/>')
        open(path, "w", encoding="utf-8", newline="\n").write(head + "\n" + "\n".join(self.p) + "\n</svg>")
