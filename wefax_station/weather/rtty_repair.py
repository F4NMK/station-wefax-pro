"""Réparation prudente des tableaux de prévisions DWD reçus en RTTY, et mesure honnête de leur lisibilité.

2.8.6 — retour de la nuit du 16 au 17/11 (DDH7, prévision 5 jours Méditerranée) : un tiers des lignes
était illisible, dont tout le golfe du Lion, mais le fichier était noté « 99 % [A] » et le rapport
concluait qu'aucune prévision ne concernait Le Cannet. Ce module :

1. recolle les lignes coupées en deux par un retour chariot parasite ;
2. corrige les erreurs typiques de l'ITA2 : un caractère d'inversion lettres/chiffres perdu transforme
   « WE 18. 00Z » en « 23 18. 00TC ». La correspondance lettres <-> chiffres est celle du clavier
   télétype (Q=1, W=2, E=3, R=4, T=5, Y=6, U=7, I=8, O=9, P=0) ;
3. reconstitue le jour, la date et l'heure d'une échéance d'après la ligne précédente et la suivante
   (les échéances se suivent de 12 h, ou de 6 h dans le programme allemand) ;
4. n'invente jamais une valeur de vent ou de mer : une ligne dont la force ou la mer reste illisible
   est retirée et comptée comme manquante ;
5. remplace un en-tête de point illisible par un repère « POINT ILLISIBLE » (ou par le point connu le plus
   proche du nom reçu) pour que ses échéances ne soient plus attribuées au point précédent ;
6. renvoie la proportion réelle de lignes lisibles et la liste des points incomplets.
"""

import difflib
import re

# ITA2 : même touche, rangée lettres / rangée chiffres (clavier télétype)
_L2F = {"Q": "1", "W": "2", "E": "3", "R": "4", "T": "5", "Y": "6", "U": "7", "I": "8", "O": "9", "P": "0"}
_F2L = {v: k for k, v in _L2F.items()}
_F2L.update({"-": "A", ":": "C", "$": "D", "!": "F", "&": "G", "#": "H", "(": "K", ")": "L", ".": "M",
             ",": "N", "'": "S", "/": "X", "=": "V", "+": "Z", "?": "B"})

DAY_EN = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]
DAY_DE = ["MO", "DI", "MI", "DO", "FR", "SA", "SO"]

STEP = re.compile(
    r"^\s*([A-Z]{2,3})\s+(\d{1,2})\.\s+(\d{2})Z:\s*([A-Z]{1,3}(?:-[A-Z]{1,3})?|VAR|---)\s+(\d{1,2}(?:-\d{1,2})?)\s+"
    r"(?:(\d{1,2}(?:-\d{1,2})?)\s+)?(\d{1,2}(?:\.\d)?)\s*M\b\s*([A-Z ]*?)\s*(?://|$)"
)
POINT = re.compile(
    r"^\s*[^A-Z0-9]{0,2}([A-Z0-9][A-Z0-9 .\-/?]{2,30}?)\s*\((\d{1,2}\.\d)\s*([NS])\s+(\d{1,3}\.\d)\s*([EW])\)"
)
_NAME_POS = re.compile(r"^\s*(\d{2})N\s+(\d{1,3})([EW])\b")
UNREADABLE = "### POINT ILLISIBLE"
LOST = "### LIGNE ABIMEE "  # 2.55.0 — échéance illisible laissée à sa place, pour la lecture (keep_lost)

