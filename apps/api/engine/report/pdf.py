"""Draw a scenario report (`content.py`) as a 2-page A4 PDF.

Port of the renderer of the reference app (`apps/api/app/reports/pdf.py`). Renderer: fpdf2, pure
Python, with no system libraries. The layout is the team template
`GridEye_Incident_Report_Template.pdf`: the escalation band, the two maps, situation and
timeline, evidence, then grid impact, affected assets, teams, actions, SOP and stand-down on
page 2. The look is that of Elia Group's own reports: Montserrat, orange bold section titles,
dash bullets, tables with a slate header row in white bold text and thin grey row lines on a
plain white page.

Fonts: Montserrat (SIL Open Font License 1.1, see fonts/OFL.txt), Latin subset.
Map outlines: Natural Earth 1:50m via world-atlas (public domain).
Logos: assets/grideye-logo.svg, the GridEye logo at the top left of page 1, and
assets/client-logo.png, the Elia Group logo that the team supplied (assets/README.md).
"""

from __future__ import annotations

import io
import itertools
import json
import math
import re
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import Any, cast

from fpdf import FPDF
from fpdf.enums import MethodReturnValue
from PIL import Image

HERE = Path(__file__).parent
Rgb = tuple[int, int, int]
DARK: Rgb = (0x39, 0x4D, 0x55)
INK: Rgb = (0x34, 0x3E, 0x43)
MUTED: Rgb = (0x6F, 0x76, 0x7A)
MINT: Rgb = (0xEA, 0xF6, 0xF5)
ORANGE: Rgb = (0xF3, 0x64, 0x10)
RED: Rgb = (0xD7, 0x26, 0x1E)
AMBER: Rgb = (0xE8, 0xA3, 0x17)
GREEN: Rgb = (0x2E, 0x7D, 0x5B)
LINE: Rgb = (0xC8, 0xCB, 0xCC)
VIOLET: Rgb = (0x69, 0x4D, 0xAF)
WHITE: Rgb = (255, 255, 255)
LEFT, RIGHT, TOP = 13.0, 13.0, 18.0
W = 210 - LEFT - RIGHT
DASH = chr(0x2014)
EN_DASH = chr(0x2013)
ELLIPSIS = chr(0x2026)
BULLET = chr(0x2022)
MIDDOT = chr(0x00B7)

# Colour of the label of an evidence row.
TAG_COLOUR: dict[str, Rgb] = {
    "confirmed": GREEN,
    "corroborated": GREEN,
    "official": GREEN,
    "media": AMBER,
    "unverified": MUTED,
    "aggregator": MUTED,
    "copy": MUTED,
    "source": MUTED,
    "disputed": RED,
    "model": VIOLET,
}

# The GridEye logo, the same file as apps/web/public/brand/grideye-logo.svg (assets/README.md).
# fpdf2 does not read <title> and logs a warning for it, so the title goes before the PDF gets it.
LOGO_SVG = re.sub(rb"<title>.*?</title>", b"", (HERE / "assets" / "grideye-logo.svg").read_bytes())

Json = dict[str, Any]
Box = tuple[float, float, float, float]
Projection = Callable[[float, float], tuple[float, float]]


def _hex(value: str) -> Rgb:
    value = value.lstrip("#")
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


@lru_cache(maxsize=1)
def _outlines() -> dict[str, list[list[list[float]]]]:
    data: dict[str, list[list[list[float]]]] = json.loads(
        (HERE / "data" / "outlines.json").read_text()
    )
    return data


@lru_cache(maxsize=1)
def _client_logo() -> tuple[Path, float] | None:
    """(file, width/height) of the client logo in assets/, or None when there is none."""
    for name in ("client-logo.png", "client-logo.jpg"):
        path = HERE / "assets" / name
        if path.exists():
            with Image.open(path) as image:
                return path, image.width / image.height
    return None


def _md(text: str) -> str:
    """Our text as fpdf2 markdown: <b>..</b> to **..**; markdown markers from data are neutral."""
    text = str(text).replace("**", "*").replace("--", EN_DASH).replace("__", "_")
    return re.sub(r"<b>(.*?)</b>", r"**\1**", text)


def _plain(text: str) -> str:
    """A text from outside the engine: no markup of ours, and no markdown markers."""
    return re.sub(r"</?b>", "", str(text)).replace("**", "*").replace("__", "_")


