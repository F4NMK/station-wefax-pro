"""Horloge de chaque émetteur, apprise des cartes reçues (2.55.0).

Une carte de Northwood penche toujours de la même façon : −0,07 colonne par ligne, soit 91 colonnes du haut au bas (24 cartes du
01 et du 02/01/2027 chez F4NMK : −0,058 à −0,083). Ce n'est pas la carte son, que le DWD trouve juste à 2 ppm près : l'horloge
de l'émetteur est décalée d'environ 39 millionièmes. Or l'inclinaison n'était corrigée qu'en fin de carte, et seulement si elle
se mesurait : avec du bruit, une carte sur quatre restait penchée (GYA2 du 02/01 à 05:11).

L'écart de chaque émetteur est donc retenu dans configuration/horloge_emetteurs.json et appliqué dès la première ligne. Rien
n'est écrit d'avance dans le programme : il faut au moins trois cartes bien mesurées et d'accord entre elles. Au premier
lancement, elles sont relues dans les fiches des cartes déjà reçues.
"""

# SPDX-FileCopyrightText: 2026 F4NMK
# SPDX-License-Identifier: EUPL-1.2

from __future__ import annotations

import json
from pathlib import Path

LINE_PX = 1809
MIN_CHARTS = 3
KEEP = 15
SPREAD_PPM = 6.0  # écart toléré entre les mesures (médiane des écarts à la médiane)
MIN_PPM = 4.0  # en dessous, l'émetteur est à l'heure
MAX_PPM = 120.0
MIN_LINES = 700  # une carte plus courte donne une pente trop vague


def site(callsign):
    """Émetteurs d'un même centre : une seule horloge (DDH3, DDK3, DDK6 ; GYA1 à GYA3)."""
    c = str(callsign or "").strip().upper()
    if c[:2] == "DD":
        return "DWD"
    return c[:3]


def _median(v):
    v = sorted(v)
    n = len(v)
    return v[n // 2] if n % 2 else 0.5 * (v[n // 2 - 1] + v[n // 2])


def slope_to_ppm(px_per_line):
    return float(px_per_line) / LINE_PX * 1e6


class StationClocks:
    def __init__(self, path, archive=None):
        self.path = Path(path)
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            self.data = {str(k): [float(x) for x in v][-KEEP:] for k, v in d.items() if isinstance(v, list)}
        except (OSError, ValueError, TypeError, AttributeError):
            self.data = self._from_archive(archive) if archive is not None else {}
            if self.data:
                self._save()

    @staticmethod
    def _from_archive(folder):
        """Pentes notées dans les fiches des cartes déjà reçues. Une pente nulle veut dire « droite » ou « non mesurée » :
        elle n'est comptée que si la plupart des cartes de l'émetteur sont droites."""
        found = {}
        for f in sorted(Path(folder).glob("*/cartes/*.json"))[-400:]:
            if "_2e_passe" in f.name or "_fusion" in f.name:
                continue
            try:
                m = json.loads(f.read_text(encoding="utf-8"))
                if int(m["lines"]) >= MIN_LINES and "horloge_emetteur_ppm" not in m:
                    found.setdefault(site(m["station"]), []).append(slope_to_ppm(m["slant_px_per_line"]))
            except (OSError, ValueError, KeyError, TypeError):
                continue
        out = {}
        for k, v in found.items():
            tilted = [x for x in v if x]
            out[k] = (tilted if len(tilted) >= 0.6 * len(v) else v)[-KEEP:]
        return out

    def offset_ppm(self, callsign):
        """Écart à appliquer (ppm), 0.0 si l'émetteur est à l'heure, inconnu, ou si ses mesures ne s'accordent pas."""
        v = self.data.get(site(callsign), [])
        if len(v) < MIN_CHARTS:
            return 0.0
        m = _median(v)
        if abs(m) < MIN_PPM or _median([abs(x - m) for x in v]) > SPREAD_PPM:
            return 0.0
        return m

    def learn(self, callsign, ppm):
        """Écart total mesuré sur une carte (déjà appliqué + pente restante)."""
        k = site(callsign)
        if not k or not abs(float(ppm)) <= MAX_PPM:
            return
        self.data[k] = (self.data.get(k, []) + [round(float(ppm), 2)])[-KEEP:]
        self._save()

    def _save(self):
        from wefax_station.storage.atomic import atomic_json

        try:
            atomic_json(self.path, self.data)
        except OSError:
            pass
