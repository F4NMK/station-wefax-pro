"""Recherche, dans les archives, des réceptions précédentes d'une même carte (rediffusions) — 2.27.0.

Une carte rediffusée porte le même code de programme que l'originale (ASXX, FSXX36, ASUK…). La ressemblance
réelle est vérifiée ensuite sur l'image (dsp/chart_fusion.same_chart) : le code seul ne suffit pas (DWD :
FUXX500 de 06:51 et de 09:30 sont deux cartes différentes).
"""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import cv2

from wefax_station.core.reception_history import DERIVED_SUFFIXES as DERIVED

MAX_AGE_H = 14.0
MAX_COPIES = 3


def _when(meta):
    for key in ("utc_debut", "utc_reception_fin"):
        try:
            v = datetime.fromisoformat(str(meta.get(key)))
            return v if v.tzinfo else v.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            continue
    return None


def _best_version(stem):
    """Décodée et confiance d'une carte archivée : celles de la seconde passe si elle a été gardée."""
    det = stem.parent / "details"
    for suffix in ("_2e_passe", ""):
        img = det / f"{stem.name}{suffix}_decodee.png"
        if img.exists():
            conf = det / f"{stem.name}{suffix}_confiance.png"
            return img, (conf if conf.exists() else None), bool(suffix)
    return None, None, False


def find_copies(stem, meta, max_age_h=MAX_AGE_H, max_copies=MAX_COPIES):
    """Réceptions précédentes de la carte `stem` (même code de programme, moins de `max_age_h` heures),
    de la plus récente à la plus ancienne : liste de dicts {stem, decodee, confiance, seconde_passe, meta}."""
    stem = Path(stem)
    code = (meta or {}).get("programme_code")
    t0 = _when(meta or {})
    if not code or t0 is None:
        return []
    cartes = stem.parent
    roots = [cartes]
    try:
        day_dir = cartes.parent
        prev = day_dir.parent / (datetime.strptime(day_dir.name, "%Y-%m-%d") - timedelta(days=1)).strftime("%Y-%m-%d")
        roots.append(prev / cartes.name)
    except ValueError:
        pass
    found = []
    for root in roots:
        if not root.is_dir():
            continue
        for js in root.glob("*.json"):
            name = js.stem
            if name == stem.name or any(name.endswith(d) for d in DERIVED):
                continue
            try:
                m = json.loads(js.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if m.get("programme_code") != code:
                continue
            t = _when(m)
            if t is None or not (timedelta(minutes=5) <= t0 - t <= timedelta(hours=max_age_h)):
                continue
            img, conf, p2 = _best_version(js.with_suffix(""))
            if img is None:
                continue
            found.append({"stem": js.with_suffix(""), "decodee": img, "confiance": conf, "seconde_passe": p2,
                          "meta": m, "quand": t})
    found.sort(key=lambda d: d["quand"], reverse=True)
    return found[:max_copies]


def load_gray(path):
    if path is None:
        return None
    img = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
    return img