class _Doc(FPDF):
    def __init__(self, model: Json) -> None:
        super().__init__(format="A4", unit="mm")
        self.m = model
        fonts = HERE / "fonts"
        self.add_font("Mont", "", str(fonts / "Montserrat-Regular.ttf"))
        self.add_font("Mont", "B", str(fonts / "Montserrat-Bold.ttf"))
        self.add_font("MontSB", "", str(fonts / "Montserrat-SemiBold.ttf"))
        self.add_font("MontSB", "B", str(fonts / "Montserrat-Bold.ttf"))
        self.set_margins(LEFT, TOP, RIGHT)
        self.set_auto_page_break(True, 16)
        self.alias_nb_pages()
        self.set_title(f"GridEye scenario report {model['id']}")
        self.set_author("GridEye")
        self.set_creator(str(model["version"]))

    def lines_of(self, w: float, h: float, text: str, *, markdown: bool = False) -> int:
        """How many lines a text takes in a cell of width w (nothing is drawn)."""
        lines = self.multi_cell(
            w,
            h,
            text,
            dry_run=True,
            output=MethodReturnValue.LINES,
            markdown=markdown,
            align="L",
        )
        return len(cast(list[str], lines))

    def header(self) -> None:
        self.set_xy(LEFT, 9)
        self.set_font("MontSB", "", 8.5)
        self.set_text_color(*INK)
        self.cell(W / 2, 5, "GridEye | Scenario report")
        right = W / 2
        logo = _client_logo()
        if logo:
            # The client logo top right; the page tag moves to its left.
            path, ratio = logo
            h = 7.0
            w = min(h * ratio, 40.0)
            self.image(str(path), x=LEFT + W - w, y=7, w=w, h=w / ratio)
            right -= w + 4
        self.set_xy(LEFT + W / 2, 9)
        self.set_text_color(*ORANGE)
        self.cell(right, 5, f"WHAT-IF  {BULLET}  {self.page_no()} / {{nb}}", align="R")
        self.set_xy(LEFT, TOP)

    def footer(self) -> None:
        self.set_xy(LEFT, 297 - 11)
        self.set_font("Mont", "", 7.5)
        self.set_text_color(*MUTED)
        self.cell(W * 0.75, 4, str(self.m["footer"]))
        self.cell(W * 0.25, 4, f"{self.m['version']} {MIDDOT} {self.m['sop_version']}", align="R")

    # ─── Primitives ─────────────────────────────────────────────────────────────────────────────

    def h2(
        self,
        text: str,
        extra: str | None = None,
        gap: float = 3.2,
        x: float = LEFT,
        colour: Rgb = ORANGE,
    ) -> None:
        """Section title as in Elia's reports: orange bold; `extra` follows in small grey."""
        self.set_y(self.get_y() + gap)
        y = self.get_y()
        self.set_xy(x, y)
        self.set_font("Mont", "B", 11.5)
        self.set_text_color(*colour)
        self.cell(self.get_string_width(text) + 1.5, 6, text)
        if extra:
            self.set_font("Mont", "", 8)
            self.set_text_color(*MUTED)
            self.cell(0, 6.4, extra)
        self.set_xy(x, y + 7.2)

    def bullet(
        self, x: float, w: float, text: str, size: float = 8.6, lh: float = 3.8, dash: Rgb = DARK
    ) -> float:
        """Dash bullet with a hanging indent. Returns the height used."""
        y = self.get_y()
        self.set_font("Mont", "", size)
        self.set_text_color(*dash)
        self.set_xy(x, y)
        self.cell(4, lh, DASH)
        self.set_xy(x + 4.2, y)
        self.set_text_color(*INK)
        n = self.lines_of(w - 4.2, lh, _md(text), markdown=True)
        self.multi_cell(w - 4.2, lh, _md(text), markdown=True, align="L")
        self.set_xy(x, y + n * lh + 0.9)
        return n * lh + 0.9

    def tag(self, x: float, y: float, label: str) -> None:
        self.set_font("Mont", "B", 7.5)
        self.set_text_color(*TAG_COLOUR.get(label.lower(), MUTED))
        self.set_xy(x, y)
        self.cell(self.get_string_width(label.capitalize()) + 1, 3.8, label.capitalize())

    def grid_table(
        self,
        cols: list[tuple[str, float]],
        rows: list[list[str]],
        *,
        size: float = 9.5,
        bold_first: bool = False,
        tag_col: int | None = None,
        max_y: float | None = None,
    ) -> int:
        """Header and rows with wrapped cells. Returns how many rows fit (it stops before max_y)."""
        x0 = LEFT
        self.set_font("Mont", "B", size)
        self.set_fill_color(*DARK)
        self.set_text_color(*WHITE)
        y = self.get_y()
        x = x0
        for name, w in cols:
            self.set_xy(x, y)
            self.cell(w, 6, "", fill=True)
            self.set_xy(x + 2, y)
            self.cell(w - 2, 6, name)
            x += w
        y += 6
        lh = size * 0.47
        n = 0
        for row in rows:
            heights = []
            for i, (_, w) in enumerate(cols):
                if i == tag_col:
                    heights.append(lh + 1.6)
                    continue
                self.set_font("Mont", "B" if (bold_first and i == 0) else "", size)
                heights.append(self.lines_of(w - 4, lh, _md(row[i]), markdown=True) * lh + 1.6)
            h = max(heights)
            if max_y is not None and y + h > max_y:
                break
            x = x0
            for i, (_, w) in enumerate(cols):
                if i == tag_col:
                    self.tag(x + 2, y + 0.8, row[i])
                else:
                    self.set_xy(x + 2, y + 0.8)
                    self.set_font("Mont", "B" if (bold_first and i == 0) else "", size)
                    self.set_text_color(*INK)
                    self.multi_cell(w - 4, lh, _md(row[i]), markdown=True, align="L")
                x += w
            self.set_draw_color(*LINE)
            self.set_line_width(0.15)
            self.line(x0, y + h, x0 + sum(w for _, w in cols), y + h)
            y += h
            n += 1
        self.set_xy(LEFT, y)
        return n

    # ─── Maps ───────────────────────────────────────────────────────────────────────────────────

    @staticmethod
    def _proj(box: Box, x: float, y: float, w: float, h: float) -> Projection:
        x0, y0, x1, y1 = box
        k = math.cos(math.radians((y0 + y1) / 2))
        s = min(w / ((x1 - x0) * k), h / (y1 - y0))
        ox = (w - (x1 - x0) * k * s) / 2
        oy = (h - (y1 - y0) * s) / 2

        def project(lon: float, lat: float) -> tuple[float, float]:
            return x + ox + (lon - x0) * k * s, y + oy + (y1 - lat) * s

        return project

    def overview_map(self, x: float, y: float, w: float, h: float) -> None:
        mp = self.m["map"]
        ov = mp["overview"]
        p = self._proj(tuple(ov["box"]), x, y, w, h)
        outlines = _outlines()
        with self.local_context():
            self.set_line_width(0.2)
            self.set_draw_color(0xD5, 0xDA, 0xDC)
            self.set_fill_color(0xF7, 0xF8, 0xF8)
            for code, rings in outlines.items():
                if code == ov["country"]:
                    continue
                for ring in rings:
                    pts = [p(lo, la) for lo, la in ring]
                    pts = [(min(max(a, x), x + w), min(max(b, y), y + h)) for a, b in pts]
                    self.polygon(pts, style="DF")
            self.set_draw_color(*DARK)
            self.set_fill_color(*MINT)
            self.set_line_width(0.4)
            for ring in outlines[ov["country"]]:
                self.polygon([p(lo, la) for lo, la in ring], style="DF")
            self.set_font("Mont", "", 6.5)
            self.set_text_color(*INK)
            for name, lo, la in ov["cities"]:
                cx, cy = p(lo, la)
                self.set_fill_color(*MUTED)
                self.circle(cx, cy, 0.8, style="F")
                self.text(cx + 1.3, cy + 0.9, name)
            zb = mp.get("zoom_box")
            if zb:
                ax, ay = p(zb[0], zb[3])
                bx, by = p(zb[2], zb[1])
                if bx - ax < 3:
                    cxm, cym = (ax + bx) / 2, (ay + by) / 2
                    ax, bx, ay, by = cxm - 1.5, cxm + 1.5, cym - 1.5, cym + 1.5
                self.set_draw_color(*RED)
                self.set_line_width(0.5)
                self.rect(ax, ay, bx - ax, by - ay)
            focus = mp.get("focus")
            if focus:
                cx, cy = p(focus["lon"], focus["lat"])
                self.set_fill_color(*RED)
                self.circle(cx, cy, 1.0, style="F")

    def zoom_map(self, x: float, y: float, w: float, h: float) -> None:
        mp = self.m["map"]
        zb = mp.get("zoom_box")
        with self.local_context():
            self.set_fill_color(0xF7, 0xFB, 0xFB)
            self.rect(x, y, w, h, style="F")
            if not zb:
                self.set_font("Mont", "", 8)
                self.set_text_color(*MUTED)
                self.set_xy(x, y + h / 2 - 3)
                self.cell(w, 6, "No place on the grid model for this scenario", align="C")
                return
            p = self._proj(tuple(zb), x, y, w, h)

            def inside(pt: tuple[float, float]) -> bool:
                return x - 2 <= pt[0] <= x + w + 2 and y - 2 <= pt[1] <= y + h + 2

            km_w = (zb[2] - zb[0]) * 111.32 * math.cos(math.radians((zb[1] + zb[3]) / 2))
            r1 = next((v for v in (0.5, 1, 2, 5, 10, 20, 50, 100) if v >= km_w / 14), 200)
            x0, _ = p(zb[0], zb[1])
            x1, _ = p(zb[0] + r1 / (111.32 * math.cos(math.radians((zb[1] + zb[3]) / 2))), zb[1])
            mm_r1 = x1 - x0
            with self.rect_clip(x, y, w, h):
                for ln in mp["lines"]:
                    pts = [p(lo, la) for lo, la in ln["coords"]]
                    out = ln["kind"] == "out"
                    self.set_line_width(0.7 if out else 0.6)
                    self.set_draw_color(*(RED if out else ORANGE))
                    if out:
                        self.set_dash_pattern(dash=1.6, gap=1.0)
                    else:
                        self.set_dash_pattern()
                    for a, b in itertools.pairwise(pts):
                        if inside(a) or inside(b):
                            self.line(a[0], a[1], b[0], b[1])
                self.set_dash_pattern()
                by_key = {pt["key"]: pt for pt in mp["points"]}
                target = by_key.get("T")
                if target:
                    tx, ty = p(target["lon"], target["lat"])
                    # Distance rings around the target.
                    for r in (2 * mm_r1, mm_r1):
                        with self.local_context(fill_opacity=0.07):
                            self.set_fill_color(*RED)
                            self.circle(tx, ty, r, style="F")
                        self.set_draw_color(*RED)
                        self.set_line_width(0.25)
                        self.set_dash_pattern(dash=0.8, gap=0.8)
                        self.circle(tx, ty, r)
                        self.set_dash_pattern()
                    self.set_font("Mont", "", 6)
                    self.set_text_color(*RED)
                    # The label at the right of the outer ring, where no line of the target ends.
                    self.text(
                        min(tx + 2 * mm_r1 + 1.5, x + w - 24),
                        min(max(ty + 1, y + 3), y + h - 6),
                        f"{r1:g} km / {2 * r1:g} km rings",
                    )
                if mp.get("arrow") and target and "P" in by_key:
                    px, py = p(by_key["P"]["lon"], by_key["P"]["lat"])
                    tx, ty = p(target["lon"], target["lat"])
                    d = math.hypot(tx - px, ty - py)
                    if d > 6:
                        ux, uy = (tx - px) / d, (ty - py) / d
                        ex, ey = tx - ux * 4.2, ty - uy * 4.2
                        self.set_draw_color(*ORANGE)
                        self.set_line_width(0.6)
                        self.line(px + ux * 3.4, py + uy * 3.4, ex, ey)
                        self.set_fill_color(*ORANGE)
                        self.polygon(
                            [
                                (ex + ux * 1.8, ey + uy * 1.8),
                                (ex - uy * 1.1, ey + ux * 1.1),
                                (ex + uy * 1.1, ey - ux * 1.1),
                            ],
                            style="F",
                        )
                for pt in mp["points"]:
                    cx, cy = p(pt["lon"], pt["lat"])
                    r = 3.0 if pt["key"] == "T" else 2.5
                    colour = {"target": RED, "event": ORANGE, "asset": DARK}.get(pt["kind"], DARK)
                    self.set_fill_color(*colour)
                    self.set_draw_color(*WHITE)
                    self.set_line_width(0.4)
                    self.circle(cx, cy, r, style="DF")
                    self.set_font("Mont", "B", 6.5 if len(pt["key"]) > 1 else 7.5)
                    self.set_text_color(*WHITE)
                    self.set_xy(cx - r, cy - r)
                    self.cell(2 * r, 2 * r, pt["key"], align="C")
            # Scale bar, outside the clip.
            self.set_draw_color(*INK)
            self.set_line_width(0.5)
            self.line(x + 4, y + h - 3, x + 4 + mm_r1, y + h - 3)
            self.set_font("Mont", "", 6.5)
            self.set_text_color(*INK)
            self.text(x + 4, y + h - 4.2, f"{r1:g} km")