# Points de prévision du DWD (relevés dans les bulletins reçus). Sert uniquement quand les coordonnées
# d'un en-tête sont illisibles : le nom reçu est rapproché d'un nom connu (ressemblance ≥ 0,75).
KNOWN_POINTS = {
    "GOLFE-LION": (42.5, 4.5),
    "MALLORCA-SE": (39.2, 3.5),
    "LIGURIAN SEA": (43.5, 8.4),
    "CORS/SARD.-W": (41.3, 7.5),
    "TYRRHENIAN SEA-N": (41.4, 11.2),
    "ADRIA-N": (44.1, 14.0),
    "ADRIA-C": (42.9, 15.4),
    "ADRIA-S": (41.6, 17.7),
    "BOOT-S": (37.7, 17.0),
    "IONIAN SEA-S": (37.0, 19.0),
    "AEGEAN SEA-N": (39.0, 25.0),
    "AEGEAN SEA-S": (36.0, 25.4),
    "RHODES/CYPR": (34.9, 30.6),
    "BLACKSEA-W": (43.3, 30.8),
    "BLACKSEA-E": (43.6, 35.3),
    "BAY OF BISCAY": (46.4, -5.7),
    "BAY OF BISCAY-N": (45.3, -7.9),
    "FINISTERRE": (43.5, -9.8),
    "SOLE": (48.0, -6.1),
    "THAMSE": (52.0, 2.8),
    "ENGL. CHANNEL-E": (50.3, 0.0),
    "ENGL. CHANNEL-W": (49.5, -3.7),
    "DOGGER": (55.2, 1.8),
    "FISHER": (57.0, 6.2),
    "FORTIES": (57.3, 1.2),
    "UTSIRA-SOUTH": (58.3, 5.4),
    "UTSIRA-NORTH": (60.0, 4.5),
    "VIKING": (59.8, 1.9),
    "SKAGERRAK": (58.3, 9.8),
    "WEST.O.IRELAND": (54.0, -13.9),
    "SOUTH.O.IRELAND": (50.9, -7.8),
    "ISLE.O.MAN-S": (53.5, -5.3),
    "WEST.O.GIBR.": (35.0, -10.0),
    "AZOREN-NW": (40.0, -30.0),
    "AZOREN-SE": (37.5, -25.0),
    "CANARIAS-E": (32.0, -12.0),
    "LA PALMA-N": (29.0, -18.0),
    "MADEIRA-N": (34.0, -17.0),
}


# 2.49.0 — autres points relevés dans les bulletins reçus chez F4NMK (25 au 29/12) : servent à retrouver un nom abîmé
# d'après ses coordonnées, quand elles sont lisibles
OTHER_POINTS = (
    ("BAY OF BISCAY", 45.5, -2.9), ("BISKAYA", 45.5, -2.9), ("BISKAYA-W", 45.3, -7.9), ("SOLE", 49.3, -10.0),
    ("SW.O.IRELAND", 51.0, -13.0), ("ALBORAN", 36.0, -3.3), ("PALOS", 37.0, -0.4), ("IBIZA-W", 39.0, 0.7),
    ("MALLORCA-SE", 39.2, 3.7), ("MALLORCA-N", 41.0, 2.9), ("GOLFE DU LION", 42.7, 4.5), ("GOLFE-LION", 42.7, 4.5),
    ("W OF CORSE/SARD.", 41.3, 7.5), ("TYRRHENIAN SEA", 41.4, 11.2), ("LIPARI ISLANDS-N", 38.8, 14.9),
    ("IONIAN SEA-N", 39.0, 19.0), ("TAURUS-W", 35.7, 30.0), ("TAURUS-E", 35.8, 33.2), ("SW-GREENLAND", 60.3, -50.0),
    ("SE-GREENLAND", 61.2, -38.5), ("CAPE FARVEL", 58.1, -43.5), ("PENTL.-FARVEL1", 60.0, -15.0),
    ("PENTL.-FARVEL2", 59.0, -21.7), ("PENTL.-FARVEL3", 60.5, -31.2), ("AREA 51", 52.1, -15.1), ("AREA 56", 57.4, -15.7),
)


def name_at(name, lat, lon):
    """Nom à retenir pour un point aux coordonnées lisibles : le nom reçu s'il est connu à cet endroit ou si l'endroit est
    inconnu ; sinon le nom connu de cet endroit, même si le nom reçu est illisible (« 8869-E » à 32N 12W = CANARIAS-E)."""
    here = [n for n, (a, b) in KNOWN_POINTS.items() if abs(a - lat) < 0.06 and abs(b - lon) < 0.06]
    here += [n for n, a, b in OTHER_POINTS if abs(a - lat) < 0.06 and abs(b - lon) < 0.06 and n not in here]
    if not here or name in here or _NAME_POS.match(name):
        return name
    return max(here, key=lambda n: difflib.SequenceMatcher(None, name, n).ratio())


def _letters(tok, keep="-"):
    return "".join(c if c in keep else _F2L.get(c, c) for c in tok)


def _figures(tok):
    return "".join(_L2F.get(c, c) for c in tok)


def _looks_like_step(line):
    u = line.upper()
    return bool(
        re.search(r"\d{1,2}\s*\.?\s*(00|06|12|18)\s*[Z:]", u)
        or re.search(r"\bM\s*/[/9.]", u)
        or re.match(r"^\s*(MO|TU|WE|TH|FR|SA|SU|DI|MI|DO|SO)\s+\S+\.", u)
    )


