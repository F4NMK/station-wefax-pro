"""Tournures des bulletins marins anglais du DWD, mises en français avant la traduction mot à mot (2.53.1).

F4NMK, 31/12/2026 : « encore quelques bugs de traduction » — l'essentiel affichait « La Méditerranée, dans SOME zones des vents
de force 8 (coup de vent) (BFT 8, ». Relu sur tous les bulletins anglais reçus en décembre : des mots restaient en anglais, et
« NEAR-GALE FORCE » (trait d'union puis espace) devenait « NEAR-de force 8 » alors que c'est force 7.

Ce module traite ce qui forme un tout : échelle des vents, rafales et leur direction, listes de mers, tournures. Une faute de
réception n'est corrigée que si un seul mot connu lui ressemble, jamais pour une direction ni pour un nombre.
"""

from __future__ import annotations

import re

_DIRS = "NORTH|SOUTH|EAST|WEST"
_ADJ = {"NORTHERLY": "nord", "SOUTHERLY": "sud", "EASTERLY": "est", "WESTERLY": "ouest", "NORTHEASTERLY": "nord-est",
        "NORTHWESTERLY": "nord-ouest", "SOUTHEASTERLY": "sud-est", "SOUTHWESTERLY": "sud-ouest"}
_FROM = {"NORTH": "du nord", "SOUTH": "du sud", "EAST": "de l'est", "WEST": "de l'ouest", "NORTHEAST": "du nord-est",
         "NORTHWEST": "du nord-ouest", "SOUTHEAST": "du sud-est", "SOUTHWEST": "du sud-ouest"}
_OF = {"NORTH": "au nord", "SOUTH": "au sud", "EAST": "à l'est", "WEST": "à l'ouest", "NORTHEAST": "au nord-est",
       "NORTHWEST": "au nord-ouest", "SOUTHEAST": "au sud-est", "SOUTHWEST": "au sud-ouest"}
_NAMES = {6: "vent frais", 7: "grand frais", 8: "coup de vent", 9: "fort coup de vent", 10: "tempête", 11: "violente tempête", 12: "ouragan"}

_A = "|".join(sorted(_ADJ, key=len, reverse=True))
_N = "|".join(sorted(_FROM, key=len, reverse=True))
# un degré de l'échelle : « NEAR-GALE-FORCE », « (STRONG) GALE-FORCE », « STORM »
_G = r"(?:STRONG(?= (?:TO|AND) [(NGS])|NEAR-GALE|\(STRONG\) GALE|(?:SEVERE|STRONG)-GALE|GALE|VIOLENT-STORM|STORM|HURRICANE)(?:-FORCE)?"
_NN = r"\d{1,2})(?: ?(?:AND|TO|OR|-) ?"
_BFT = rf"(?: ?\((?:BFT (?P<b1>{_NN}(?P<b2>\d{{1,2}}))?|(?P<b3>{_NN}(?P<b4>\d{{1,2}}))? BFT)(?:\)|(?P<more>, ?)))?"


def _grade(word):
    w = word.replace("-FORCE", "")
    return {"STRONG": (6, 6), "NEAR-GALE": (7, 7), "(STRONG) GALE": (8, 9), "SEVERE-GALE": (9, 9), "STRONG-GALE": (9, 9), "GALE": (8, 8),
            "VIOLENT-STORM": (11, 11), "STORM": (10, 10), "HURRICANE": (12, 12)}[w]


def _force(lo, hi):
    if lo == hi:
        return f"de force {lo}" + (f" ({_NAMES[lo]})" if lo in _NAMES else "")
    a, b = _NAMES.get(lo), _NAMES.get(hi)
    return f"de force {lo} à {hi}" + (f" ({a} à {b})" if a and b else "")


def _sector(a, b):
    return "" if not a else f" de secteur {_ADJ[a]}" + (f" à {_ADJ[b]}" if b else "")


