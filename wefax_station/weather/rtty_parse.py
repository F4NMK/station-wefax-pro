"""Lecture structurée des bulletins RTTY du DWD : prévisions ponctuelles (vent, mer) par point de mer.

Format (programme allemand, prévisions Méditerranée / Atlantique) :
    TAURUS-W (35.7N  30.0E) WT: 22 C
    SO 15. 12Z: W        3        0.5 M        //
    MO 16. 06Z: W-NW   3-4         1  M  SH    //
c.-à-d. jour (abrégé allemand) + date, heure UTC, direction du vent, force Beaufort (ou plage),
hauteur de mer en mètres, phénomène éventuel (SH = averses, TS = orages, FG = brouillard…).
Les versions anglaises utilisent les mêmes champs avec les jours en anglais.

Le résultat est un tableau par point et un résumé en français : vent dominant, force maximale et son
échéance, mer maximale. Les erreurs de réception (« & », « * ») sont tolérées : la ligne est ignorée si
un champ indispensable est illisible, jamais devinée.
"""

import re

DAYS = {
    "MO": "lun.",
    "DI": "mar.",
    "MI": "mer.",
    "DO": "jeu.",
    "FR": "ven.",
    "SA": "sam.",
    "SO": "dim.",
    # 2.8.5 — abréviations ANGLAISES à deux lettres du programme 1 du DWD (MO TU WE TH FR SA SU). Seules
    # MO, FR et SA coïncident avec l'allemand : les lignes TU, WE, TH et SU étaient ignorées, donc les
    # échéances du mardi au jeudi disparaissaient de la lecture en clair (bulletin DDK9 du 16/11).
    "TU": "mar.",
    "WE": "mer.",
    "TH": "jeu.",
    "SU": "dim.",
    "MON": "lun.",
    "TUE": "mar.",
    "WED": "mer.",
    "THU": "jeu.",
    "FRI": "ven.",
    "SAT": "sam.",
    "SUN": "dim.",
}
DIRS_FR = {
    "N": "N",
    "NE": "NE",
    "E": "E",
    "SE": "SE",
    "S": "S",
    "SW": "SO",
    "W": "O",
    "NW": "NO",
    "O": "E",
    "NO": "NE",
    "SO": "SO",
    "VAR": "variable",
    "V": "variable",
    "C": "calme",
}
WX = {
    "SH": "averses",
    "TS": "orages",
    "FG": "brouillard",
    "RA": "pluie",
    "DZ": "bruine",
    "SN": "neige",
    "BR": "brume",
    "HZ": "brume sèche",
    "GU": "rafales",
    "SQ": "grains",
}

_POINT = re.compile(
    r"^\s*([A-Z0-9][A-Z0-9 .\-/]{2,30}?)\s*\((\d{1,2}\.\d)\s*([NS])\s+(\d{1,3}\.\d)\s*([EW])\)\s*(?:(?:WT|SST):\s*(\d{1,2})\s*C)?"
)
_LINE = re.compile(
    # jour date heure : direction  force  [rafales]  mer M  [phénomène] //
    # 2.8.5 — colonne RAFALES (« W 7  9-10  3.5 M ») : absente du motif, toute ligne comportant des rafales
    # était rejetée, c'est-à-dire précisément les échéances dangereuses.
    r"^\s*([A-Z]{2,3})\s+(\d{1,2})\.\s+(\d{2})Z:\s*([A-Z]{1,3}(?:-[A-Z]{1,3})?)\s+(\d{1,2}(?:-\d{1,2})?)\s+"
    r"(?:(\d{1,2}(?:-\d{1,2})?)\s+)?(\d{1,2}(?:\.\d)?)\s*M\b\s*([A-Z ]*?)\s*(?://|$)"
)


def _dir_fr(d):
    return "-".join(DIRS_FR.get(p, "?") for p in d.split("-"))  # 2.55.0 — « FS » passait pour une direction


