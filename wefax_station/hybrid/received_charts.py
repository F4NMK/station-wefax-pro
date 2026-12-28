"""Cartes du jour déjà bien reçues : leur rediffusion laisse la place à autre chose (2.48.0).

Décision de F4NMK du 28/12/2026 : « ce qui compte c'est que les cartes du jour soient les meilleures possibles, donc OK pour
ne pas perdre de temps à la recharger de nouveau si elles sont déjà bien reçues, et privilégier le créneau pour recevoir
autre chose comme une carte WEFAX sur une autre station ou un bulletin ».

Une rediffusion n'est superflue que si la MÊME carte (core/chart_copies.product_key : diffusion d'origine ou heure de
référence) a été reçue depuis son début, jusqu'à son STOP, avec un indice de lisibilité d'au moins 85 sur 100, seule ou après
fusion. Tout le reste garde sa priorité : une carte abîmée, incomplète, jugée illisible par l'opérateur ou jamais reçue sera
reprise à sa rediffusion, et fusionnée. Du 25 au 28/12, 10 réceptions sur 63 et 5 fusions sur 6 atteignaient ce niveau.
"""

import json
import time
from datetime import timedelta
from pathlib import Path

from wefax_station.core.chart_copies import product_key
from wefax_station.core.errors import note_swallowed
from wefax_station.core.schedules import chart_slots_around
from wefax_station.core.stations import WEFAX_STATIONS

GOOD_PCT = 85.0
MIN_LINES = 300
MAX_AGE_H = 14.0  # comme la fusion : au-delà, ce n'est plus la même carte
CACHE_S = 45.0


def well_received(meta):
    """Vrai si cette réception (ou cette fusion) n'a plus rien à gagner.

    2.48.1 — la seconde passe ne compte pas : son image, lissée ou ramenée à deux tons, n'a presque plus ni point isolé ni gris,
    et l'indice y monte à 97-100 même quand la carte reçue vaut 54 (DDH3 du 28/12 à 08:28). La carte serait restée abîmée."""
    try:
        good = float(meta.get("lisibilite_pct") or 0.0) >= GOOD_PCT and int(meta.get("lines") or 0) >= MIN_LINES
    except (TypeError, ValueError):
        return False
    whole = bool(meta.get("debut_recu") or meta.get("fusion")) and "STOP" in str(meta.get("reason") or "").upper()
    return good and whole and str(meta.get("avis_operateur") or "") not in ("illisible", "moyenne")


class ReceivedCharts:
    """Lit les fiches des cartes d'hier et d'aujourd'hui, au plus toutes les 45 s."""

    def __init__(self, day_dirs):
        self._day_dirs = day_dirs  # fonction : maintenant -> dossiers de réception
        self._read_at, self._good = -1e9, {}

    def refresh(self, now, force=False):
        mono = time.monotonic()
        if not force and mono - self._read_at < CACHE_S:
            return
        self._read_at, good = mono, {}
        for day in self._day_dirs(now):
            for f in (Path(day) / "cartes").glob("*.json"):
                if f.stem.endswith("_2e_passe"):
                    continue
                try:
                    meta = json.loads(f.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if not isinstance(meta, dict) or not well_received(meta):
                    continue
                key = product_key(meta)
                if key is not None:
                    good.setdefault(key, []).append((str(meta.get("utc_reception_fin") or ""), float(meta["lisibilite_pct"])))
        self._good = good

    def satisfied(self, fam, slots, now):
        """{(h, m): lisibilité} des rediffusions proches (±1 h) dont la carte est déjà bien reçue."""
        out = {}
        try:
            self.refresh(now)
            sid = next((s["id"] for s in WEFAX_STATIONS if s.get("family") == fam), None)
            if not self._good or sid is None:
                return out
            for t, code, desc in chart_slots_around(slots, now, before_s=3600, after_s=3600):
                if "rediffusion" not in desc.lower():
                    continue
                key = product_key({"programme_code": code, "programme": desc, "utc_debut": t.isoformat(), "station": sid})
                oldest = (t - timedelta(hours=MAX_AGE_H)).isoformat()
                best = max((q for end, q in self._good.get(key, ()) if oldest <= end <= t.isoformat()), default=None)
                if best is not None:
                    out[(t.hour, t.minute)] = best
        except Exception as exc:
            note_swallowed("hybrid.received_charts", exc)
        return out
