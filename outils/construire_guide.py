#!/usr/bin/env python3
"""Construit le guide illustré autonome (un seul fichier HTML, images incluses, lisible hors ligne).

Usage : python outils/construire_guide.py
Entrées : docs/guide_source.html, docs/img/*.jpg.
Sorties : docs/Guide_Station_WEFAX_PRO.html (dans le logiciel, sans Internet) ; docs/GUIDE.md et docs/GUIDE_EN.md (le même
texte, lisible directement sur GitHub) avec les schémas docs/img/schema_*.svg. Ne pas modifier ces fichiers à la main.
"""
import base64
import re
import sys
from html import escape
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from wefax_station.version import SOFTWARE_VERSION  # noqa: E402

FONT = 'font-family="Segoe UI, system-ui, sans-serif"'


def _box(x, y, w, h, title, sub="", fill="#e0f2fe", stroke="#0e7490"):
    t = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="{fill}" stroke="{stroke}" stroke-width="2"/>'
    t += f'<text x="{x + w / 2}" y="{y + (h / 2 if not sub else h / 2 - 7)}" text-anchor="middle" dominant-baseline="middle" {FONT} font-size="15" font-weight="700" fill="#0b2530">{title}</text>'
    if sub:
        for i, line in enumerate(sub.split("|")):
            t += f'<text x="{x + w / 2}" y="{y + h / 2 + 12 + 15 * i}" text-anchor="middle" {FONT} font-size="12" fill="#334155">{line}</text>'
    return t


def _arrow(x1, y1, x2, y2, label="", color="#0e7490", dy=-8):
    t = f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="2.5" marker-end="url(#ah)"/>'
    if label:
        for i, line in enumerate(label.split("|")):
            t += f'<text x="{(x1 + x2) / 2}" y="{(y1 + y2) / 2 + dy + 14 * i}" text-anchor="middle" {FONT} font-size="12" fill="#0b3b4a">{line}</text>'
    return t


DEFS = (
    '<defs><marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">'
    '<path d="M0,0 L10,5 L0,10 z" fill="#0e7490"/></marker></defs>'
)


def chain(lang):
    fr = lang == "fr"
    w, h = 1000, 210
    s = f'<svg viewBox="0 0 {w} {h}" xmlns="http://www.w3.org/2000/svg" role="img">{DEFS}'
    items = [
        ("Antenne" if fr else "Antenna", "HF 2-14 MHz|MF 490/518 kHz"),
        ("Récepteur" if fr else "Receiver", "USB-D, −1,9 kHz|AGC MID (cartes)" if fr else "USB-D, −1.9 kHz|AGC MID (charts)"),
        ("Audio USB", "44 100 Hz|1500-2300 Hz"),
        ("Démodulateurs" if fr else "Demodulators", "WEFAX FM|RTTY · SITOR-B"),
        ("Archives", "cartes PNG + JSON|bulletins texte" if fr else "PNG + JSON charts|text bulletins"),
        ("Bulletin", "situation + 3-6 h|indice de fiabilité" if fr else "situation + 3-6 h|reliability index"),
    ]
    bw, gap, y = 140, 32, 50
    for i, (t, sub) in enumerate(items):
        x = 12 + i * (bw + gap)
        fill = "#fef3c7" if i == len(items) - 1 else "#e0f2fe"
        s += _box(x, y, bw, 90, t, sub, fill=fill)
        if i:
            s += _arrow(x - gap + 2, y + 45, x - 2, y + 45)
    s += (
        f'<text x="12" y="175" {FONT} font-size="13" fill="#7c2d12">'
        + ("CI-V / CAT : réception seulement — commandes d'émission bloquées (1C, 17)" if fr else "CI-V / CAT: receive only — transmit commands blocked (1C, 17)")
        + "</text>"
    )
    s += (
        f'<text x="12" y="197" {FONT} font-size="13" fill="#334155">'
        + ("Programme des émetteurs (UTC) → l'automatisme choisit la fréquence et le moment" if fr else "Transmitter schedules (UTC) → the scheduler picks frequency and timing")
        + "</text>"
    )
    return s + "</svg>"


