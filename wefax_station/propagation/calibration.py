"""Étalonnage de la prévision de propagation sur les cartes réellement reçues par l'opérateur (2.29.0).

Audit du 19/12/2026 : sur 58 cartes, la prévision a donné DDK3 (7 880 kHz) « fermée » le 13/12 à 19:15 et à
21:47 alors que ces cartes avaient 56 % et 63 % de pixels fiables. Le modèle (model.py) est un modèle
général : il ne connaît ni l'antenne, ni le bruit local, ni les habitudes de propagation du lieu.

Le bilan de la prévision (configuration/propagation_bilan.json, une ligne par carte reçue) sert de mesure :
pour chaque fréquence et chaque tranche de deux heures UTC, la part des cartes « bonnes » (au moins
GOOD_PCT % de pixels fiables) est comparée à la probabilité d'ouverture du modèle. La probabilité utilisée
devient un mélange des deux, d'autant plus proche de l'observé qu'il y a de cartes :

    p = (1 − w) · p_modèle + w · p_observé,   w = n / (n + PRIOR_N),   p_observé = (bonnes + 1) / (n + 2)

Deux cartes suffisent pour corriger (poids 1/3) ; dix cartes donnent un poids de 0,71. Les cartes de plus de
MAX_AGE_DAYS jours sont ignorées (saison). Une fréquence jamais reçue à une heure garde la prévision du
modèle seule. Rien n'est envoyé au poste ; aucune dépendance à l'interface.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

GOOD_PCT = 50.0
MIN_CHARTS = 2
PRIOR_N = 4.0
SLOT_H = 2
MAX_AGE_DAYS = 45
RELOAD_S = 600.0


def slot_of(hour: int) -> int:
    return (int(hour) % 24) // SLOT_H


def slot_label(slot: int) -> str:
    return f"{slot * SLOT_H:02d}-{(slot * SLOT_H + SLOT_H) % 24:02d} h UTC"


class ForecastCalibration:
    def __init__(self, path=None):
        self.path = Path(path) if path else None
        self.cells = {}  # (station, tranche) -> [n, bonnes, somme %]
        self._loaded_at = 0.0
        self._mtime = None

    # ------------------------------------------------------------------ données
    def load_rows(self, rows, now=None):
        now = now or datetime.now(timezone.utc)
        cells = {}
        for r in rows or ():
            try:
                t = datetime.fromisoformat(str(r["utc"]))
                if t.tzinfo is None:
                    t = t.replace(tzinfo=timezone.utc)
                pct = float(r["pixels_fiables_pct"])
                sid = str(r["station"])
            except (KeyError, TypeError, ValueError):
                continue
            if (now - t).total_seconds() > MAX_AGE_DAYS * 86400:
                continue
            c = cells.setdefault((sid, slot_of(t.hour)), [0, 0, 0.0])
            c[0] += 1
            c[1] += 1 if pct >= GOOD_PCT else 0
            c[2] += pct
        self.cells = cells
        return len(cells)

    def reload(self, force=False):
        if self.path is None:
            return
        if not force and time.monotonic() - self._loaded_at < RELOAD_S and self._loaded_at:
            return
        self._loaded_at = time.monotonic()
        try:
            mtime = self.path.stat().st_mtime
        except OSError:
            self.cells = {}
            return
        if mtime == self._mtime and not force:
            return
        self._mtime = mtime
        try:
            rows = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            rows = []
        self.load_rows(rows if isinstance(rows, list) else [])

    # ------------------------------------------------------------------ correction
    def cell(self, station_id, when):
        self.reload()
        c = self.cells.get((str(station_id), slot_of(when.hour)))
        if not c or c[0] < MIN_CHARTS:
            return None
        n, good, total = c
        return {"n": n, "good": good, "mean_pct": total / n, "p_obs": (good + 1.0) / (n + 2.0),
                "weight": n / (n + PRIOR_N), "slot": slot_label(slot_of(when.hour))}

    def adjust(self, fc, station_id, when):
        """Corrige en place une prévision (dict de model.path_forecast) ; renvoie fc."""
        c = self.cell(station_id, when)
        if c is None or fc is None:
            return fc
        import math

        p_model = float(fc["p_open"])
        p = (1.0 - c["weight"]) * p_model + c["weight"] * c["p_obs"]
        fc["p_open_model"] = p_model
        fc["p_open"] = p
        fc["score_db"] = float(fc["score_db"]) - 10.0 * math.log10(max(1e-3, p_model)) + 10.0 * math.log10(max(1e-3, p))
        fc["calibration"] = c
        absorb = float(fc.get("absorption_db", 0.0))
        if p < 0.2:
            fc["verdict"] = "fermée (au-dessus de la MUF)"
        elif absorb > 15.0:
            fc["verdict"] = "très absorbée (jour)"
        elif p < 0.6:
            fc["verdict"] = "incertaine (près de la MUF)"
        elif absorb > 8.0:
            fc["verdict"] = "absorbée"
        else:
            fc["verdict"] = "ouverte"
        return fc

    def summary(self):
        """Texte court pour la fenêtre « Prévision de propagation »."""
        self.reload()
        used = [(k, v) for k, v in self.cells.items() if v[0] >= MIN_CHARTS]
        if not used:
            return ""
        n = sum(v[0] for _k, v in used)
        return (f"Étalonnage sur vos cartes : {len(used)} couple(s) fréquence × tranche de 2 h corrigé(s) "
                f"({n} cartes de moins de {MAX_AGE_DAYS} jours).")