# ─── Pages ──────────────────────────────────────────────────────────────────────────────────────


def _band(d: _Doc) -> None:
    """The escalation band: a table in the Elia report style."""
    m = d.m
    y = TOP + 18
    hh, vh = 6.0, 13.5
    widths = [1.2, 1.05, 1.95, 0.75, 0.95, 1.1]
    total = sum(widths)
    xs = [LEFT]
    for wv in widths:
        xs.append(xs[-1] + W * wv / total)
    d.set_fill_color(*DARK)
    d.rect(LEFT, y, W, hh, style="F")
    level_colour = _hex(m["level_colour"])
    cells: list[tuple[str, str | None]] = [
        ("Report ID", m["id"]),
        ("Issued", m["issued"]),
        ("Escalation level", None),
        ("Severity", f"ICS {m['ics']}"),
        ("Likelihood", m["likelihood"]),
        ("Validation", str(m["validation"]).capitalize()),
    ]
    for i, (label, value) in enumerate(cells):
        x = xs[i]
        cw = xs[i + 1] - xs[i]
        d.set_xy(x + 2, y)
        d.set_font("Mont", "B", 7.5)
        d.set_text_color(*WHITE)
        d.cell(cw - 3, hh, label)
        if value is not None:
            size = 10.0
            d.set_font("Mont", "B", size)
            while d.get_string_width(value) > cw - 4 and size > 7:
                size -= 0.5
                d.set_font("Mont", "B", size)
            d.set_xy(x + 2, y + hh + 1.2)
            d.set_text_color(*DARK)
            d.cell(cw - 3, 5, value)
            if label == "Likelihood":
                d.set_xy(x + 2, y + hh + 6.6)
                d.set_font("Mont", "", 6)
                d.set_text_color(*MUTED)
                d.multi_cell(cw - 3, 2.6, m["likelihood_note"], align="L")
        else:
            d.set_xy(x + 2, y + hh + 1.2)
            d.set_font("Mont", "B", 10.5)
            d.set_text_color(*level_colour)
            d.cell(cw - 3, 5, str(m["level"]).upper())
            # The level scale as text: the current level bold in its colour, the others grey.
            size = 7.0
            d.set_font("Mont", "", size)
            sep = f"  {MIDDOT}  "
            while d.get_string_width(sep.join(m["levels"])) + 4 > cw - 3 and size > 5:
                size -= 0.25
                d.set_font("Mont", "", size)
            d.set_xy(x + 2, y + hh + 7.2)
            for j, level in enumerate(m["levels"]):
                current = level == m["level"]
                d.set_font("Mont", "B" if current else "", size)
                d.set_text_color(*(level_colour if current else MUTED))
                d.cell(d.get_string_width(level), 4, level)
                if j < len(m["levels"]) - 1:
                    d.set_font("Mont", "", size)
                    d.set_text_color(*MUTED)
                    d.cell(d.get_string_width(sep), 4, sep)
    d.set_draw_color(*LINE)
    d.set_line_width(0.15)
    d.line(LEFT, y + hh + vh, LEFT + W, y + hh + vh)
    d.set_xy(LEFT, y + hh + vh)