def _scale(m):
    """« PARTLY NEAR-GALE-FORCE TO GALE-FORCE GUSTS (BFT 7 AND 8) » → « par endroits des rafales de force 7 à 8 (…) »."""
    g1, g2, d1, d2, kind = m.group("g1", "g2", "d1", "d2", "kind")
    lo, hi = _grade(g1)
    if g2:
        hi = max(hi, _grade(g2)[1])
    said = [int(x) for x in m.group("b1", "b2", "b3", "b4") if x]
    if said and 0 < min(said) and max(said) <= 12:
        lo, hi = min(said), max(said)  # le chiffre écrit dans le bulletin fait foi
    what = {"WIND": "un vent", "WINDS": "des vents", "GUST": "une rafale", "GUSTS": "des rafales", "SQUALLS": "des grains"}[kind]
    out = ("par endroits " if m.group("partly") else "") + what + _sector(d1, d2) + " " + _force(lo, hi)
    if m.group("more"):  # « (7 BFT, APPROX. 30 KNOTS) » : une seule parenthèse
        out = out[:-1] + ", " if out.endswith(")") else out + " ("
    return out


_SCALE = re.compile(
    rf"(?<![\w-])(?:A )?(?P<partly>PARTLY )?(?:ALSO )?(?P<g1>{_G})(?: (?:TO|AND) (?P<g2>{_G}))?(?: (?P<d1>{_A})(?: TO (?P<d2>{_A}))?)? "
    r"(?P<kind>WINDS?|GUSTS?|SQUALLS)(?![\w-])"
    + _BFT)

