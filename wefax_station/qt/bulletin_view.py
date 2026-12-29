"""Lecture du bulletin météo (2.20.4) : le texte compilé, mis en page pour être compris d'un coup d'œil.

F4NMK (02/12) : « trop dense, demande un gros effort pour comprendre ». Le texte reste celui que l'on enregistre,
copie, envoie par Winlink ou met dans le rapport ADRASEC (il doit passer sur une liaison texte). Cette vue le
met en forme ligne par ligne, sans rien perdre ni inventer :
* la synthèse « EN BREF » devient un bandeau coloré du niveau du jour ;
* chaque jauge ■■□□ 2/4 devient une jauge colorée (vert, jaune, orange, rouge) ;
* les titres de partie deviennent des intertitres, les zones des fiches lisibles, les avis ⚠ ressortent en rouge ;
* la part « lisible » des bulletins utilisés est colorée selon sa qualité ;
* la légende « LECTURE » devient une légende des quatre niveaux.
Une ligne que la vue ne reconnaît pas est affichée telle quelle.
"""

import html
import re

LEVEL_COLORS = {1: "#22c55e", 2: "#eab308", 3: "#f97316", 4: "#ef4444"}
VIGILANCE_COLORS = {"ROUGE": ("#b91c1c", "#ffffff"), "ORANGE": ("#f97316", "#1c1006"), "JAUNE": ("#facc15", "#1c1600"),
                    "VERTE": ("#166534", "#ffffff")}
LEVEL_WORDS = {1: "pas de danger", 2: "prudence", 3: "danger petites unités", 4: "danger important"}
THEMES = {
    "standard": dict(text="#e2e8f0", muted="#94a3b8", head="#7dd3fc", card="#111c2e", line="#1e293b", accent="#38bdf8"),
    "radioamateur": dict(text="#e6e1d6", muted="#9aa3aa", head="#ffb238", card="#22272a", line="#3a4146",
                         accent="#ffb238"),
}

_GAUGE = re.compile(r"([■□]{4})(?:\s*([1-4])/4)?")
_PCT = re.compile(r"(\d{1,3}) % lisible")
_HEADING = re.compile(r"^[A-ZÀ-ÖØ-Ý0-9][A-ZÀ-ÖØ-Ý0-9 ,.'’/\-–—()]{3,90}$")
_LETTER_HEAD = re.compile(r"^[A-D]\. [A-ZÀ-ÖØ-Ý]")
_HEAD_PAREN = re.compile(r"^([A-ZÀ-ÖØ-Ý][A-ZÀ-ÖØ-Ý0-9 '’/\-–—,.]{5,80}?)\s*[—-]?\s*(\([^)]*\))\s*$")
ACRONYMS = {"WEFAX", "RTTY", "DWD", "NAVTEX", "UTC", "ADRASEC", "CROSS", "H", "GRIB", "ZCZC", "NNNN", "CI-V", "SNR"}


def nice_heading(s):
    """« A. CARTES WEFAX REÇUES » → « A. Cartes WEFAX reçues » (sigles gardés en capitales)."""
    words = []
    for w in s.split(" "):
        core = w.strip("()[],.;:")
        keep = core in ACRONYMS or any(c.isdigit() for c in core) or (len(core) <= 2 and w.endswith("."))
        words.append(w if keep else w.lower())
    out = " ".join(words)
    m = re.match(r"^([A-Z0-9]{1,2}\. )", out)  # « A. », « 3. » : la majuscule va au mot qui suit
    i = next((k for k, c in enumerate(out) if c.isalpha() and (not m or k >= len(m.group(1)))), None)
    return out if i is None else out[:i] + out[i].upper() + out[i + 1:]
_KEY = re.compile(r"^([A-ZÀ-ÖØ-Ý][A-ZÀ-ÖØ-Ý '’/\-]{3,60}(?: \([^)]{1,40}\))?) ?: (.+)$")


def gauge_level(text):
    """Niveau 1-4 d'une jauge « ■■□□ » (nombre de cases pleines)."""
    m = _GAUGE.search(text or "")
    return m.group(1).count("■") if m else None


def _gauge_html(m):
    filled = m.group(1).count("■")
    color = LEVEL_COLORS.get(filled, "#94a3b8")
    out = (f"<span style='color:{color}; font-size:13pt;'>{'■' * filled}</span>"
           f"<span style='color:#475569; font-size:13pt;'>{'■' * (4 - filled)}</span>")
    if m.group(2):
        out += f" <b style='color:{color};'>{m.group(2)}/4</b>"
    return out