def _maps(d: _Doc) -> None:
    m = d.m
    d.h2("Map and points of threat")
    my = d.get_y()
    bw = (W - 4) / 2
    mh = 50.0
    for i in range(2):
        bx = LEFT + i * (bw + 4)
        d.set_draw_color(*LINE)
        d.set_line_width(0.25)
        d.rect(bx, my, bw, mh + 9)
    d.overview_map(LEFT + 1.5, my + 1.5, bw - 3, mh)
    d.zoom_map(LEFT + bw + 4 + 1.5, my + 1.5, bw - 3, mh)
    d.set_font("Mont", "", 7.5)
    d.set_text_color(*MUTED)
    country = {"BE": "Belgium", "DE": "Germany"}[m["map"]["overview"]["country"]]
    d.set_xy(LEFT + 1.5, my + mh + 2.2)
    d.multi_cell(bw - 3, 3.3, f"{country} {EN_DASH} red frame marks the scenario area.", align="L")
    d.set_xy(LEFT + bw + 5.5, my + mh + 2.2)
    caption = "Scenario area. "
    if m["map"].get("arrow"):
        caption += "Arrow: event place to target. "
    if m["map"]["lines"]:
        caption += "Red dashed: lines out in the model; orange: newly overloaded."
    d.multi_cell(bw - 3, 3.3, caption, align="L")
    # The legend, in two columns.
    ly = my + mh + 11
    points = m["map"]["points"][:6]
    half = math.ceil(len(points) / 2)
    for i, pt in enumerate(points):
        col, row = divmod(i, half)
        x = LEFT + col * (bw + 4)
        yy = ly + row * 5
        colour = {"target": RED, "event": ORANGE, "asset": DARK}.get(pt["kind"], DARK)
        d.set_fill_color(*colour)
        d.circle(x + 2, yy + 2, 2, style="F")
        d.set_font("Mont", "B", 6 if len(pt["key"]) > 1 else 6.5)
        d.set_text_color(*WHITE)
        d.set_xy(x, yy)
        d.cell(4, 4, pt["key"], align="C")
        d.set_font("Mont", "", 8.5)
        d.set_text_color(*INK)
        d.set_xy(x + 5.5, yy)
        label = str(pt["label"])
        while d.get_string_width(label) > bw - 7 and len(label) > 10:
            label = label[:-2].rstrip() + ELLIPSIS
        d.cell(bw - 6, 4, label)
    d.set_xy(LEFT, ly + max(half, 1) * 5)