# tournures entières, de la plus longue à la plus courte
WORDING = {
    "IN SOME AREAS": "par endroits", "IN SOME PLACES": "par endroits", "IN PLACES": "par endroits", "IN A FEW PLACES": "par endroits",
    "SOME WITH VERY POOR VISIBILITY": "parfois avec une visibilité très réduite", "SOME WITH POOR VISIBILITY": "parfois avec une mauvaise visibilité",
    "WITH VERY POOR VISIBILITY": "avec une visibilité très réduite", "WITH POOR VISIBILITY": "avec une mauvaise visibilité",
    "SOMETIMES": "parfois", "AT NIGHT": "la nuit", "OVERNIGHT": "pendant la nuit", "DURING THE DAY": "au cours de la journée",
    "IN THE COURSE OF THE DAY": "au cours de la journée", "THIS EVENING": "ce soir", "EVENING": "soir", "MORNING": "matin", "AFTERNOON": "après-midi",
    "COASTAL FOG PATCHES": "bancs de brouillard côtiers", "COASTAL FOG": "brouillard côtier", "LOCAL FOG PATCHES": "bancs de brouillard locaux",
    "LOCAL SHOWERS": "averses locales", "LOCAL THUNDERSTORMS": "orages locaux", "SCATTERED SHOWERS": "averses éparses",
    "SCATTERED THUNDERSTORMS": "orages épars", "HEAVY THUNDERSTORMS": "orages violents", "THUNDERY SHOWERS": "averses orageuses",
    "PREDOMINANTLY": "surtout", "PARTLY": "par endroits", "MOSTLY": "surtout", "PRIMARILY": "surtout", "REGIONALLY": "par endroits",
    "THERE WILL BE SOME": "il y aura", "THERE WILL BE": "il y aura", "THERE ARE": "il y a", "THERE IS": "il y a", "WILL RETURN": "reviendra",
    "IS BLOWING": "souffle", "ARE BLOWING": "soufflent", "BLOWING": "soufflant", "CAUSING": "provoquant", "BRINGING": "apportant",
    "SPREADING ACROSS": "gagnant", "SPREADING TO": "gagnant", "SPREADING": "s'étendant", "LARGELY UNCHANGED": "presque sans changement",
    "UNCHANGED": "sans changement", "CEASING SOON": "cessant bientôt", "CEASING": "cessant", "SOON": "bientôt", "IN ADDITION": "de plus",
    "EVEN UP TO": "voire jusqu'à", "AS WELL AS": "ainsi que", "AN ASSOCIATED TROUGH": "un talweg associé", "A BROAD RIDGE": "une large dorsale", "A RIDGE": "une dorsale",
    "MEDITERRANEAN REGION": "MEDITERRANEAN", "THE WIND": "le vent", "THE WINDS": "les vents", "THE WAVES": "les vagues", "THE AREA OF": "la zone de",
    "THE SEA AREA": "la zone maritime", "THE ALGERIAN COAST": "la côte algérienne", "THE LIBYAN COAST": "la côte libyenne", "THE TUNISIAN COAST": "la côte tunisienne",
    "THE CZECH REPUBLIC": "la République tchèque", "EAST GREENLAND": "l'est du Groenland", "WEST GREENLAND": "l'ouest du Groenland",
    "WITH WAVES UP TO": "avec des vagues jusqu'à", "ESPECIALLY": "surtout", "POSSIBLY": "peut-être",
    "SIGNIFICANT WAVE HEIGHTS OF UP TO": "des vagues significatives jusqu'à", "SIGNIFICANT WAVE HEIGHTS UP TO": "des vagues significatives jusqu'à",
    "SIGNIFICANT WAVE HEIGHTS OF": "des vagues significatives de", "WAVE HEIGHTS OF UP TO": "des vagues jusqu'à", "WAVE HEIGHTS UP TO": "des vagues jusqu'à",
    # 2.55.0 — relu sur les bulletins anglais des 01 et 02/01/2027
    "MAY OCCUR": "sont possibles", "MAY BE EXPECTED": "sont attendus", "THIS MAY RESULT IN": "cela peut donner une", "THIS MAY LEAD TO": "cela peut donner une",
    "THIS RESULTS IN": "cela donne une", "OTHERWISE": "ailleurs", "FROM CHANGING DIRECTIONS": "de directions changeantes",
    "CHANGING DIRECTIONS": "directions changeantes", "PLEASE ALSO PAY ATTENTION TO LOCAL WARNINGS": "tenez aussi compte des avis locaux",
    "EASTERN BALEARES": "l'est des Baléares", "WESTERN BALEARES": "l'ouest des Baléares",
    "NORTHERN BALEARES": "le nord des Baléares", "SOUTHERN BALEARES": "le sud des Baléares",
    "INCLUDING": "y compris", "WITH OCCASIONAL": "avec par moments", "OCCASIONAL": "par moments", "MOST LIKELY": "surtout", "FURTHER EAST": "plus à l'est",
    "FURTHER WEST": "plus à l'ouest", "FURTHER NORTH": "plus au nord", "FURTHER SOUTH": "plus au sud", "VERY ROUGH SEAS": "mer très forte",
    "VERY ROUGH SEA": "mer très forte", "ROUGH SEAS": "mer forte", "ROUGH SEA": "mer forte", "THE SEA WILL BE VERY ROUGH": "la mer sera très forte",
    "THE SEA WILL BE ROUGH": "la mer sera forte", "HIGH SEAS": "mer grosse", "WEATHER FORECAST": "prévision météo", "THROUGH THE DAY": "au cours de la journée",
    "SIGNIFICANT WAVE HEIGHTS BETWEEN": "des vagues significatives entre", "REACH": "atteignent", "ALSO POSSIBLE": "aussi possibles", "THESE AREAS": "ces zones",
}
# 2.54.0 — bulletin des glaces finlandais (STFI41 EFKL), diffusé chaque matin d'hiver : il restait en anglais (F4NMK, 01/01/2027)
ICE = {
    "IN ACCORDANCE WITH THE INSTRUCTIONS FOR WINTER NAVIGATION": "selon les consignes de navigation hivernale",
    "IN ACCORDANCE WITH INSTRUCTIONS FOR WINTER NAVIGATION": "selon les consignes de navigation hivernale",
    "IN WHICH ASSISTANCE RESTRICTIONS APPLY": "où l'assistance est soumise à conditions",
    "WITH ASSISTANCE RESTRICTIONS": "où l'assistance est soumise à conditions",
    "MINIMUM ICE CLASS AND DEADWEIGHT REQUIRED OF ASSISTED VESSELS": "classe glace et port en lourd minimaux des navires assistés",
    "ASSISTANCE RESTRICTIONS": "conditions d'assistance", "ICEBREAKERS": "brise-glaces", "ICEBREAKER": "brise-glace", "ASSISTS": "assiste", "ASSIST": "assistent",
    "THICK FAST ICE": "de glace fixe", "FAST ICE": "glace fixe", "THICK LEVEL ICE": "de glace plane", "THIN LEVEL ICE": "glace plane mince", "LEVEL ICE": "glace plane",
    "VERY CLOSE ICE": "glace très serrée", "CLOSE ICE": "glace serrée", "VERY OPEN ICE": "glace très lâche", "OPEN ICE": "glace lâche", "DRIFT ICE": "glace dérivante",
    "THIN ICE": "glace mince", "NEW ICE": "glace nouvelle", "BRASH ICE": "débris de glace", "ICE EDGE": "limite des glaces", "OPEN WATER": "eau libre", "ICE INFO": "ICE INFO",
    "RIDGED": "crêtée", "RIDGES": "crêtes", "CM THICK": "cm d'épaisseur", "FARTHER OUT": "plus au large", "FURTHER OUT": "plus au large", "FAIRWAY": "chenal",
    "THE NORTHERN BAY OF BOTHNIA": "le nord de la baie de Botnie", "THE SOUTHERN BAY OF BOTHNIA": "le sud de la baie de Botnie",
    "NORTHERN BAY OF BOTHNIA": "nord de la baie de Botnie", "SOUTHERN BAY OF BOTHNIA": "sud de la baie de Botnie", "THE BAY OF BOTHNIA": "la baie de Botnie",
    "BAY OF BOTHNIA": "baie de Botnie", "THE SEA OF BOTHNIA": "la mer de Botnie", "THE GULF OF BOTHNIA": "le golfe de Botnie", "GULF OF BOTHNIA": "golfe de Botnie",
    "THE QUARK": "le détroit de Kvarken", "QUARK": "détroit de Kvarken", "THE GULF OF FINLAND": "le golfe de Finlande", "LAKE SAIMAA": "le lac Saimaa",
    "SAIMAA CANAL": "canal de Saimaa", "THE INNER ARCHIPELAGO": "l'archipel intérieur", "THE OUTER ARCHIPELAGO": "l'archipel extérieur",
    "THE ARCHIPELAGO": "l'archipel", "ARCHIPELAGO": "archipel", "OF MORE THAN": "de plus de", "MORE THAN": "plus de", "TONS": "tonnes",
    "VESSELS BOUND FOR GULF OF BOTHNIA PORTS": "les navires à destination des ports du golfe de Botnie", "FINNISH ICE REPORT": "Bulletin des glaces finlandais du",
    "THE ICE IN THE BAY OF BOTHNIA IS DRIFTING": "la glace de la baie de Botnie dérive, direction", "CM": "cm", "IN PLACES IN": "par endroits dans",
    "KEMI FAIRWAY": "chenal de KEMI", "VESSELS BOUND FOR": "les navires à destination de", "VESSELS": "navires", "FINNISH OR SWEDISH PORTS": "ports finlandais ou suédois", "PORTS": "ports",
    "SHALL": "doivent", "WHEN PASSING LATITUDE": "en passant la latitude", "THEIR NATIONALITY": "leur nationalité", "NAME": "nom", "DESTINATION": "destination",
    "SPEED": "vitesse", "THIS REPORT CAN ALSO BE GIVEN DIRECTLY BY TELEPHONE": "ce compte rendu peut aussi être donné par téléphone", "REPORT": "signaler",
    "VHF CHANNEL": "canal VHF", "NAUTICAL MILES": "milles marins", "BEFORE": "avant", "LIGHTHOUSE": "phare",
}
ICE_MARK = re.compile(r"(?<![A-Z])(?:FAST ICE|THIN ICE|CLOSE ICE|OPEN ICE|LEVEL ICE|ICEBREAKERS?|ICE CLASS|ASSISTANCE RESTRICTIONS|ICE REPORT|ICE INFO|BOTHNIA|SAIMAA|KEMI|TORNIO)(?![A-Z])")
SEA_NAMES = ("IONIAN", "LIBYAN", "AEGEAN", "ADRIATIC", "TYRRHENIAN", "LIGURIAN", "BALEARIC", "ALBORAN", "LEVANTINE")
# mots assez longs et assez différents pour qu'une lettre fausse ne prête pas à confusion ; aucune direction
_KNOWN = ("SIGNIFICANT THUNDERSTORMS THUNDERSTORM MEDITERRANEAN WARNINGS EXPECTED VISIBILITY POSSIBLE PREDOMINANTLY ESPECIALLY SITUATION "
          "SYNOPTIC FORECAST ATTENTION ISOLATED PATCHES COASTAL ADRIATIC LIGURIAN TYRRHENIAN DECREASING INCREASING HEIGHTS SARDINIA CORSICA "
          "MISTRAL TUESDAY WEDNESDAY THURSDAY SATURDAY GERMANY GREENLAND WEAKENING INTENSIFYING REPUBLIC DIRECTIONS LOCALLY INITIALLY SHOWERS").split()