def parse_point_forecasts(text, repaired=False):
    """Points de prévision lus dans le texte. 2.8.6 : le texte passe d'abord par weather/rtty_repair
    (lignes recollées, inversions lettres/chiffres corrigées, en-têtes illisibles neutralisés)."""
    if not repaired:
        from wefax_station.weather.rtty_repair import repair_bulletin

        text, _rep = repair_bulletin(text)
    points, cur = [], None
    for raw in (text or "").replace("\r", "\n").split("\n"):
        line = raw.upper().strip()
        if line.startswith("### POINT ILLISIBLE") or line.startswith(("ZCZC", "NNNN")):
            cur = None  # échéances d'un point inconnu : jamais rattachées au point précédent
            continue
        m = _POINT.match(line)
        if m:
            name, lat, ns, lon, ew, wt = m.groups()
            cur = {
                "point": name.strip(),
                "lat": float(lat) * (1 if ns == "N" else -1),
                "lon": float(lon) * (1 if ew == "E" else -1),
                "water_c": int(wt) if wt else None,
                "steps": [],
            }
            points.append(cur)
            continue
        m = _LINE.match(line)
        if m and cur is not None:
            day, date, hour, d, bft, gust, sea, wx = m.groups()
            if day not in DAYS:
                continue
            if cur["steps"] and (int(date), int(hour)) <= (cur["steps"][-1]["date"], cur["steps"][-1]["hour"]) \
                    and abs(int(date) - cur["steps"][-1]["date"]) < 20:
                cur = None  # la série recommence : en-tête du point suivant perdu
                continue
            lo_hi = [int(v) for v in bft.split("-")]
            gusts = [int(v) for v in gust.split("-")] if gust else []
            if max(lo_hi) > 12 or (gusts and max(gusts) > 12):
                continue  # valeur impossible : erreur de réception, ligne ignorée
            cur["steps"].append(
                {
                    "day": DAYS[day],
                    "date": int(date),
                    "hour": int(hour),
                    "dir": _dir_fr(d),
                    "bft_min": lo_hi[0],
                    "bft_max": lo_hi[-1],
                    "gust_min": gusts[0] if gusts else None,
                    "gust_max": gusts[-1] if gusts else None,
                    "sea_m": float(sea),
                    "wx": [WX[w] for w in wx.split() if w in WX],
                }
            )
    # un même point diffusé deux fois (deux émissions du bulletin) : la dernière reçue fait foi
    latest = {}
    for p in points:
        if p["steps"]:
            latest[p["point"]] = p
    return list(latest.values())


def summarize_fr(points, max_points=12):
    """Lignes de résumé en français, une par point de prévision."""
    out = []
    for p in points[:max_points]:
        steps = p["steps"]
        worst = max(steps, key=lambda s: (max(s["bft_max"], s.get("gust_max") or 0), s["sea_m"]))
        gust_max = max((s.get("gust_max") or 0) for s in steps)
        dirs = {}
        for s in steps:
            dirs[s["dir"]] = dirs.get(s["dir"], 0) + 1
        main_dir = max(dirs, key=dirs.get)
        sea_max = max(s["sea_m"] for s in steps)
        wx = sorted({w for s in steps for w in s["wx"]})
        first, last = steps[0], steps[-1]
        txt = (
            f"{p['point']} ({abs(p['lat']):.1f}°{'N' if p['lat'] >= 0 else 'S'} "
            f"{abs(p['lon']):.1f}°{'E' if p['lon'] >= 0 else 'O'}) — du {first['day']} {first['date']} "
            f"{first['hour']:02d} h au {last['day']} {last['date']} {last['hour']:02d} h UTC : vent dominant "
            f"{main_dir}, force max {worst['bft_max']} Beaufort ({worst['day']} {worst['date']} {worst['hour']:02d} h, "
            f"{worst['dir']}), "
            + (f"rafales jusqu'à {gust_max} Beaufort, " if gust_max else "")
            + f"mer jusqu'à {sea_max:g} m"
        )
        if p.get("water_c") is not None:
            txt += f", eau {p['water_c']} °C"
        if wx:
            txt += ", " + ", ".join(wx)
        out.append(txt + ".")
        if worst["bft_max"] >= 7 or gust_max >= 8:
            out.append(
                f"   ⚠ {p['point']} : coup de vent possible (force {worst['bft_max']}"
                + (f", rafales {gust_max}" if gust_max else "")
                + ")."
            )
    return out


_WEEK = ("MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY")
_ON_DAY = re.compile(r"^(?:\?BR\?\s*)?(?:ON |FOR )?(" + "|".join(_WEEK) + r"|TODAY|TONIGHT)\b[,:]?\s*|\bON (" + "|".join(_WEEK) + r")\b")
_LONG_LINE = 45  # le DWD coupe sa prose vers 58 caractères ; une ligne d'avis courte tient seule


def issue_date(text, now=None):
    """Date du bulletin (en-tête du DWD), ou None. Sans date écrite, le groupe OMM « FQMM79 EDZW 300600 » donne le jour."""
    from datetime import date, timedelta

    up = (text or "").upper()
    m = re.search(r"(?:FORECAST O[FN] [A-Z]{2}/|(?<!\d))(\d{1,2})[./](\d{1,2})\.(\d{4}|\d{2}),? {0,2}\d{1,2}[ ,]{0,2}(?::\d{2} ?)?UTC", up)
    if m:
        try:
            return date(int(m[3]) % 2000 + 2000, int(m[2]), int(m[1]))
        except ValueError:
            pass
    m = re.search(r"\b[A-Z]{4}\d{2} [A-Z]{4} (\d{2})\d{4}\b", up)
    if m and now is not None:
        for back in range(28):
            d = now.date() - timedelta(days=back)
            if d.day == int(m[1]):
                return d
    return None