def _inline(text, th):
    """Échappe le texte puis colore jauges, pourcentages lisibles et avis."""
    t = html.escape(text)
    t = _GAUGE.sub(_gauge_html, t)

    def pct(m):
        v = int(m.group(1))
        c = "#22c55e" if v >= 70 else ("#eab308" if v >= 40 else "#ef4444")
        return f"<b style='color:{c};'>{v} %</b> lisible"

    t = _PCT.sub(pct, t)
    t = t.replace("⚠", "<b style='color:#ef4444;'>⚠</b>")
    t = re.sub(r"\b(ILLISIBLE|COUP DE VENT|TEMPÊTE|AVIS DE GRAND FRAIS)\b", r"<b style='color:#f97316;'>\1</b>", t)
    return t


def legend_html(th):
    cells = "".join(
        f"<td style='padding:2px 10px 2px 0;'><span style='color:{c}; font-size:13pt;'>{'■' * n}</span>"
        f"<span style='color:#475569; font-size:13pt;'>{'■' * (4 - n)}</span> "
        f"<span style='color:{th['muted']};'>{n}/4 {LEVEL_WORDS[n]}</span></td>"
        for n, c in LEVEL_COLORS.items()
    )
    return (f"<table style='margin-top:6px;'><tr>{cells}</tr></table>"
            f"<p style='color:{th['muted']}; font-size:9pt;'>Vent en Beaufort : 4 ≈ 25 km/h, 7 ≈ 55 km/h, 8 et "
            "plus = coup de vent. Repère calculé par l'application, ce n'est pas une vigilance officielle "
            "(Météo-France, CROSS).</p>")


def essential_html(lines, th):
    """2.51.0 — L'ESSENTIEL : le niveau en grand, puis une ligne par réponse (question à gauche, réponse à droite)."""
    level_line = next((x for x in lines[1:] if _GAUGE.search(x)), "")
    lvl = gauge_level(level_line)
    color = LEVEL_COLORS.get(lvl, "#94a3b8")
    out = []
    vig = next((x for x in lines if x.startswith("Vigilance officielle : ")), "")
    if vig:
        bg, fg = next((v for k, v in VIGILANCE_COLORS.items() if k in vig.upper()), ("#334155", "#f8fafc"))
        out.append(f"<table width='100%' cellpadding='10' style='margin-top:8px;'><tr><td style='background-color:{bg}; "
                   f"color:{fg}; font-size:13pt;'><b>Vigilance officielle</b> — {html.escape(vig.split(' : ', 1)[1])}</td></tr></table>")
    verdict, _sep, when = _GAUGE.sub("", level_line).strip().partition(" — ")
    head = lines[0].replace("L'ESSENTIEL", "").strip(" —")
    out.append(f"<table width='100%' cellpadding='14' style='margin-top:8px;'><tr><td width='10' style='background-color:{color};'></td>"
               f"<td style='background-color:{th['card']};'><span style='font-size:10pt; color:{th['muted']};'>"
               f"{html.escape(' · '.join(x for x in (when.capitalize(), head) if x))}</span><br>")
    if lvl:
        out.append(f"<span style='font-size:22pt; font-weight:bold; color:{color};'>{html.escape(verdict)}</span>&nbsp;&nbsp;"
                   f"{_gauge_html(_GAUGE.search(level_line))}")
    else:
        out.append("<span style='font-size:16pt; font-weight:bold;'>Pas de prévision pour votre secteur</span>")
    rows = []
    for x in lines[1:]:
        if x in (vig, level_line):
            continue
        if x.startswith("Conseil : "):
            out.append(f"<br><span style='font-size:12pt;'>{html.escape(x[10:11].upper() + x[11:])}</span>")
        elif x.startswith("⚠"):
            rows.append(f"<tr><td colspan='2' style='color:#fdba74; font-size:13pt;'><b>{html.escape(x)}</b></td></tr>")
        elif " : " in x and x.index(" : ") < 24:
            k, v = x.split(" : ", 1)
            big = "font-size:10pt; color:" + th["muted"] if k == "Confiance" else "font-size:13pt"
            rows.append(f"<tr><td style='color:{th['head']}; font-size:11pt; white-space:nowrap;'>{html.escape(k)}</td>"
                        f"<td width='100%' style='{big};'>{_inline(v[:1].upper() + v[1:], th)}</td></tr>")
        else:
            rows.append(f"<tr><td colspan='2' style='font-size:13pt;'>{_inline(x, th)}</td></tr>")
    out.append("</td></tr></table>")
    if rows:
        out.append("<table width='100%' cellpadding='7' style='margin-top:8px; margin-bottom:8px;'>" + "".join(rows) + "</table>")
    return "".join(out)


