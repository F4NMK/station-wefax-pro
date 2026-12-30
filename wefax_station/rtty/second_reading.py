"""Seconde lecture d'un bulletin RTTY une fois reçu (2.52.0) : rtty/reread.py, à lire à côté de l'original.

L'original n'est jamais modifié et reste la seule source de la synthèse. La seconde lecture n'est retenue que si elle rend au moins autant d'échéances, de zones et
d'avis que l'original. Calcul d'environ 1,5 ms par caractère, fait dans un fil séparé par l'arbitre.
"""

import re

from wefax_station.rtty.reread import Rereader, cut_end, reread_frames
from wefax_station.rtty.text_corpus import full_corpus

LEGEND = ("[SECONDE LECTURE — minuscule : lettre retrouvée par le contexte ; ¤ : signe illisible, jamais deviné ; aucun chiffre ne vient "
          "d'ailleurs que du signal. Texte décodé en direct : fichier « _original ».]")
MIN_FRAMES = 45
_reader = None


def reader():
    """Modèle construit une fois (une seconde ou deux)."""
    global _reader
    if _reader is None:
        _reader = Rereader(full_corpus())
    return _reader


def richness(text):
    """Ce que la station sait lire dans un texte : (échéances, zones, avis)."""
    from wefax_station.weather.plain_language import parse_area_forecasts
    from wefax_station.weather.rtty_parse import gale_warnings
    from wefax_station.weather.rtty_repair import repair_bulletin

    up = text.upper()
    rep = repair_bulletin(up)[1]
    return rep.get("ok", 0) + rep.get("fixed", 0), len(parse_area_forecasts(up)), len(gale_warnings(up))


def second_reading(frames, period, original):
    """{'texte', 'bilan'} si la seconde lecture vaut au moins l'original, sinon None."""
    if len(frames) < MIN_FRAMES:
        return None
    r = reader()
    text = cut_end(reread_frames(r, frames, period))
    if not text.strip():
        return None
    before, after = richness(original), richness(text)
    if any(b < a for a, b in zip(before, after)):
        return None
    signs = len(re.sub(r"\s", "", text)) or 1
    return {
        "texte": re.sub(r"[\r\n]*\n[\r\n]*", "\n", text.replace("\r\n", "\n").replace("\r", "\n")),
        "bilan": {
            "echeances_original": before[0],
            "echeances_relu": after[0],
            "illisibles_pct": round(100 * text.count("¤") / signs, 1),
            "restituees_pct": round(100 * sum(c.islower() for c in text) / signs, 1),
        },
    }
