"""Reconnaître un bulletin RTTY à son en-tête, pas à l'heure (2.50.1).

Les émetteurs prennent du retard sur leur programme. Le 29/12/2026, le DWD avait 10 min de retard à 16:05 UTC : l'automatisme,
qui comptait les bulletins d'après l'horaire, a pris la fin du bulletin général pour celle du bulletin de Méditerranée orientale et
a quitté la fréquence 20 s après le début de ce dernier. Même coupure le 27/12 à 16:02.

Deux indices, valables pour tout centre météo : le code de l'OMM (« FQMM79 EDZW 290600 » : F = prévision, S = observation,
W = avis ; MM = Méditerranée, NT = Atlantique Nord, EW = Europe de l'Ouest) et les mots du titre, lus à une ou deux lettres près.
"""

import re
from difflib import SequenceMatcher

_WMO = re.compile(r"\b([A-Z])([A-Z])([A-Z]{2})(\d{2})\s+([A-Z]{4})\s+\d{6}")
_AREAS = {"MM": "MED", "NT": "ATL", "EW": "ATL"}
_WORDS = (
    ("MED", ("MEDITERRANEAN", "MITTELMEER")),
    ("ATL", ("ATLANTIC", "ATLANTIK", "EUROPEAN", "WESTEUROPA")),
    ("NORD", ("NORTH SEA", "NORDSEE", "BALTIC", "OSTSEE", "NORWEGIAN")),
)
_NAMES = {"MED": "Méditerranée", "ATL": "Atlantique / Europe de l'Ouest", "NORD": "mer du Nord / Baltique", "OBS": "observations",
          "AVIS": "avis", "PREV5": "prévision 5 jours mer du Nord / Baltique"}
TITLE_CHARS = 60  # de quoi lire « WEATHER AND SEA BULLETIN FOR EASTERN MEDITERRANEAN SEA »
LONGEST_HEAD = 200


def _near(word, title):
    if word in title:
        return True
    n = len(word.split())
    words = title.split()
    return len(word) >= 7 and any(
        SequenceMatcher(None, word, " ".join(words[i : i + n])).ratio() >= 0.8 for i in range(len(words) - n + 1))


def read_title(text):
    """(catégorie, libellé) du bulletin dont voici le début ; None si l'en-tête n'est pas encore là ou n'est pas lisible."""
    up = re.sub(r"\s+", " ", (text or "").upper())
    m = _WMO.search(up)
    title = up[m.end() :] if m else up.split("ZCZC", 1)[-1]
    if len(title.strip()) < TITLE_CHARS:
        return None
    title = title[:130].split(" ISSUED")[0]
    kind = m.group(1) if m else ""
    long_range = bool(m and m.group(2) == "E" and kind == "F") or _near("MEDIUM RANGE", title)
    if kind == "S":
        return "OBS", _NAMES["OBS"]
    if kind == "W" or any(_near(w, title) for w in ("WARNING", "WARNINGS", "WARNUNG", "WARNNACHRICHTEN")):
        return "AVIS", _NAMES["AVIS"]
    cat = next((c for c, words in _WORDS if any(_near(w, title) for w in words)), None)
    if cat is None and kind == "F":
        cat = _AREAS.get(m.group(3))
    if cat is None:
        return None
    if cat == "NORD" and long_range:
        return "PREV5", _NAMES["PREV5"]
    side = " orientale" if "EASTERN" in title else " occidentale" if "WESTERN" in title else ""
    return cat, _NAMES[cat] + (side if cat == "MED" else "") + (" à 5 jours" if long_range else "")


def following(text, age_s, patience_s=45.0):
    """Que se passe-t-il après la fin (NNNN) d'un bulletin ? (catégorie, libellé) du suivant ; « attente » tant que son titre
    arrive ; None si rien ne suit, si c'est la boucle de service, ou si le titre est resté illisible."""
    up = re.sub(r"\s+", " ", (text or "").upper()).strip()
    if sum(c.isalnum() for c in up) < 4 or "RYRY" in up or "CQ CQ" in up or "FREQUENCIES" in up:
        return None
    found = read_title(up[:LONGEST_HEAD])
    if found is not None:
        return found
    return "attente" if len(up) < LONGEST_HEAD and age_s < patience_s else None