def bulletin_html(text, mode="standard"):
    """Bulletin compilé (texte) → HTML pour un QTextBrowser."""
    th = THEMES.get(mode, THEMES["standard"])
    lines = (text or "").replace("\r", "").split("\n")
    out = [f"<div style='color:{th['text']}; font-size:11pt;'>"]
    i = 0
    first = True
    in_list = False

    def close_list():
        nonlocal in_list
        if in_list:
            out.append("</table>")
            in_list = False

    while i < len(lines):
        raw = lines[i]
        line = raw.strip()
        i += 1
        if not line or set(line) <= {"=", "-"}:
            close_list()
            continue
        if first:  # titre du bulletin
            first = False
            out.append(f"<h1 style='color:{th['text']}; font-size:17pt; margin-bottom:2px;'>{html.escape(line)}</h1>")
            continue
        if line.startswith("Zone d'analyse"):
            out.append(f"<p style='color:{th['muted']}; font-size:9pt; margin-top:0;'>{html.escape(line)}</p>")
            continue
        if line.startswith("L'ESSENTIEL"):
            block = [line]
            while i < len(lines) and lines[i].strip():
                block.append(lines[i].strip())
                i += 1
            out.append(essential_html(block, th))
            continue
        if line == "DÉTAIL":
            close_list()
            out.append(f"<h2 style='color:{th['muted']}; margin-top:24px; margin-bottom:0;'>Détail</h2>")
            continue
        if "EN BREF" in line and _GAUGE.search(line):  # bandeau du niveau du jour
            close_list()
            lvl = gauge_level(line) or 1
            color = LEVEL_COLORS[lvl]
            head = _GAUGE.sub("", line).replace("EN BREF", "").strip(" —-:")
            where, _sep, verdict = head.rpartition(":")
            body = []
            while i < len(lines) and lines[i].startswith(" ") and lines[i].strip():
                body.append(html.escape(lines[i].strip()))
                i += 1
            out.append(
                f"<table width='100%' cellpadding='12' style='margin-top:10px; margin-bottom:6px;'>"
                f"<tr><td width='10' style='background-color:{color};'></td>"
                f"<td style='background-color:{th['card']};'>"
                f"<span style='font-size:9pt; color:{th['muted']};'>EN BREF — {html.escape(where.strip() or head)}</span><br>"
                f"<span style='font-size:18pt; font-weight:bold; color:{color};'>{html.escape(verdict.strip() or head)}</span>"
                f"&nbsp;&nbsp;{_gauge_html(_GAUGE.search(line))}<br>"
                + "<br>".join(body) + "</td></tr></table>"
            )
            continue
        if line.startswith(("LECTURE :", "COMMENT LIRE", "NIVEAUX —")):
            close_list()
            if line.startswith(("LECTURE :", "NIVEAUX —")):
                out.append(legend_html(th))
            continue
        if line.startswith(("•", "▸", "▪")) or (raw.startswith(" •") or raw.startswith("  •")):
            if not in_list:
                out.append("<table width='100%' cellspacing='0' cellpadding='4'>")
                in_list = True
            body = line.lstrip("•▸▪ ").strip()
            name, sep, rest = body.partition(" (")
            if sep and 2 < len(name) < 40 and not _GAUGE.search(name):  # nom de la zone en gras
                item = f"<b>{_inline(name, th)}</b> ({_inline(rest, th)}"
            else:
                item = _inline(body, th)
            subs = []
            while i < len(lines) and lines[i].startswith("   ") and lines[i].strip() and not lines[i].strip().startswith(("•", "▸")):
                subs.append(_inline(lines[i].strip(), th))
                i += 1
            lvl = gauge_level(line) or (gauge_level(" ".join(lines[i - len(subs):i])) if subs else None)
            bar = LEVEL_COLORS.get(lvl, th["line"])
            sub_html = "".join(f"<br><span style='color:{th['muted']};'>{s}</span>" for s in subs)
            out.append(f"<tr><td width='4' style='background-color:{bar};'></td>"
                       f"<td style='padding-left:8px;'>{item}{sub_html}</td></tr>")
            continue
        close_list()
        hp = _HEAD_PAREN.match(line)
        if hp and not _GAUGE.search(line):  # « CE QUI VOUS CONCERNE (moins de 500 km ; …) »
            out.append(f"<h3 style='color:{th['head']}; margin-top:16px; margin-bottom:4px;'>"
                       f"{html.escape(nice_heading(hp.group(1).strip(' —-')))} "
                       f"<span style='color:{th['muted']}; font-size:9pt; font-weight:normal;'>"
                       f"{html.escape(hp.group(2))}</span></h3>")
            continue
        m = _KEY.match(line)
        if _LETTER_HEAD.match(line) or (_HEADING.match(line) and not _GAUGE.search(line) and not m):
            out.append(f"<h3 style='color:{th['head']}; margin-top:16px; margin-bottom:4px;'>"
                       f"{html.escape(nice_heading(line) if line.isupper() and len(line) > 3 else line)}</h3>")
            continue
        if m:
            key, rest = m.group(1), m.group(2)
            out.append(f"<p style='margin-top:10px;'><b style='color:{th['head']};'>"
                       f"{html.escape(nice_heading(key))}</b><br>{_inline(rest, th)}</p>")
            continue
        out.append(f"<p style='margin-top:4px; margin-bottom:4px;'>{_inline(line, th)}</p>")
    close_list()
    out.append("</div>")
    return "".join(out)