def _situation(d: _Doc) -> None:
    m = d.m
    sy = d.get_y()
    lw = W * 0.56
    rw = W - lw - 5
    d.h2("State and situation", gap=2.5)
    box_y = d.get_y()
    situation = m["situation"]
    happened = _plain(situation["what_happened"])
    meaning = _plain(situation["what_it_means"])
    text = f"<b>What happened.</b> {happened}\n<b>What it means for Elia.</b> {meaning}"
    d.set_font("Mont", "", 9.5)
    n = d.lines_of(lw - 3, 4.4, _md(text), markdown=True)
    d.set_xy(LEFT, box_y + 1)
    d.set_text_color(*INK)
    d.multi_cell(lw - 3, 4.4, _md(text), markdown=True, max_line_height=4.4, align="L")
    end = box_y + 1 + n * 4.4
    note = situation.get("note")
    if note:
        d.set_xy(LEFT, end + 1)
        d.set_font("Mont", "", 7)
        d.set_text_color(*MUTED)
        d.multi_cell(lw - 3, 3, str(note), align="L")
        end = d.get_y()
    # The timeline at the right.
    yy = sy + 2.5
    d.set_xy(LEFT + lw + 5, yy)
    d.set_font("Mont", "B", 11.5)
    d.set_text_color(*ORANGE)
    d.cell(40, 6, "Timeline")
    yy += 7.2
    for item in m["timeline"][:6]:
        d.set_font("Mont", "B", 8.8)
        d.set_text_color(*INK)
        d.set_xy(LEFT + lw + 5, yy + 0.8)
        d.cell(22, 4, item["when"])
        d.set_font("Mont", "", 8.8)
        d.set_xy(LEFT + lw + 28, yy + 0.8)
        lines = d.lines_of(rw - 24, 4, item["what"])
        d.multi_cell(rw - 24, 4, item["what"], align="L")
        yy += lines * 4 + 1.8
        d.set_draw_color(*LINE)
        d.set_line_width(0.15)
        d.line(LEFT + lw + 5, yy, LEFT + W, yy)
    d.set_xy(LEFT, max(end, yy))


