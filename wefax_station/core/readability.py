"""Indice de lisibilité d'une carte WEFAX (2.29.0).

Audit du 19/12/2026 : le « % de pixels fiables » mesure la confiance du démodulateur, pas ce que voit l'œil.
Les cartes de nuit sur 3 855 kHz du 13/12, jugées « vraiment pas jolies » par l'opérateur, avaient 57 % de
pixels fiables ; d'autres cartes au même chiffre se lisaient bien. Ce qui les rend pénibles à lire, c'est le
semis de points isolés (bruit impulsif) et le fond grisé (bruit de fond qui remplit le blanc).

L'indice part du % de pixels fiables et le diminue selon deux mesures faites sur l'image décodée :

* points isolés : pixels noirs qui ont au plus un voisin noir, ou blancs qui ont au plus un voisin blanc
  (un trait, même fin, a deux voisins au moins), en % de l'image. Sur 40 cartes reçues par F4NMK du 10 au
  12/12 : 0,06 à 0,4 % pour les cartes de jour nettes, 0,65 à 0,92 % pour les cartes de nuit sur 3 855 kHz ;
* fond grisé : pixels de niveau intermédiaire (60 à 190), en % de l'image : 4 à 19 % pour des cartes nettes
  (certaines cartes du DWD ont des aplats gris), 24 à 26 % pour les cartes de nuit bruitées.

    lisibilité = pixels fiables × (1 − pénalité),
    pénalité = k · (25 · (isolés − 0,3 %) + 0,8 · (gris − 15 %)), bornée entre 0 et 0,5

Le coefficient k (1 par défaut) s'étalonne sur l'avis de l'opérateur (fenêtre Historique : « lisible »,
« moyenne », « illisible ») dès que AVIS_MIN cartes ont reçu un avis : k est choisi pour que l'indice range
les cartes dans le même ordre que l'opérateur. Fichier : configuration/lisibilite.json.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

ISO_FREE = 0.003
GRAY_FREE = 0.15
ISO_W = 25.0
GRAY_W = 0.8
MAX_PENALTY = 0.5
AVIS_MIN = 8
K_CHOICES = (0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0)
AVIS_SCORE = {"lisible": 1.0, "moyenne": 0.5, "illisible": 0.0}


def noise_metrics(img):
    """{"isoles_pct", "gris_pct"} d'une image décodée (niveaux de gris 0-255), ou None."""
    try:
        import cv2

        a = np.asarray(img)
        if a.ndim == 3:
            a = a[..., 0]
        a = np.ascontiguousarray(a.astype(np.uint8))
        if a.size < 10000:
            return None
        h = a.shape[0]
        a = a[int(h * 0.03): max(int(h * 0.03) + 1, int(h * 0.97))]  # bords (phasage, fin) exclus
        k = np.ones((3, 3), np.float32)
        k[1, 1] = 0.0
        d = (a < 128).astype(np.uint8)
        w = 1 - d
        nd = cv2.filter2D(d, -1, k, borderType=cv2.BORDER_REPLICATE)
        nw = cv2.filter2D(w, -1, k, borderType=cv2.BORDER_REPLICATE)
        iso = float(np.mean((d == 1) & (nd <= 1)) + np.mean((w == 1) & (nw <= 1)))
        gray = float(np.mean((a > 60) & (a < 190)))
    except Exception:
        return None
    return {"isoles_pct": round(iso * 100.0, 2), "gris_pct": round(gray * 100.0, 1)}


def penalty(metrics, k=1.0):
    if not metrics:
        return 0.0
    iso = float(metrics.get("isoles_pct", 0.0)) / 100.0
    gray = float(metrics.get("gris_pct", 0.0)) / 100.0
    p = ISO_W * max(0.0, iso - ISO_FREE) + GRAY_W * max(0.0, gray - GRAY_FREE)
    return max(0.0, min(MAX_PENALTY, float(k) * p))


def readability_pct(pixels_pct, metrics, k=1.0):
    if pixels_pct is None:
        return None
    return round(float(pixels_pct) * (1.0 - penalty(metrics, k)), 1)


# ------------------------------------------------------------------ étalonnage sur l'avis de l'opérateur
class ReadabilityCalibration:
    def __init__(self, path=None):
        self.path = Path(path) if path else None
        self.k = 1.0
        self.n_avis = 0
        try:
            if self.path and self.path.is_file():
                d = json.loads(self.path.read_text(encoding="utf-8"))
                self.k = float(d.get("k", 1.0))
                self.n_avis = int(d.get("avis", 0))
        except (OSError, ValueError, TypeError):
            self.k, self.n_avis = 1.0, 0

    def save(self):
        if self.path is None:
            return
        from wefax_station.storage.atomic import atomic_json

        atomic_json(self.path, {"schema": 1, "k": self.k, "avis": self.n_avis})

    @staticmethod
    def _concordance(pairs):
        """Part des couples de cartes que l'indice range comme l'opérateur (avis différents seulement)."""
        ok = tot = 0
        for i in range(len(pairs)):
            for j in range(i + 1, len(pairs)):
                (si, ai), (sj, aj) = pairs[i], pairs[j]
                if ai == aj:
                    continue
                tot += 1
                if (si - sj) * (ai - aj) > 0:
                    ok += 1
                elif si == sj:
                    ok += 0.5
        return ok / tot if tot else 0.0

    def fit(self, records):
        """records : [(pixels %, métriques, avis)] ; choisit k. Renvoie (k, concordance) ou None si trop peu."""
        rows = [(float(p), m, AVIS_SCORE[a]) for p, m, a in records if p is not None and a in AVIS_SCORE and m]
        if len(rows) < AVIS_MIN or len({a for _p, _m, a in rows}) < 2:
            return None
        best = None
        for k in K_CHOICES:
            c = self._concordance([(readability_pct(p, m, k), a) for p, m, a in rows])
            if best is None or c > best[1] + 1e-9 or (abs(c - best[1]) < 1e-9 and abs(k - 1.0) < abs(best[0] - 1.0)):
                best = (k, c)
        self.k, self.n_avis = best[0], len(rows)
        self.save()
        return best


def chart_opinions(receptions_root, max_days=60):
    """[(pixels %, métriques, avis)] des fiches de carte qui portent un avis de l'opérateur."""
    out = []
    root = Path(receptions_root)
    if not root.is_dir():
        return out
    days = sorted((d for d in root.iterdir() if d.is_dir()), reverse=True)[:max_days]
    for day in days:
        for js in (day / "cartes").glob("2*_*.json"):
            try:
                j = json.loads(js.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if j.get("avis_operateur") in AVIS_SCORE:
                m = j.get("bruit") or _metrics_from_decoded(js)
                out.append((j.get("pixels_fiables_pct"), m, j["avis_operateur"]))
    return out


def _metrics_from_decoded(js):
    """2.31.2 — carte archivée avant 2.30.0 (fiche sans « bruit ») : métriques recalculées sur l'image décodée
    gardée dans details/. Le 19/12, 15 des 19 avis de F4NMK portaient sur de telles cartes et l'étalonnage
    restait impossible (« 19 sur 8 nécessaires »)."""
    p = Path(js).parent / "details" / (Path(js).stem + "_decodee.png")
    if not p.is_file():
        return None
    try:
        from PIL import Image

        return noise_metrics(np.asarray(Image.open(p).convert("L")))
    except Exception:
        return None