def _looks_like_header(line):
    u = line.upper()
    return bool(
        "SST" in u
        or "WT:" in u
        or re.search(r"\(\s*\d{1,2}[.,:\-=]?\S{0,2}\s*[NSEW]", u)
        or re.search(r"\d\.\d\s*[EW]\)", u)
    ) and not STEP.match(u)


def _valid_step(m):
    if m is None:
        return False
    day, date, hour, d, bft, gust, sea, _wx = m.groups()
    if day not in DAY_EN and day not in DAY_DE:
        return False
    if not (1 <= int(date) <= 31) or hour not in ("00", "06", "12", "18"):
        return False
    b = [int(v) for v in bft.split("-")]
    g = [int(v) for v in gust.split("-")] if gust else []
    if max(b) > 12 or (g and (max(g) > 12 or max(g) < max(b))) or float(sea) > 16:
        return False
    return _coherent(d, b, g, sea)


_ROSE = {"N": 0, "NE": 1, "NO": 1, "E": 2, "O": 2, "SE": 3, "SO": 3, "S": 4, "SW": 5, "W": 6, "NW": 7}


def _coherent(d, bft, gust, sea):
    """Règles des tableaux du DWD, vérifiées sur 1 149 échéances reçues du 23 au 30/12 : secteurs voisins (« SW-W »), force « 4 »,
    « 4-5 » ou « 0-2 », mer par pas de 0,5 m, rafales toujours données à partir de force 6. Une ligne qui les enfreint contient
    un chiffre faux (« 1.9 M », « 8-2 ») ou a perdu ses rafales : illisible."""
    if d not in ("VAR", "---"):
        parts = d.split("-")
        if any(p not in _ROSE for p in parts):
            return False
        if len(parts) == 2 and (_ROSE[parts[0]] - _ROSE[parts[1]]) % 8 not in (1, 7):
            return False
    for r in (bft, gust):
        if len(r) == 2 and r[1] - r[0] != 1 and r != [0, 2]:
            return False
    if float(sea) * 2 != int(float(sea) * 2):
        return False
    # force 6 et plus sans rafales : gardée si la mer va avec (taire un vent fort serait pire), sauf « force 8, mer 13 m »
    return max(bft) < 6 or bool(gust) or 0.25 * max(bft) <= float(sea) <= max(bft)


def _days_for(day):
    return DAY_DE if day in ("DI", "MI", "DO", "SO") else DAY_EN


def _next_slot(prev, delta_h):
    day, date, hour = prev
    days = _days_for(day)
    h = int(hour) + delta_h
    d_idx = days.index(day) if day in days else 0
    while h >= 24:
        h -= 24
        date += 1
        d_idx = (d_idx + 1) % 7
    # fin de mois : la date repart à 1 (assez rare pour qu'une erreur reste visible : ligne non réparée)
    if date > 31:
        date = 1
    return days[d_idx], date, f"{h:02d}"


def _repair_rest(rest):
    """Direction + force + [rafales] + mer, après « HHZ: »."""
    toks = rest.replace("//", " ").replace("/9", " ").split()
    toks = [t for t in toks if t not in ("M", ".", "./")]
    if not toks:
        return None
    d = _letters(toks[0].strip(":"))
    if d.startswith("-"):
        return None  # direction tronquée (« -SW ») : jamais devinée
    nums = []
    for t in toks[1:]:
        t = _figures(t)
        if t.endswith("M") and re.fullmatch(r"\d{1,2}(\.\d)?M", t):
            t = t[:-1]
        if not re.fullmatch(r"\d{1,2}(?:-\d{1,2})?|\d{1,2}\.\d", t):
            return None
        nums.append(t)
    if len(nums) not in (2, 3):
        return None
    return d, nums