def _page1(d: _Doc) -> None:
    m = d.m
    d.add_page()
    d.image(io.BytesIO(LOGO_SVG), x=LEFT, y=TOP - 1, w=10, h=10)
    d.set_xy(LEFT + 13, TOP - 0.5)
    d.set_font("Mont", "B", 22)
    d.set_text_color(*DARK)
    d.cell(d.get_string_width("GridEye "), 10, "GridEye ")
    d.set_text_color(*ORANGE)
    d.cell(0, 10, "scenario report")
    d.set_xy(LEFT, TOP + 10.5)
    d.set_font("Mont", "", 9.5)
    d.set_text_color(*MUTED)
    lead = "Prepared for Elia Group security   |   "
    d.cell(d.get_string_width(lead), 5, lead)
    d.set_font("Mont", "B", 9.5)
    d.set_text_color(*ORANGE)
    d.cell(0, 5, m["banner"])

    _band(d)
    _maps(d)
    _situation(d)

    d.h2("Evidence", gap=3)
    rows = [[e["source"], e["finding"], e["label"]] for e in m["evidence"]]
    shown = d.grid_table(
        [("Source", W * 0.30), ("Finding", W * 0.70 - 26), ("Label", 26)],
        rows,
        size=8.8,
        tag_col=2,
        max_y=297 - 17,
    )
    if shown < len(rows):
        d.set_font("Mont", "", 7.5)
        d.set_text_color(*MUTED)
        d.cell(0, 4, f"+ {len(rows) - shown} more in GridEye")