def prose_sentences(text, now=None):
    """[(phrase en majuscules, date visée ou None)]. 2.53.1 — la prose est recollée avant d'être lue : un avis pris ligne par ligne
    perdait son début, sa fin, sa zone et son jour (« MEDITERRANEAN, IN SOME AREAS GALE-FORCE WINDS (BFT 8, »)."""
    from datetime import timedelta

    issued = issue_date(text, now)
    paras, cur, prose = [], [], False
    for raw in (text or "").upper().split("\n") + [""]:
        ln = raw.strip()
        alone = not ln or ln.endswith(":") or ln.startswith("==") or bool(_LINE.match(ln) or _POINT.match(ln))
        if alone:
            if cur:
                paras.append((" ".join(cur), prose))
            cur, prose = [], False
            paras.append((ln, False))
            continue
        if cur and not prose:  # ligne courte : elle tient seule
            paras.append((" ".join(cur), False))
            cur = []
        prose = prose or len(ln) >= _LONG_LINE
        cur.append(ln)
        if prose and len(ln) < _LONG_LINE and ln.endswith("."):
            paras.append((" ".join(cur), True))
            cur, prose = [], False
    out, day = [], None
    for p, is_prose in paras:
        if not p or p.endswith(":") or p.startswith("=="):
            day = None
            continue
        parts = re.split(r"(?:(?<=[.!])|(?<=[A-Z]{2}\?))(?<!APPROX\.)(?<!\bNO\.)(?<!\bNR\.)(?<!\bST\.)\s+(?=[A-Z(])", p) if is_prose else [p]
        for s in parts:
            m = _ON_DAY.search(s)
            name = (m[1] or m[2]) if m else None
            if name and issued is not None:
                k = 0 if name in ("TODAY", "TONIGHT") else (_WEEK.index(name) - issued.weekday()) % 7
                day = issued + timedelta(days=k if k < 6 else -1)  # « MERCREDI » dans un bulletin du jeudi : la veille
            elif name:
                day = None
            out.append((s, day))
    return out


def gale_warnings(text, translate=False):
    """Avis explicites de coup de vent ou de tempête (GALE, STORM, STURM, AVIS DE GRAND FRAIS…).

    2.11.0 — les titres de rubrique (« STRONG WIND, GALE AND STORM WARNINGS FOR SEA AREAS: »), les
    mentions négatives (« NO WARNING », « KEINE WARNUNGEN ») et les avertissements de NAVIGATION
    (NAVTEX : épaves, exercices…) ne sont plus pris pour des avis météo : le bulletin du 20/11 affichait
    « ⚠ NO WARNING. » à côté d'un niveau orange. translate=True rend chaque avis en français."""
    keys = ("GALE", "STORM", "STURM", "WARNING", "WARNUNG", "BEAUFORT 8", "BF 8", "COUP DE VENT", "TEMPETE")
    negative = ("NO WARNING", "NO GALE", "NO STORM", "KEINE", "NOT IN FORCE", "NONE", " NIL")
    navigation = ("NAVIGATIONAL WARNING", "WARNNACHRICHT", "NAVTEX", "NAUTISCHE")
    hits = []
    for u, _day in prose_sentences(text):
        # « LOCAL SHOWERS AND ISOLATED THUNDERSTORMS » n'est pas un avis ; un orage violent le reste
        if not any(k in re.sub(r"(?<!SEVERE )(?<!HEAVY )THUNDERSTORMS?", "", u) for k in keys):
            continue
        if any(n in u for n in negative) or any(n in u for n in navigation):
            continue
        if u.endswith(":") or re.search(r"WARNINGS? FOR (?:SEA AREAS|GERMAN BIGHT|THE)|WARNUNGEN FUER|^STRONG WIND, GALE AND STORM", u) and not re.search(r"\d", u):
            continue  # titre de rubrique
        if len(u) < 8 or u in hits:
            continue
        hits.append(u)
    if translate:
        from wefax_station.weather.marine_translate import translate_prose

        hits = [translate_prose(h) for h in hits]
    return hits[:12]