_SAFE = set("SHOWERS PATCHES HEIGHTS HEIGHT WARNING EXTENDS EXTEND FORECASTS DIRECTION INCREASED DECREASED".split()) | set(_KNOWN)


def _near(a, b, most):
    """Nombre de lettres fausses, manquantes ou en trop entre deux mots, plafonné."""
    if abs(len(a) - len(b)) > most:
        return most + 1
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (x != y))
    return row[-1]


def repair_word(w):
    if len(w) < 7 or w in _SAFE or re.search(r"(?:EAST|WEST|NORTH|SOUTH)", w):
        return w
    most = 2 if len(w) >= 11 else 1
    hit = [k for k in _KNOWN if _near(w, k, most) <= most]
    return hit[0] if len(hit) == 1 else w


def prepare(t):
    """Texte anglais en MAJUSCULES → le même, tournures connues déjà en français (minuscules : la suite n'y touche plus)."""
    t = re.sub(r"\bFORCE\w?TO ", "FORCE TO ", t)
    t = re.sub(r"[A-Z]{7,}", lambda m: repair_word(m.group()), t)
    t = re.sub(r"\bFOM\b", "FROM", t)
    t = re.sub(r"PAY ATTENTION (?:TO )?[A-Z]+ WARNINGS?", "PAY ATTENTION TO LOCAL WARNINGS", t)
    t = re.sub(r"(?<![\w-])(?:N[A-Z]{0,3}R|NEA[A-Z])[- ]GALE", "NEAR GALE", t)  # « NER GALE » lu « GALE » monterait d'un degré
    # une seule écriture par degré : NEAR GALE FORCE, NEAR-GALE FORCE, NEAR GALE-FORCE
    t = re.sub(r"(?<![\w-])(NEAR|SEVERE|STRONG)[- ]GALE(?![\w-]*WARNING)(?! WARNING)", r"\1-GALE", t)
    t = re.sub(r"(?<![\w-])VIOLENT[- ]STORM(?! WARNING)", "VIOLENT-STORM", t)
    t = re.sub(r"(GALE|STORM|HURRICANE)[- ]FORCE(?![A-Z])", r"\1-FORCE", t)
    # directions : NORTH-WESTERLY = NORTHWESTERLY ; « NORTH TO NORTHWESTERLY WINDS »
    t = re.sub(r"(?<![\w-])(NORTH|SOUTH)-((?:EAST|WEST)(?:ERLY|ERN)?)(?![\w-])", r"\1\2", t)
    t = re.sub(rf"(?<![\w-])({_N}) TO (?=(?:{_A}) WINDS?\b)", r"\1ERLY TO ", t)
    t = re.sub(r"(\d) ?(?:METERS|METRES|METER|METRE)(?![\w-])", r"\1 m", t)
    # « IONIAN AND LIBYAN SEAS » : une mer par nom (l'expression figée « LIGURIAN AND TYRRHENIAN SEAS » existe déjà)
    names = "|".join(SEA_NAMES)
    t = re.sub(rf"(?<![\w-])((?:(?:{names}), )*(?:{names})),? AND (?:THE )?({names}) SEAS(?![\w-])",
               lambda m: m.group(0) if m.group(0) == "LIGURIAN AND TYRRHENIAN SEAS"
               else ", ".join(f"THE {x} SEA" for x in m.group(1).split(", ")) + f" AND THE {m.group(2)} SEA", t)
    # 2.55.0 — « STRONG TO GALE-FORCE OR GALE-FORCE WINDS OF 7 TO 8 BFT (30 TO 40 KT) » : deux degrés suffisent, et le chiffre écrit
    # après le nom est celui du degré (« GALE-FORCE WINDS (8 BFT, 30 TO 40 KT) »)
    t = re.sub(rf"(?<![\w-])({_G}) (?:TO|OR|AND) {_G} (?:TO|OR|AND) ({_G})(?= (?:WINDS?|GUSTS?)\b)", r"\1 TO \2", t)
    t = re.sub(rf"(?<![\w-])({_G}) OR ({_G})(?= (?:WINDS?|GUSTS?) (?:OF )?\d)", r"\1 TO \2", t)
    t = re.sub(rf"(?<![\w-])({_G} (?:WINDS?|GUSTS?)) (?:OF )?(\d{{1,2}}(?: (?:TO|OR|AND) \d{{1,2}})? BFT)(?: \(([^()]*)\))?",
               lambda m: f"{m[1]} ({m[2]}" + (f", {m[3]}" if m[3] else "") + ")", t)
    t = _SCALE.sub(_scale, t)
    t = re.sub(r"\((?:BFT) (\d{1,2})(?: ?(AND|TO|OR|-) ?(\d{1,2}))?\)",
               lambda m: f"(force {m[1]}" + (f" {'ou' if m[2] == 'OR' else 'à'} {m[3]}" if m[3] else "") + " Beaufort)", t)
    t = re.sub(r"(?<![\w-])BFT (\d{1,2})(?: ?(AND|TO|OR|-) ?(\d{1,2}))?(?!\d| BFT)",
               lambda m: f"force {m[1]}" + (f" {'ou' if m[2] == 'OR' else 'à'} {m[3]}" if m[3] else "") + " Beaufort", t)
    t = re.sub(r"(\d{1,2}) OR (\d{1,2}) BFT WINDS", r"des vents de force \1 ou \2 Beaufort", t)
    # d'où souffle le vent, où est la zone
    t = re.sub(rf"(?<![\w-])FROM (?:THE )?({_N}) (OR|TO|AND) (?:THE )?({_N})(?![\w-])(?! OF)",
               lambda m: _FROM[m[1]] + (" " + _OF[m[3]] if m[2] == "TO" else (" ou " if m[2] == "OR" else " et ") + _FROM[m[3]]), t)
    t = re.sub(rf"(?<![\w-])FROM (?:THE )?({_N})(?![\w-])(?! OF)", lambda m: _FROM[m[1]], t)
    half = {"NORTHERN": "nord", "SOUTHERN": "sud", "EASTERN": "est", "WESTERN": "ouest"}
    t = re.sub(r"(?<![\w-])((?:OVER|IN) )?THE (NORTHERN|SOUTHERN|EASTERN|WESTERN) HALF OF ",
               lambda m: ("sur " if m[1] else "") + f"la moitié {half[m[2]]} OF ", t)
    t = re.sub(rf"(?<![\w-])(?:THE )?SEA AREA ({_N}) OF ", lambda m: "la zone maritime " + _OF[m[1]] + " OF ", t)
    t = re.sub(rf"(?<![\w-])(?:IN )?(?:THE )?(?:AREA|WATERS) ({_N}) OF ", lambda m: _OF[m[1]] + " OF ", t)
    t = re.sub(rf"(?<![\w-])({_N}) OF (?=(?:THE )?[A-Z])", lambda m: _OF[m[1]] + " OF ", t)
    t = re.sub(rf"(?<![\w-])VEERING (?:TO )?(?:THE )?({_N})(?![\w-])", lambda m: "tournant " + _OF[m[1]] + " (vers la droite)", t)
    t = re.sub(rf"(?<![\w-])BACKING (?:TO )?(?:THE )?({_N})(?![\w-])", lambda m: "tournant " + _OF[m[1]] + " (vers la gauche)", t)
    t = re.sub(r"(?<![\w-])AT (\d{1,2}) (NORTH|SOUTH) (\d{1,3}) (EAST|WEST)(?![\w-])",
               lambda m: f"par {m[1]}° {_OF[m[2]].split(' ')[1]} et {m[3]}° {_OF[m[4]].split(chr(39))[1]}", t)
    t = re.sub(rf"(?<![\w-])MISTRAL (?=(?:{_A})(?: TO (?:{_A}))? WINDS)", "MISTRAL, ", t)
    t = re.sub(rf"(?<![\w-])({_A}) TO ({_A}) WINDS OF UP TO (\d{{1,2}}) ?BFT", lambda m: f"des vents{_sector(m[1], m[2])} jusqu'à force {m[3]} Beaufort", t)
    t = re.sub(rf"(?<![\w-])({_A}) WINDS OF UP TO (\d{{1,2}}) ?BFT", lambda m: f"des vents{_sector(m[1], None)} jusqu'à force {m[2]} Beaufort", t)
    t = re.sub(r"(?<![\w-])FROM ([A-Z]+DAY) (?:THROUGH|TO|UNTIL) (?=[A-Z]+DAY\b)", r"de \1 à ", t)
    t = re.sub(r"(?<![\w-])(?:A )?STRONG WIND(?!S|[, ]*(?:GALE|WARN| AND GALE))(?![\w-])", "un vent fort", t)
    if ICE_MARK.search(t):
        t = re.sub(r"ICESAND(?![A-Z])", "ICE AND", t)
        t = re.sub(r"\b(\d{1,2})(\d\d)' ?N(?:ORTH)?\b", r"\1°\2' N", t)
        for src in sorted(ICE, key=len, reverse=True):
            t = re.sub(rf"(?<![\w-]){re.escape(src)}(?![\w-])", ICE[src], t)
    for src in sorted(WORDING, key=len, reverse=True):
        t = re.sub(rf"(?<![\w-]){re.escape(src)}(?![\w-])", WORDING[src], t)
    return t