def _affected(d: _Doc) -> None:
    """Affected assets (affected-v1): how the threat spreads, then up to 6 assets in two columns."""
    affected = d.m.get("affected") or {}
    d.h2("Affected assets", "(model estimate)", gap=2.5)
    d.set_font("Mont", "", 7.8)
    d.set_text_color(*MUTED)
    d.multi_cell(W, 3.4, affected.get("rule", ""), align="L")
    items = affected.get("items") or []
    if not items:
        d.set_font("Mont", "", 8.8)
        d.set_text_color(*INK)
        d.multi_cell(W, 4, "No other modelled 220-380 kV substation in range.", align="L")
        return
    y0 = d.get_y() + 1
    cw = (W - 4) / 2
    half = math.ceil(len(items) / 2)
    y_end = y0
    for col in range(2):
        y = y0
        for item in items[col * half : (col + 1) * half]:
            x = LEFT + col * (cw + 4)
            parts = [
                f"{item['km']:g} km" if item.get("km") is not None else None,
                f"~{item['load_mw']:,} MW load" if item.get("load_mw") else None,
                *item["why"],
            ]
            text = f"<b>{item['name']} ({item['kv']} kV)</b> {MIDDOT} " + f" {MIDDOT} ".join(
                part for part in parts if part
            )
            d.set_xy(x, y)
            y += d.bullet(x, cw, text, size=8.4, dash=ORANGE if item["critical"] else DARK)
        y_end = max(y_end, y)
    d.set_xy(LEFT, y_end)
    d.set_font("Mont", "", 7)
    d.set_text_color(*MUTED)
    note = "Orange dash = critical (380 kV, 150 MW or more, or cut off). " + affected.get(
        "note", ""
    )
    d.multi_cell(W, 3, note.strip(), align="L")


