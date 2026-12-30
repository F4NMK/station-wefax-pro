"""Recherche, dans les archives, des réceptions précédentes d'une même carte (rediffusions) — 2.27.0.

Une carte rediffusée porte le même code de programme que l'originale (ASXX, FSXX36, ASUK…). La ressemblance
réelle est vérifiée ensuite sur l'image (dsp/chart_fusion.same_chart) : le code seul ne suffit pas (DWD :
FUXX500 de 06:51 et de 09:30 sont deux cartes différentes).
"""

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import cv2

from wefax_station.core.reception_history import DERIVED_SUFFIXES as DERIVED
from wefax_station.core.schedules import BROADCAST_SCHEDULES_UTC, chart_slots_around
from wefax_station.core.stations import WEFAX_STATIONS

MAX_AGE_H = 14.0
PARTIAL_DIR = "partielles"  # 2.27.2 — fragments (carte prise en cours de route ou interrompue) aussi
MAX_COPIES = 3


def _when(meta):
    for key in ("utc_debut", "utc_reception_fin"):
        try:
            v = datetime.fromisoformat(str(meta.get(key)))
            return v if v.tzinfo else v.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            continue
    return None


def product_key(meta):
    """2.27.2 — identité de la carte diffusée, d'après le programme : même clé = même carte.

    Le code seul ne suffit pas (ASXX de 10:50 = analyse 06Z, ASXX de 16:36 = analyse 12Z : même fond, isobares
    voisines, 37 % de blocs ressemblants sur les cartes du 12/12). Clés :
    - « rediffusion de HH:MM » (DWD) : la diffusion d'origine, même jour ;
    - « (18Z) » (Northwood) : l'heure de référence de l'analyse ;
    - sinon : le créneau du programme le plus proche du début de la carte (±4 min), s'il porte le même code.
    None si la carte ne peut pas être rattachée au programme."""
    meta = meta or {}
    code = meta.get("programme_code")
    label = str(meta.get("programme") or "")
    t = _when(meta)
    if not code or t is None:
        return None
    m = re.search(r"rediffusion de (\d{1,2}):(\d{2})", label)
    if m:
        return ("diffusion", code, t.date().isoformat(), int(m.group(1)), int(m.group(2)))
    m = re.search(r"\((\d{2})Z\)", label)
    if m:
        return ("reference", code, m.group(1))
    fam = next((s.get("family") for s in WEFAX_STATIONS if s.get("id") == meta.get("station")), None)
    near = chart_slots_around(BROADCAST_SCHEDULES_UTC.get(fam) or (), t, before_s=240, after_s=240)
    if not near:
        return None
    ts, c, _desc = min(near, key=lambda x: abs((x[0] - t).total_seconds()))
    if c != code:
        return None
    return ("diffusion", code, ts.date().isoformat(), ts.hour, ts.minute)


def _echoes_separated(stem, suffix):
    try:
        meta = json.loads((stem.parent / f"{stem.name}{suffix}.json").read_text(encoding="utf-8"))
        done = meta.get("seconde_passe") or {}
        return bool(done.get("echos") or done.get("qrm_corrige") or done.get("methode"))
    except (OSError, ValueError, AttributeError):
        return False


def _best_version(stem):
    """Décodée et confiance d'une carte archivée. 2.43.0 — la seconde passe n'est prise que si échos ou parasite du secteur y ont été corrigés :
    l'ancienne (boucle à verrouillage de phase) est moins bonne que la première à tous les niveaux mesurés (2.42.0)."""
    det = stem.parent / "details"
    for suffix in ("_2e_passe", ""):
        if suffix and not _echoes_separated(stem, suffix):
            continue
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
    cartes = stem.parent.parent if stem.parent.name == PARTIAL_DIR else stem.parent
    roots = [cartes, cartes / PARTIAL_DIR]
    try:
        day_dir = cartes.parent
        prev = day_dir.parent / (datetime.strptime(day_dir.name, "%Y-%m-%d") - timedelta(days=1)).strftime("%Y-%m-%d")
        roots += [prev / cartes.name, prev / cartes.name / PARTIAL_DIR]
    except ValueError:
        pass
    key0 = product_key(meta)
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
            key = product_key(m)
            same = None if (key0 is None or key is None) else key == key0
            if same is False:
                continue  # le programme dit que ce n'est pas la même carte
            img, conf, p2 = _best_version(js.with_suffix(""))
            if img is None:
                continue
            llr = img.with_name(img.name.replace("_decodee.png", "_llr.png"))  # 2.52.0
            found.append({"stem": js.with_suffix(""), "decodee": img, "confiance": conf, "seconde_passe": p2,
                          "llr": llr if llr.exists() else None,
                          "meta": m, "quand": t, "partielle": root.name == PARTIAL_DIR,
                          "meme_produit": same})
    found.sort(key=lambda d: d["quand"], reverse=True)
    return found[:max_copies]


def load_gray(path):
    if path is None:
        return None
    img = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
    return img