def icom(lang):
    fr = lang == "fr"
    s = f'<svg viewBox="0 0 1000 250" xmlns="http://www.w3.org/2000/svg" role="img">{DEFS}'
    s += _box(30, 60, 230, 120, "PC Windows", "Station WEFAX PRO|COMx « IC-705 Serial Port A »|« USB Audio CODEC »" if fr else "Station WEFAX PRO|COMx \"IC-705 Serial Port A\"|\"USB Audio CODEC\"")
    s += _box(560, 60, 230, 120, "IC-705 / IC-7300", "USB-D · FIL1 · AGC MID|CI-V A4 (IC-705) · 94 (IC-7300)", fill="#fef3c7", stroke="#b45309")
    s += _arrow(262, 100, 556, 100, "CI-V : fréquence, mode, S-mètre" if fr else "CI-V: frequency, mode, S-meter", dy=-10)
    s += _arrow(556, 140, 262, 140, "audio de réception (AF ≈ 50 %)" if fr else "receive audio (AF ≈ 50 %)", dy=20)
    s += f'<text x="409" y="200" text-anchor="middle" {FONT} font-size="13" fill="#0b3b4a">' + ("un seul câble USB de données" if fr else "one USB data cable") + "</text>"
    s += _box(840, 75, 130, 90, "Antenne" if fr else "Antenna", "HF / MF", fill="#ecfdf5", stroke="#059669")
    s += _arrow(836, 120, 794, 120)
    s += f'<text x="30" y="238" {FONT} font-size="12" fill="#7c2d12">' + ("Winlink : le logiciel libère le port COM et la carte son pendant la session Winlink Express / VARA" if fr else "Winlink: the software releases the COM port and sound card during the Winlink Express / VARA session") + "</text>"
    return s + "</svg>"


def yaesu(lang):
    fr = lang == "fr"
    s = f'<svg viewBox="0 0 1000 300" xmlns="http://www.w3.org/2000/svg" role="img">{DEFS}'
    s += _box(30, 30, 230, 100, "PC Windows", "port COM CAT|carte son USB du poste" if fr else "CAT COM port|radio USB sound card")
    s += _box(560, 30, 260, 100, "FT-991A · FT-710 · FTDX10…", "DATA-USB · AGC MID|CAT 38 400 bauds" if fr else "DATA-USB · AGC MID|CAT 38 400 baud", fill="#fef3c7", stroke="#b45309")
    s += _arrow(262, 65, 556, 65, "CAT (commandes « ; »)" if fr else "CAT (\";\" commands)", dy=-10)
    s += _arrow(556, 100, 262, 100, "audio USB" if fr else "USB audio", dy=20)
    s += _box(30, 180, 230, 100, "PC Windows", "port COM CAT|interface audio externe" if fr else "CAT COM port|external audio interface")
    s += _box(560, 180, 260, 100, "FT-817/818 · 857 · 897", "DIG MODE = USER-U|CAT trames 5 octets" if fr else "DIG MODE = USER-U|CAT 5-byte frames", fill="#fef3c7", stroke="#b45309")
    s += _arrow(262, 215, 556, 215, "câble CAT" if fr else "CAT cable", dy=-10)
    s += _arrow(556, 250, 262, 250, "audio par interface (ex. sortie DATA)" if fr else "audio via interface (e.g. DATA jack)", dy=20)
    s += f'<text x="860" y="150" {FONT} font-size="12" fill="#92400e">' + ("simulateur seulement" if fr else "simulator only") + "</text>"
    return s + "</svg>"


SVGS = {
    "chain_fr": chain("fr"),
    "chain_en": chain("en"),
    "icom_fr": icom("fr"),
    "icom_en": icom("en"),
    "yaesu_fr": yaesu("fr"),
    "yaesu_en": yaesu("en"),
}


def build(src=ROOT / "docs" / "guide_source.html", out=ROOT / "docs" / "Guide_Station_WEFAX_PRO.html"):
    html = Path(src).read_text(encoding="utf-8").replace("{{version}}", SOFTWARE_VERSION)
    img_dir = Path(src).parent / "img"
    missing = []

    def img(m):
        f = img_dir / f"{m.group(1)}.jpg"
        if not f.is_file():
            missing.append(f.name)
            return ""
        return "data:image/jpeg;base64," + base64.b64encode(f.read_bytes()).decode("ascii")

    html = re.sub(r"\{\{img:([\w-]+)\}\}", img, html)
    html = re.sub(r"\{\{svg:([\w-]+)\}\}", lambda m: SVGS.get(m.group(1), ""), html)
    if missing:
        raise SystemExit("Images manquantes : " + ", ".join(missing))
    leftover = re.findall(r"\{\{[^}]+\}\}", html)
    if leftover:
        raise SystemExit("Balises non remplacées : " + ", ".join(leftover))
    Path(out).write_text(html, encoding="utf-8")
    return Path(out)