def _matching_slot(day, date, hour, expected, delta=12):
    """Échéance attendue compatible avec ce qui est lisible, ou l'une des trois suivantes (lignes perdues). Sinon None.

    Avant : l'échéance attendue était imposée même quand l'heure se lisait et la contredisait (« UA  2= 00Z: » après une ligne
    perdue était rangée à 12 h). Un seul des trois champs peut être faux, et seulement si les deux autres concordent."""
    slot = expected
    for k in range(4):
        seen = (
            (day == slot[0]) if day in (DAY_EN + DAY_DE) else None,
            (int(date) == slot[1]) if date.isdigit() and 1 <= int(date) <= 31 else None,
            (hour == slot[2]) if hour in ("00", "06", "12", "18") else None,
        )
        bad = seen.count(False)
        if bad == 1 and seen[2] is False and seen.count(True) == 2:
            return slot[0], slot[1], hour  # jour et date concordent : l'heure lue fait foi (le pas peut être de 6 h)
        if (bad == 0 and (k == 0 or seen.count(True) >= 2)) or (k == 0 and bad == 1 and seen.count(True) == 2):
            return slot
        slot = _next_slot(slot, delta)
    return None


def repair_line(line, expected=None, delta=12):
    """Ligne d'échéance réparée (format DWD) ou None. `expected` = (jour, date, heure) attendu."""
    s = re.sub(r"\s+", " ", line.upper().strip())
    m = STEP.match(s)
    if _valid_step(m):
        slot = _matching_slot(m.group(1), m.group(2), m.group(3), expected, delta) if expected else None
        if slot is not None and (slot[0], int(slot[1])) != (m.group(1), int(m.group(2))):
            # « FR  2. 00Z » reçu après « TH 31. 12Z » : jour et date se contredisent, la suite tranche (30/12, 47N 15W)
            s = f"{slot[0]} {int(slot[1])}. {slot[2]}Z:" + s.split("Z:", 1)[1]
        return s
    # « JJ DD. HHZ: reste » avec des champs abîmés
    mm = re.match(r"^(\S{0,3})\s*(\S{1,3}?)\s*[.,]?\s+(\S{2,3}?)[ZTC):]*:?\s+(.*)$", s)
    if not mm:
        mm = re.match(r"^(\S{1,3})\s+(\S{1,3})\.\s*(\S{2})\S*\s+(.*)$", s)
    if not mm:
        return None
    day, date, hour, rest = mm.groups()
    day, date, hour = _letters(day)[:2], _figures(date).strip("."), _figures(hour)[:2]
    if expected is not None:
        slot = _matching_slot(day, date, hour, expected, delta)
        if slot is None:
            return None
        day, date, hour = slot[0], str(slot[1]), slot[2]
    if not (date.isdigit() and hour.isdigit() and day in (DAY_EN + DAY_DE)):
        return None
    r = _repair_rest(rest)
    if r is None:
        return None
    d, nums = r
    sea = nums[-1]
    bft = nums[0]
    gust = nums[1] if len(nums) == 3 else ""
    cand = f"{day} {int(date):02d}. {hour}Z: {d} {bft} " + (f"{gust} " if gust else "") + f"{sea} M //"
    m = STEP.match(cand)
    return cand if _valid_step(m) else None


_LOOSE_POS = re.compile(r"(\d{2}\.\d)\s*([NS])[^0-9.]{1,6}(\d{1,3}\.\d)\s*([EW])\b")


def _header_at(line):
    """2.49.0 — en-tête au nom ou à la ponctuation abîmés, mais aux coordonnées lisibles, d'un point connu. Sinon None."""
    m = _LOOSE_POS.search(line)
    if not m:
        return None
    lat = float(m.group(1)) * (1 if m.group(2) == "N" else -1)
    lon = float(m.group(3)) * (1 if m.group(4) == "E" else -1)
    name = name_at("?", lat, lon)
    if name == "?":
        return None
    name = name_at(re.split(r"\(|SST|WT:", line)[0].strip(" .:"), lat, lon)
    sst = re.search(r"(?:SST|WT):\s*(\d{1,2})\s*C", line)
    return (f"{name} ({m.group(1)}{m.group(2)} {m.group(3)}{m.group(4)})" + (f" SST: {sst.group(1)} C" if sst else ""), name)