def _page2(d: _Doc) -> None:
    m = d.m
    d.add_page()
    d.set_y(TOP - 3)
    d.h2("Grid impact", "(what-if model output)", gap=0)
    ky = d.get_y()
    kw = (W - 9) / 4
    for i, kpi in enumerate(m["kpis"]):
        x = LEFT + i * (kw + 3)
        d.set_xy(x, ky + 1)
        d.set_font("Mont", "B", 14)
        d.set_text_color(*DARK)
        d.cell(kw - 2, 6.5, kpi["value"])
        d.set_xy(x, ky + 7.8)
        d.set_font("Mont", "", 7.6)
        d.set_text_color(*INK)
        d.multi_cell(kw - 2, 3.2, kpi["label"], max_line_height=3.2, align="L")
    d.set_xy(LEFT, ky + 16)
    d.set_font("Mont", "", 7.3)
    d.set_text_color(*MUTED)
    d.multi_cell(W, 3.2, m["kpi_note"], align="L")
    # Why this level.
    d.set_y(d.get_y() + 1)
    steps = "; ".join(f"{s['rule']} to {s['level']}" for s in m["escalation"]["steps"])
    d.set_font("Mont", "", 8)
    d.set_text_color(*INK)
    why = f"<b>Why {m['level']}</b> ({m['sop_version']} escalation logic): {steps}."
    d.multi_cell(W, 3.6, _md(why), markdown=True, align="L")

    _affected(d)

    d.h2("Teams involved", gap=2.5)
    d.grid_table(
        [
            ("Team", W * 0.22),
            ("Role in this incident", W * 0.43),
            ("Channel", W * 0.22),
            ("Deadline", W * 0.13),
        ],
        [[t["team"], t["role"], t["channel"], t["deadline"]] for t in m["teams"]],
        size=8.2,
        bold_first=True,
    )

    d.h2("Actions", gap=3)
    ay = d.get_y()
    cw = W / 3
    heads = [("Now", "now"), ("Next 24 h", "next"), (m["before_label"], "before")]
    d.set_fill_color(*DARK)
    d.rect(LEFT, ay, W, 6, style="F")
    y_end = ay + 6
    for i, (title, key) in enumerate(heads):
        x = LEFT + i * cw
        d.set_xy(x + 2, ay)
        d.set_font("Mont", "B", 8.8)
        d.set_text_color(*WHITE)
        d.cell(cw - 3, 6, title)
        d.set_xy(x + 2, ay + 7.2)
        for item in m["actions"][key] or ["No step from the rules"]:
            d.bullet(x + 2, cw - 5, item, size=8.4, dash=RED if key == "now" else DARK)
        y_end = max(y_end, d.get_y())
    d.set_draw_color(*LINE)
    d.set_line_width(0.15)
    d.line(LEFT, y_end + 0.5, LEFT + W, y_end + 0.5)
    d.set_xy(LEFT, y_end + 0.5)

    # SOP and stand-down.
    sy = d.get_y()
    lw = W * 0.60
    rw = W - lw - 5
    rule = m["sop"]
    d.h2(
        f"Standard operating procedure {EN_DASH} {rule['id']}"
        if rule
        else "Standard operating procedure",
        gap=3,
    )
    if rule:
        d.set_font("Mont", "", 7.6)
        d.set_text_color(*MUTED)
        fit = (
            "matches every band"
            if rule["fit"] == "exact"
            else f"closest rule (written for {rule['written_for']})"
        )
        d.multi_cell(
            lw, 3.3, f"{rule['threat_type']}: {rule['situation']} {EN_DASH} {fit}.", align="L"
        )
        d.set_y(d.get_y() + 1)
        for n, step in enumerate(rule["steps"], 1):
            d.set_x(LEFT)
            d.set_font("Mont", "B", 9)
            d.set_text_color(*ORANGE)
            d.cell(5.5, 4.2, f"{n}.")
            d.set_font("Mont", "", 9)
            d.set_text_color(*INK)
            d.multi_cell(lw - 6, 4.2, step, align="L")
            d.set_y(d.get_y() + 0.4)
    else:
        d.set_font("Mont", "", 9)
        d.set_text_color(*INK)
        d.multi_cell(
            lw,
            4.2,
            f"No SOP rule fits: {m['threat_why']}. Follow the actions above and the operator's "
            "own procedures.",
            align="L",
        )
    left_end = d.get_y()
    x = LEFT + lw + 5
    yy = sy + 3
    d.set_xy(x, yy)
    d.set_font("Mont", "B", 11.5)
    d.set_text_color(*ORANGE)
    d.cell(rw - 6, 6, "Stand-down criteria")
    yy += 7.2
    d.set_font("Mont", "", 9)
    n = d.lines_of(rw, 4.2, m["stand_down"])
    d.set_xy(x, yy)
    d.set_text_color(*INK)
    d.multi_cell(rw, 4.2, m["stand_down"], align="L")
    d.set_xy(LEFT, max(left_end, yy + n * 4.2 + 1) + 3)


def render(model: Json) -> tuple[bytes, int]:
    """(PDF bytes, number of pages)."""
    doc = _Doc(model)
    _page1(doc)
    _page2(doc)
    return bytes(doc.output()), doc.page_no()