class _Markdown(HTMLParser):
    """HTML du guide → Markdown de GitHub. Seules les balises employées dans guide_source.html sont traitées."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.buf, self.lists, self.row, self.rows, self.href = [], None, [], None, [], None
        self.quote = False

    def _emit(self, text, tight=False):
        text = re.sub(r"[ \t]*\n[ \t]*", " ", text).strip().replace("\x00", "<br>")
        if text:
            self.out.append((("> " if self.quote else "") + text, tight))

    def _flush(self):
        text, self.buf = self.buf, None
        return text or ""

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("h1", "h2", "h3", "h4", "figcaption", "td", "th", "p", "li"):
            if tag == "li" and self.buf and self.buf.strip():
                self._emit(self._flush(), True)
            if tag in ("td", "th", "li") or self.buf is None:
                self.buf = ""
            if tag == "h2" and a.get("id"):
                self.out.append((f'<a id="{a["id"]}"></a>', False))
        elif tag in ("ul", "ol"):
            self.lists.append([tag, 0])
        elif tag == "tr":
            self.row = []
        elif tag == "div" and "box" in (a.get("class") or ""):
            self.quote = True
        elif tag == "img":
            self.out.append((f"![{a.get('alt', '')}]({a['src']})", False))
        elif tag == "br" and self.buf is not None:
            self.buf += "\x00"
        elif self.buf is not None:
            if tag == "a":
                self.href = a.get("href", "")
                self.buf += "["
            elif tag == "span" and "rank" in (a.get("class") or ""):
                self.buf += "\x01"
            else:
                self.buf += {"b": "**", "i": "*", "code": "`", "kbd": "<kbd>", "span": " *("}.get(tag, "")

    def handle_endtag(self, tag):
        if tag in ("h1", "h2", "h3", "h4"):
            text = self._flush()
            self._emit(f"**{text}**" if tag == "h4" else "#" * int(tag[1]) + " " + text)
        elif tag == "figcaption":
            self._emit(f"*{self._flush().replace('*', '')}*")
        elif tag == "p":
            if self.row is None and not (self.lists and self.buf is None):
                self._emit(self._flush())
        elif tag == "li":
            kind = self.lists[-1]
            kind[1] += 1
            self._emit("   " * (len(self.lists) - 1) + (f"{kind[1]}. " if kind[0] == "ol" else "- ") + self._flush().strip(), True)
        elif tag in ("ul", "ol"):
            self.lists.pop()
            self.out.append(("", False))
        elif tag in ("td", "th"):
            self.row.append(re.sub(r"\s+", " ", self._flush()).strip().replace("|", "\\|").replace("\x00", "<br>"))
        elif tag == "tr":
            self.rows.append(self.row)
            self.row = None
        elif tag == "table":
            head, *body = self.rows
            lines = [head, ["---"] * len(head)] + body
            self.out.append(("\n".join("| " + " | ".join(r) + " |" for r in lines), False))
            self.rows = []
        elif tag == "div":
            self.quote = False
            self.out.append(("", False))
        elif self.buf is not None:
            if tag == "a":
                self.buf += f"]({self.href})"
            elif tag == "span":
                self.buf = self.buf.replace("\x01", "", 1) + ". " if "\x01" in self.buf else self.buf + ")*"
            else:
                self.buf += {"b": "**", "i": "*", "code": "`", "kbd": "</kbd>"}.get(tag, "")

    def handle_data(self, data):
        if self.buf is not None:
            code = self.buf.count("`") % 2
            self.buf += data if code else escape(data, quote=False).replace("&amp;", "&").replace("*", "\\*")
        elif data.strip():
            self.buf = data

    def text(self):
        text, before = "", None
        for chunk, tight in self.out:
            quoted = chunk.startswith("> ")
            if before is not None:
                gap = "\n" if tight and before[1] else ("\n>\n" if quoted and before[0] else "\n\n")
                text += gap
            text += chunk
            before = (quoted, tight) if chunk else (False, False)
        return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"


def build_markdown(src=ROOT / "docs" / "guide_source.html", out_dir=ROOT / "docs"):
    """2.52.0 — guide lisible sur GitHub, en français et en anglais, tiré de la même source."""
    html = Path(src).read_text(encoding="utf-8").replace("{{version}}", SOFTWARE_VERSION)
    html = re.sub(r"\{\{img:([\w-]+)\}\}", r"img/\1.jpg", html)
    html = re.sub(r"\{\{svg:([\w-]+)\}\}", r'<img src="img/schema_\1.svg" alt="Schéma">', html)
    for name, svg in SVGS.items():
        (Path(out_dir) / "img" / f"schema_{name}.svg").write_text(svg.replace("<svg ", '<svg style="background:#fff" ', 1), encoding="utf-8", newline="\n")
    written = []
    for lang, name, other in (("fr", "GUIDE.md", "[English version](GUIDE_EN.md)"), ("en", "GUIDE_EN.md", "[Version française](GUIDE.md)")):
        part = re.search(rf'<section data-lang="{lang}">(.*?)</section>', html, re.S).group(1)
        part = re.sub(r'<nav class="toc">(.*?)</nav>', lambda m: "<ul>" + re.sub(r"(<a .*?</a>)", r"<li>\1</li>", m.group(1), flags=re.S) + "</ul>", part, flags=re.S)
        md = _Markdown()
        md.feed(part)
        f = Path(out_dir) / name
        f.write_text(f"<!-- Fichier produit par outils/construire_guide.py : modifier docs/guide_source.html -->\n{other}\n\n{md.text()}", encoding="utf-8", newline="\n")
        written.append(f)
    return written


if __name__ == "__main__":
    for p in [build()] + build_markdown():
        print(p, f"{p.stat().st_size // 1024} Ko")