def _header_fix(line):
    """En-tête de point abîmé : point connu le plus ressemblant, sinon repère « illisible »."""
    up = line.upper()
    name = re.split(r"\(|SST|WT:", up)[0].strip(" .:")
    name = name.replace("?", "-").lstrip(")(#&,.' ")
    pos = _NAME_POS.match(name)
    if pos:  # point nommé par sa position (« 38N 16W ») : les coordonnées sont dans le nom
        lat, lon = float(pos.group(1)), float(pos.group(2)) * (1 if pos.group(3) == "E" else -1)
        nm = f"{pos.group(1)}N {pos.group(2)}{pos.group(3)}"
        return f"{nm} ({lat:.1f}N {abs(lon):.1f}{pos.group(3)})", nm
    best = difflib.get_close_matches(name, list(KNOWN_POINTS), n=1, cutoff=0.75)
    if best:
        lat, lon = KNOWN_POINTS[best[0]]
        sst = re.search(r"(?:SST|WT):\s*(\d{1,2})\s*C", up)
        return (
            f"{best[0]} ({abs(lat):.1f}{'N' if lat >= 0 else 'S'} {abs(lon):.1f}{'E' if lon >= 0 else 'W'})"
            + (f" SST: {sst.group(1)} C" if sst else ""),
            best[0],
        )
    return UNREADABLE, None


