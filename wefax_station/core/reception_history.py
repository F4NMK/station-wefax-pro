"""Qualité des cartes reçues, par fréquence et par heure UTC, apprise sur l'historique de l'opérateur.

Pourquoi : le choix « fréquence de jour / fréquence de nuit » et le bonus de propagation fixe
(weather/reliability.propagation_bonus_db) sont des règles générales. La bonne fréquence dépend en réalité
du lieu de réception, de la saison, du cycle solaire, de l'antenne et du bruit local de chaque station
d'écoute. Les fiches JSON enregistrées avec chaque carte donnent la mesure réelle (% de pixels fiables) :
on en tire, pour chaque fréquence et chaque heure, une note propre à l'opérateur.

Règles :
* cartes de moins de MAX_AGE_DAYS jours, au moins MIN_LINES lignes (les morceaux ne comptent pas) ;
* heure prise à ±HOUR_WINDOW h autour de l'heure visée (sur 24 h, minuit compris) ;
* moyenne pondérée par l'ancienneté (demi-vie HALF_LIFE_DAYS jours) ;
* une note n'existe qu'avec au moins MIN_CHARTS cartes ;
* un conseil n'est donné que si au moins deux fréquences de la famille ont une note et que la meilleure
  dépasse la suivante d'au moins MIN_MARGIN points. Sinon : aucun conseil, les règles générales décident.

Limite connue : une fréquence jamais écoutée à une heure donnée n'a pas de note ; ce sont les mesures de
propagation (veille, scan) qui la font essayer. Aucune dépendance à l'interface.
"""

import json
import time
from datetime import datetime, timezone
from pathlib import Path

MAX_AGE_DAYS = 45
MIN_LINES = 300
HOUR_WINDOW = 1.5
HALF_LIFE_DAYS = 14.0
MIN_CHARTS = 2
MIN_MARGIN = 8.0
RELOAD_S = 600.0


def _hour_distance(a, b):
    d = abs(float(a) - float(b)) % 24.0
    return min(d, 24.0 - d)


# 2.27.0 — fiches dérivées d'une réception (seconde passe, fusion de rediffusions) : ce ne sont pas des réceptions
# de plus. Comptées, elles doublaient le poids d'une carte dans la note de la fréquence (et la fusion, plus propre
# que chaque copie, aurait flatté la fréquence de la dernière copie).
DERIVED_SUFFIXES = ("_2e_passe", "_fusion")


def is_derived_chart(path):
    return Path(path).stem.endswith(DERIVED_SUFFIXES)


def read_chart_record(path):
    """(station, datetime UTC, % fiable, lignes) d'une fiche de carte, ou None si inutilisable."""
    if is_derived_chart(path):
        return None
    try:
        j = json.loads(Path(path).read_text(encoding="utf-8"))
        t = datetime.fromisoformat(str(j["utc_reception_fin"]))
        st = str(j.get("station") or "").strip()
        pct = j.get("pixels_fiables_pct")
        if pct is None:
            pct = j.get("lignes_exploitables_pct")
        lines = int(j.get("lines") or 0)
    except Exception:
        return None
    if not st or st == "?" or pct is None:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return st, t, float(pct), lines


class ReceptionHistory:
    def __init__(self, receptions_root=None):
        self.root = Path(receptions_root) if receptions_root else None
        self.records = []  # (station, datetime UTC, pct)
        self._loaded_at = 0.0
        self._seen = set()

    # ------------------------------------------------------------------ données
    def add(self, station, when, pct, lines=MIN_LINES, key=None):
        if key is not None:
            if key in self._seen:
                return
            self._seen.add(key)
        if not station or pct is None or int(lines) < MIN_LINES:
            return
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        self.records.append((str(station), when, float(pct)))

    def reload(self, force=False, now=None):
        """Relit les fiches (au plus toutes les RELOAD_S secondes). Renvoie le nombre de cartes retenues."""
        if self.root is None:
            return len(self.records)
        if not force and self._loaded_at and time.monotonic() - self._loaded_at < RELOAD_S:
            return len(self.records)
        self._loaded_at = time.monotonic()
        now = now or datetime.now(timezone.utc)
        if not self.root.is_dir():
            return len(self.records)
        for day in sorted(self.root.iterdir()):
            try:
                d = datetime.strptime(day.name, "%Y-%m-%d").replace(tzinfo=timezone.utc)
            except ValueError:
                continue
            if (now - d).days > MAX_AGE_DAYS + 1:
                continue
            for f in (day / "cartes").glob("2*_*.json"):
                key = str(f)
                if key in self._seen:
                    continue
                rec = read_chart_record(f)
                self._seen.add(key)
                if rec is not None:
                    self.add(rec[0], rec[1], rec[2], rec[3])
        return len(self.records)

    # ------------------------------------------------------------------ notes
    def score(self, station, utc_hour, now=None):
        """(note 0..100, nombre de cartes) de la fréquence à cette heure, ou (None, n) si trop peu de cartes."""
        now = now or datetime.now(timezone.utc)
        wsum = vsum = 0.0
        n = 0
        for st, t, pct in self.records:
            if st != station:
                continue
            age_d = (now - t).total_seconds() / 86400.0
            if age_d < 0 or age_d > MAX_AGE_DAYS:
                continue
            if _hour_distance(t.hour + t.minute / 60.0, utc_hour) > HOUR_WINDOW:
                continue
            w = 0.5 ** (age_d / HALF_LIFE_DAYS)
            wsum += w
            vsum += w * pct
            n += 1
        if n < MIN_CHARTS or wsum <= 0:
            return None, n
        return vsum / wsum, n

    def advice(self, station_ids, utc_hour, now=None):
        """Meilleure fréquence de la famille d'après l'historique : (id, raison) ou (None, raison)."""
        notes = []
        for sid in station_ids:
            s, n = self.score(sid, utc_hour, now)
            if s is not None:
                notes.append((s, n, sid))
        if len(notes) < 2:
            return None, "historique insuffisant à cette heure"
        notes.sort(reverse=True)
        (s1, n1, best), (s2, _n2, second) = notes[0], notes[1]
        if s1 - s2 < MIN_MARGIN:
            return None, f"{best} et {second} équivalents à cette heure ({s1:.0f} / {s2:.0f} %)"
        return best, (
            f"historique de vos cartes vers {int(utc_hour) % 24:02d} h UTC : {best} {s1:.0f} % de pixels "
            f"fiables ({n1} cartes) contre {s2:.0f} % sur {second}"
        )

    def table(self, station_ids, now=None, step_h=2):
        """Lignes de texte : note par fréquence et par tranche horaire (pour l'affichage)."""
        hours = list(range(0, 24, step_h))
        head = "Heure UTC  " + "".join(f"{sid:>9}" for sid in station_ids)
        out = [head, "-" * len(head)]
        for h in hours:
            cells = []
            for sid in station_ids:
                s, n = self.score(sid, h + step_h / 2.0, now)
                cells.append(f"{s:6.0f} %{'':1}" if s is not None else (f"  ({n})   " if n else "    ·    "))
            out.append(f"{h:02d}-{(h + step_h) % 24:02d} h   " + "".join(f"{c:>9}" for c in cells))
        return out