# 2.20.4 — avis LOINTAINS. Bulletin DDK9 du 02/12 10:14 UTC : « NEAR-GALE-FORCE … ARE BLOWING FROM THE AEGEAN
# SEA … », « SEVERE THUNDERSTORMS … IN THE LIBYAN SEA », « PLEASE PAY ATTENTION TO LOCAL WARNINGS ». Ces trois
# lignes passaient pour des avis de coup de vent : le niveau du secteur de F4NMK (Le Cannet, rayon 500 km) montait
# à ORANGE alors que la prévision y donnait force 0 à 2 (« EN BREF : pas de danger particulier »). Un avis n'est
# retenu pour le secteur que s'il nomme une zone dans le rayon (sur sa ligne ou les deux suivantes), ou, sans
# zone nommée, s'il s'agit d'un avis explicite (GALE / STORM WARNING, STURMWARNUNG, COUP DE VENT…).
FAR_PLACES = {
    "LIBYAN": (33.5, 20.0), "CYPRUS": (35.0, 33.0), "EGYPT": (31.0, 30.0), "LEVANT": (33.5, 34.0),
    "BLACK SEA": (43.0, 34.0), "MARMARA": (40.7, 28.0), "NORTH SEA": (56.0, 3.0), "BALTIC": (57.0, 19.0),
    "GERMAN BIGHT": (54.2, 7.5), "SKAGERRAK": (58.0, 9.0), "KATTEGAT": (56.8, 11.5), "CHANNEL": (50.0, -2.0),
    "IRISH SEA": (53.5, -5.0), "MALTA": (35.9, 14.4), "SICILY": (37.5, 14.0), "TUNISIA": (37.0, 10.5),
    "WESTERN MEDITERRANEAN": (40.5, 5.5), "NORTHWESTERN MEDITERRANEAN": (42.0, 6.0), "CENTRAL MEDITERRANEAN": (36.0, 17.0),
    "EASTERN MEDITERRANEAN": (34.0, 28.0), "GULF OF SIRTE": (31.5, 18.5), "SIDRA": (31.5, 18.5), "ROSTOCK": (54.2, 12.1), "OSTSEE": (57.0, 19.0),
    "NORDSEE": (56.0, 3.0), "DEUTSCHE BUCHT": (54.2, 7.5),
}
EXPLICIT_WARNINGS = ("GALE WARNING", "STORM WARNING", "STURMWARNUNG", "STARKWINDWARNUNG", "COUP DE VENT",
                     "TEMPETE", "AVIS DE GRAND FRAIS", "BEAUFORT 8", "BF 8")


def gale_warnings_near(text, qth, radius_km, translate=False, now=None, days=None):
    """(avis pour le secteur, nombre d'avis écartés car lointains ou sans zone).

    2.53.1 — now : les avis des jours passés ne sont plus repris ; days : ni ceux d'au-delà de tant de jours. Chaque avis
    traduit commence par son jour, même quand le bulletin ne l'écrit qu'à la phrase d'avant."""
    from wefax_station.weather.plain_language import AREA_POINTS, distance_km

    places = {k: (v[0], v[1]) for k, v in AREA_POINTS.items()}
    places.update(FAR_PLACES)
    hits = gale_warnings(text)
    dates = {}
    for s, d in prose_sentences(text, now):
        dates.setdefault(s, d)
    today = now.date() if now is not None else None
    near, far = [], 0
    for h in hits:
        d = dates.get(h)
        if today is not None and d is not None and (d < today or (days is not None and (d - today).days > days)):
            continue
        ctx = re.sub(r"\b((?:NORTH|SOUTH)?(?:WESTERN|EASTERN)|CENTRAL) AND (?:THE )?((?:NORTH|SOUTH)?(?:WESTERN|EASTERN)|CENTRAL) MEDITERRANEAN",
                     r"\1 MEDITERRANEAN AND \2 MEDITERRANEAN", h)
        named = [p for p in places if re.search(r"(?<![A-Z])" + re.escape(p) + r"(?![A-Z])", ctx)]
        if named:
            ok = any(distance_km(qth, places[p]) <= radius_km for p in named)
        else:
            ok = any(k in h for k in EXPLICIT_WARNINGS)
        if ok:
            near.append((h, d))
        else:
            far += 1
    if translate:
        from wefax_station.weather.marine_translate import translate_prose

        out = []
        for h, d in near:
            m = _ON_DAY.match(h)
            if d is None or (m is None and _ON_DAY.search(h)):  # jour inconnu, ou déjà écrit dans la phrase
                out.append(translate_prose(h))
                continue
            t = translate_prose(h[m.end():] if m else h)
            gap = (d - today).days if today is not None else None
            word = {0: "Aujourd'hui", 1: "Demain"}.get(gap) or ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")[d.weekday()].capitalize()
            out.append(f"{word}, " + (t if t[:4] == "AVIS" else t[:1].lower() + t[1:]))
        return out, far
    return [h for h, _d in near], far