def repair_bulletin(text, keep_lost=False):
    """(texte réparé, rapport). Le texte réparé ne contient que des lignes vérifiées ; keep_lost : les échéances illisibles y
    restent, précédées de LOST (traduction à lire, jamais la synthèse)."""
    raw = [ln.rstrip() for ln in (text or "").replace("\r", "\n").split("\n")]
    # 1. recollage : « TH 19. 12Z: SW-W 4-5 » + « 1.5 M // »
    lines = []
    for ln in raw:
        if not ln.strip():
            continue
        if (
            lines
            and re.fullmatch(r"\s*[#&,]?\s*\d{1,2}(\.\d)?\s*M\s*//\s*", ln)
            and not lines[-1].rstrip().endswith("//")
        ):
            lines[-1] = lines[-1].rstrip() + " " + ln.strip()
            continue
        lines.append(ln)

    out, report = [], {"step_lines": 0, "ok": 0, "fixed": 0, "dropped": 0, "headers_fixed": [],
                       "headers_lost": 0, "points": {}}
    cur = None
    in_table = False
    prev = None  # (jour, date, heure)
    delta = 12
    pending = []  # lignes illisibles en attente (la ligne suivante peut fixer la séquence)

    def flush_pending():
        report["dropped"] += len(pending)
        if cur is not None:
            report["points"][cur]["missing"] += len(pending)
        if keep_lost:
            out.extend(LOST + x for x in pending)
        pending.clear()

    for ln in lines:
        up = ln.upper().strip()
        pm = POINT.match(up)
        if pm:
            flush_pending()
            cur = name_at(pm.group(1).strip().replace("?", "-"),
                          float(pm.group(2)) * (1 if pm.group(3) == "N" else -1),
                          float(pm.group(4)) * (1 if pm.group(5) == "E" else -1))
            report["points"].setdefault(cur, {"ok": 0, "missing": 0})
            prev = None
            in_table = True
            sst = re.search(r"(?:SS[TO0]|WT|ST):\s*(\d{1,2})\s*C", up)
            out.append(
                f"{cur} ({pm.group(2)}{pm.group(3)} {pm.group(4)}{pm.group(5)})"
                + (f" SST: {sst.group(1)} C" if sst else "")
            )
            continue
        if _looks_like_header(up) and not _looks_like_step(up):
            flush_pending()
            in_table = True
            fixed, name = _header_at(up) or _header_fix(up)
            out.append(fixed)
            if name:
                report["headers_fixed"].append(name)
                cur = name
                report["points"].setdefault(cur, {"ok": 0, "missing": 0, "approx_position": True})
            else:
                report["headers_lost"] += 1
                cur = None
            prev = None
            continue
        if not _looks_like_step(up):
            if not re.search(r"[A-Z]{3,}", up) or re.match(r"^[\W\d]+$", up):
                continue  # bruit pur
            if re.match(r"^\s*(ZCZC|NNNN|[A-Z]{4}\d{2}\s+[A-Z]{4}\s+\d{6})", up):
                flush_pending()
                cur, prev, in_table = None, None, False
                out.append(up)
                continue
            if in_table:
                report["noise_lines"] = report.get("noise_lines", 0) + 1
                continue  # ligne abîmée au milieu d'un tableau : ni échéance, ni en-tête
            flush_pending()
            out.append(up)
            continue
        report["step_lines"] += 1
        expected = _next_slot(prev, delta) if prev else None
        s = repair_line(up, expected, delta)
        if s is None and expected is None:
            pending.append(up)
            continue
        if s is None:
            pending.append(up)
            prev = expected  # la séquence continue malgré la ligne perdue
            continue
        m = STEP.match(s)
        slot = (m.group(1), int(m.group(2)), m.group(3))
        if prev is not None and (slot[1], slot[2]) != (expected[1], expected[2]):
            # nouvelle série sans en-tête lisible : on ne l'attribue pas au point précédent
            if (slot[1], int(slot[2])) < (prev[1], int(prev[2])) and abs(slot[1] - prev[1]) < 20:
                flush_pending()
                out.append(UNREADABLE)
                report["headers_lost"] += 1
                cur = None
            else:
                gap = (slot[1] - prev[1]) * 24 + int(slot[2]) - int(prev[2])
                if gap in (6, 12):  # 24 h : une ligne perdue, pas un changement de pas
                    delta = gap
        if pending:
            flush_pending()
        out.append(s + " //" if not s.endswith("//") else s)
        if s == re.sub(r"\s+", " ", up):
            report["ok"] += 1
        else:
            report["fixed"] += 1
        if cur is not None:
            report["points"][cur]["ok"] += 1
        prev = slot
    flush_pending()
    # point reçu sans aucune échéance lisible : ses échéances (autant que les autres points) sont manquantes
    oks = sorted(v["ok"] for v in report["points"].values() if v["ok"])
    typical = oks[len(oks) // 2] if oks else 0
    for v in report["points"].values():
        if v["ok"] == 0 and v["missing"] < typical:
            extra = typical - v["missing"]
            v["missing"] += extra
            report["step_lines"] += extra
            report["dropped"] += extra
    total = max(1, report["step_lines"])
    report["readable_pct"] = int(round(100 * (report["ok"] + report["fixed"]) / total))
    report["incomplete"] = sorted(
        n for n, v in report["points"].items() if v["missing"] and v["missing"] >= 0.3 * (v["ok"] + v["missing"])
    )
    return "\n".join(out), report


# ------------------------------------------------------------------------------------------------------------------
# 2.23.1 — inversion lettres / chiffres dans le TEXTE LIBRE (situation générale, avis, prévisions par zones)
#
# Un caractère d'inversion LTRS perdu fait imprimer les mots suivants dans la rangée des chiffres :
# « SEEWETTERBERICHT » arrive « '3323554?348:#5 ». La réparation des tableaux (plus haut) ne touchait pas la prose.
# Règles de sûreté, la copie brute (téléscripteur, archives) n'étant jamais modifiée :
# * seul un mot contenant un signe propre à la rangée des chiffres (' $ ! & # ( ) ? + =) est candidat : un nombre,
#   une heure, une position ou un groupe chiffré (que des chiffres, . , - / :) ne l'est jamais ;
# * il n'est remplacé que si sa version en lettres est un mot CONNU du vocabulaire météo du programme (traductions
#   anglaise et allemande, lieux, titres de bulletins) : rien n'est deviné.
_FIGS_ONLY = set("'$!&#()?+=")
_FIGS_ROW = set("0123456789-:$!&#'().,/=+?;")
_VOCAB = None
_BASE_WORDS = (
    "GALE STORM WARNING WARNINGS FORECAST SYNOPSIS SYNOPTIC GENERAL SITUATION WIND WINDS SEA SEAS SWELL LOW HIGH "
    "TROUGH RIDGE FRONT COLD WARM OCCLUSION PRESSURE MOVING EXPECTED BECOMING INCREASING DECREASING LOCALLY "
    "OCCASIONALLY LATER VISIBILITY GOOD MODERATE POOR FOG RAIN SHOWERS THUNDERSTORMS SQUALLS GUSTS NORTH SOUTH "
    "EAST WEST NORTHERLY SOUTHERLY EASTERLY WESTERLY VEERING BACKING ROUGH SLIGHT CALM ISSUED VALID UNTIL "
    "SEEWETTERBERICHT VORHERSAGE WETTERLAGE AUSSICHTEN STURM STURMWARNUNG STARKWIND WARNUNG WIND TIEF HOCH "
    "NORD SUED OST WEST SEEGANG SCHAUER BOEEN GEWITTER NEBEL REGEN DEUTSCHE BUCHT HERAUSGEGEBEN AMTLICHE "
    # 2.27.5 — mots courants des bulletins DWD en anglais (FQMM78 du 13/12 : « APPROX. » reçu « 1-0049/. »)
    "APPROX KNOTS KNOT NEAR FORCE SIGNIFICANT WAVE WAVES HEIGHT HEIGHTS BETWEEN OVER PART WATERS ADJACENT "
    "HEAVY VERY ISOLATED VARIOUS DIRECTIONS DIRECTION INITIALLY ADDITIONALLY FROM INTO WITH UNTIL "
    "MONDAY TUESDAY WEDNESDAY THURSDAY FRIDAY SATURDAY SUNDAY TODAY TONIGHT TOMORROW MORNING EVENING NIGHT "
    "MEDITERRANEAN WESTERN EASTERN CENTRAL NORTHERN SOUTHERN NORTHWESTERN NORTHEASTERN SOUTHWESTERN "
    "SOUTHEASTERN MISTRAL TRAMONTANE BORA SCIROCCO LEVANTE VISIBILITIES MAXIMUM MINIMUM"
)
# 2.27.5 — nombre, heure, position ou groupe chiffré plausible : jamais touché
_NUMERIC = re.compile(r"^[(\[]?[-+]?\d+(?:[.,:/\-]\d+)*[)\].,:;]*$")


def _vocabulary():
    """Mots connus (majuscules, 3 lettres et plus) tirés des tables de traduction du programme."""
    global _VOCAB
    if _VOCAB is None:
        words = set(_BASE_WORDS.split())
        try:
            from wefax_station.weather import marine_translate as _EN
            from wefax_station.weather import marine_translate_de as _DE

            for mod in (_EN, _DE):
                for name, val in vars(mod).items():
                    if name.startswith("__") or not isinstance(val, (dict, tuple, list, set, frozenset)):
                        continue
                    items = val.keys() if isinstance(val, dict) else val
                    for it in items:
                        if isinstance(it, str):
                            words.update(w for w in re.findall(r"[A-Z]{3,}", it.upper()))
        except Exception:  # vocabulaire de base seul : la réparation reste prudente
            pass
        words.update(re.findall(r"[A-Z]{3,}", " ".join(KNOWN_POINTS).upper()))
        _VOCAB = frozenset(words)
    return _VOCAB


def _shifted_word(tok, vocab):
    """Version en lettres d'un mot imprimé dans la rangée des chiffres, ou None.

    2.27.5 — aussi un mot sans signe propre aux chiffres, s'il n'a rien d'un nombre (« -0049/ » = APPROX : A est
    « - », P « 0 », R « 4 », O « 9 », X « / ») : il faut alors au moins 4 lettres et un mot connu ; un caractère
    parasite en tête peut être retiré (« 1-0049/. », bulletin FQMM78 du 13/12)."""
    if len(tok) < 3 or not all(c in _FIGS_ROW for c in tok):
        return None
    strong = any(c in _FIGS_ONLY for c in tok)
    if not strong and (_NUMERIC.match(tok) or len(tok) < 5):
        return None
    tries = [(tok, ""), (tok[:-1], tok[-1:])]  # ponctuation finale éventuelle (« GALE. »)
    if not strong:
        tries += [(tok[1:], ""), (tok[1:-1], tok[-1:])]
    for core, tail in tries:
        if len(core) < (3 if strong else 4) or (tail and tail not in ".,:"):
            continue
        if not all(c in _F2L for c in core):
            continue
        letters = "".join(_F2L[c] for c in core)
        if letters in vocab:
            return letters + tail
    return None


def fix_shifted_words(text):
    """Texte où les mots tombés dans la rangée des chiffres sont remis en lettres (voir règles ci-dessus).

    Renvoie (texte, nombre de mots réparés). Les espaces et les fins de ligne sont conservés.
    """
    if not text:
        return text, 0
    vocab = _vocabulary()
    count = 0

    def sub(m):
        nonlocal count
        fixed = _shifted_word(m.group(0), vocab)
        if fixed is None:
            return m.group(0)
        count += 1
        return fixed

    return re.sub(r"[^\s]+", sub, text), count


def readability_summary(report):
    """Phrase courte pour les rapports."""
    if not report or not report.get("step_lines"):
        return ""
    txt = f"{report['readable_pct']} % des lignes de prévision lisibles"
    if report["fixed"]:
        txt += f" (dont {report['fixed']} réparées)"
    if report["headers_lost"]:
        txt += f" ; {report['headers_lost']} point(s) au nom illisible"
    if report["incomplete"]:
        txt += " ; incomplets : " + ", ".join(report["incomplete"][:8])
    return txt + "."