def finish(t):
    """Retouches du français, après la traduction mot à mot."""
    t = re.sub(r"\bOF ?(?=force)", "de ", t)
    t = re.sub(r"\bil y aura (?:SOME|des) des\b", "il y aura des", t)
    t = re.sub(r"\b(?:de|des) jusqu'à\b", "jusqu'à", t)
    t = re.sub(r"\ble vent de secteur", "un vent de secteur", t)
    t = re.sub(r"\b([Uu]n) (?:un|une|des) ", r"\1 ", t)
    t = re.sub(r"(?<![\w'])(?<!des )(?<!de )(?<!fortes )(?<!violentes )rafales de force (?=\d)", "des rafales de force ", t)
    t = re.sub(r"\bavec (rafales|vents|vagues)\b", r"avec des \1", t)
    t = re.sub(r"\bet (vagues) (jusqu'à|de|entre)\b", r"et des \1 \2", t)
    t = re.sub(r"(?<!des )(?<!de )\b((?:orages|averses)(?: (?:violents|locaux|locales|épars|éparses|orageuses))?) sont\b", r"des \1 sont", t)
    t = re.sub(r"\bà (l'Adriatique|la mer [A-ZÉ]\w+) et (la|l')", r"à \1 et à \2", t)
    t = re.sub(r"\bde la (Sardaigne|Corse|Sicile|Crète) et la (?=[A-Z])", r"de la \1 et de la ", t)
    t = re.sub(r"(^\s*|[.!?]\s+)((?:lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche|aujourd'hui)(?: (?:matin|soir))?) "
               r"(?=(?:sur|en|dans|du|de|le|la|par endroits|localement|des)\b)", r"\1\2, ", t)
    return t


def readable(text):
    """Mots reçus abîmés, restés en majuscules : « […] » plutôt que de l'anglais au milieu de l'essentiel."""
    from wefax_station.weather.marine_translate import untranslated_words

    for w in untranslated_words(text):
        text = re.sub(rf"\b{re.escape(w)}\b", "[…]", text)
    text = re.sub(r"\[…\](?:[\s,]*\[…\])+", "[…]", text)
    k = text.find("[…]")
    if k > 60:  # l'essentiel est dit : la fin abîmée n'apporte rien
        cut = max(text.rfind(c, 0, k) for c in (",", ".", "?", ";"))
        if cut > 50:
            text = text[:cut] + "…"
    return text


def shorten(text, most=220):
    """Phrase courte pour l'essentiel : coupée à une virgule, jamais au milieu d'une parenthèse."""
    t = " ".join(str(text).split())
    cut = len(t) > most
    if cut:
        t = t[:most]
        k = max(t.rfind(", "), t.rfind(" ; "), t.rfind(". "))
        t = t[:k] if k > most // 3 else t.rsplit(" ", 1)[0]
    if t.count("(") > t.count(")"):
        t = t[: t.rfind("(")]
        cut = True
    t = t.rstrip(" ,;:-")
    return t + "…" if cut else t
