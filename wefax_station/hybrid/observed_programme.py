"""2.9.3 — Programme observé : créneaux WEFAX réellement émis, d'après les START reçus.

Le 19/11/2026, DDK3 était fort toute la matinée, et les cartes de 07:17, 07:43, 08:04 et 08:17 ont été
reçues ; mais aucun START n'a été entendu à 07:30, 08:30 ni 08:42, alors que le programme intégré
(NOAA, information du 24/07/2024) les annonce. Rien ne permet de dire, sur une seule matinée, si ces cartes
ne sont plus émises ou si leur START a été manqué. Ce relevé tient donc les comptes jour après jour :
* « reçu » : un START entendu à ±4 min de l'heure du programme ;
* « muet » : le poste écoutait la famille à l'heure prévue, sans carte en cours de tracé, avec un signal
  correct, et aucun START n'est venu dans les 4 min.
Un créneau muet au moins 3 jours et jamais reçu est signalé à l'opérateur (« à vérifier »). Fichier :
configuration/programme_observe.json (aucun réseau).

2.28.0 — recalage (audit du 19/12) :
* chaque START est relevé avec son écart au créneau le plus proche (jusqu'à ±15 min) ; quand les deux
  derniers écarts d'un créneau, sur deux jours différents au moins, concordent à 2,5 min près, le créneau
  est « recalé » de leur médiane : la carte de 18:51 du 13/12 (START 4 min 41 s après 18:47) est nommée et
  attendue à l'heure où le DWD l'émet vraiment ;
* un créneau muet au moins RETIRE_DAYS jours différents et jamais reçu sort de l'attente (l'automatisme
  ne l'attend plus et ne le nomme plus) ; il y revient dès qu'un START y est entendu. Le programme officiel
  n'est pas modifié : seul l'usage qu'en fait l'automatisme change.

2.46.0 — créneaux douteux : la carte d'altitude de 09:30 n'a jamais été vue, mais le poste l'attendait chaque matin et
laissait commencer sans lui le bulletin de 09:30. Il partait 71 s plus tard, trop tôt pour que le créneau soit jugé « muet » : il
ne l'apprenait donc jamais. Une écoute qui couvre l'heure dite et la minute suivante compte maintenant (« jours_court »). Après
DOUBT_DAYS jours différents sans START, le créneau ne retient plus un bulletin ; il reste écouté quand aucun bulletin n'est dû, et
il est attendu de nouveau au bout de DOUBT_VALID_DAYS jours sans nouvelle preuve."""

from wefax_station.core.errors import note_swallowed
import json
from datetime import datetime, timedelta

MATCH_S = 240
LISTEN_BEFORE_S = 30
LISTEN_AFTER_S = 120
SUSPECT_DAYS = 3
RECAL_WINDOW_S = 900  # 2.28.0 — un START à moins de 15 min d'un créneau en donne l'écart
RECAL_MIN_S = 60  # écart en dessous duquel le créneau n'est pas recalé
RECAL_SPREAD_S = 150  # concordance exigée entre les derniers écarts
LISTEN_SHORT_S = 60  # 2.46.0 — écoute minimale après l'heure pour qu'un départ vers un bulletin laisse une trace
DOUBT_DAYS = 2  # jours différents sans START avant de ne plus retenir un bulletin
DOUBT_VALID_DAYS = 7  # au-delà, le créneau est attendu de nouveau
RETIRE_DAYS = 5  # jours muets (jamais reçu) avant de sortir un créneau de l'attente


class ObservedProgramme:
    def __init__(self, path=None):
        self.path = path
        self.data = {}
        self._listened = {}  # (fam, date, HH:MM) -> bool (écoute conforme à l'heure prévue)
        self._short = {}  # 2.46.0 — idem, de 30 s avant à 60 s après seulement
        self._evaluated = set()
        try:
            if path and path.is_file():
                d = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(d.get("familles"), dict):
                    self.data = d["familles"]
        except Exception:
            self.data = {}

    def save(self):
        if not self.path:
            return
        try:
            from wefax_station.storage.atomic import atomic_json

            atomic_json(self.path, {"schema": "programme-observe-1", "familles": self.data})
        except Exception as _exc:
            note_swallowed("hybrid.observed_programme:57", _exc)

    def _rec(self, fam, hm):
        return self.data.setdefault(fam, {}).setdefault(hm, {"recu": 0, "muet": 0, "jours_recu": [], "jours_muet": []})

    # ------------------------------------------------------------------ recalage (2.28.0)
    def offset_s(self, fam, hm):
        """Écart appris (secondes, signé) du créneau HH:MM, ou 0 s'il n'est pas établi."""
        rec = (self.data.get(fam) or {}).get(hm) or {}
        pts = [p for p in (rec.get("ecarts") or []) if isinstance(p, (list, tuple)) and len(p) == 2][-3:]
        if len(pts) < 2 or len({d for d, _o in pts[-2:]}) < 2:
            return 0
        last = sorted(float(o) for _d, o in pts[-2:])
        if last[-1] - last[0] > RECAL_SPREAD_S:
            return 0
        med = sorted(float(o) for _d, o in pts)[len(pts) // 2] if len(pts) == 3 else sum(last) / 2.0
        return int(round(med)) if abs(med) >= RECAL_MIN_S else 0

    def retired(self, fam, hm):
        """Créneau muet au moins RETIRE_DAYS jours différents et jamais reçu : hors de l'attente."""
        rec = (self.data.get(fam) or {}).get(hm) or {}
        return not rec.get("recu") and len(set(rec.get("jours_muet") or [])) >= RETIRE_DAYS

    def doubtful(self, fam, hm, now):
        """2.46.0 — créneau jamais reçu et sans START au moins DOUBT_DAYS jours différents, le dernier il y a moins de
        DOUBT_VALID_DAYS jours. Un START entendu à moins de 15 min (créneau décalé) l'innocente."""
        rec = (self.data.get(fam) or {}).get(hm) or {}
        if rec.get("recu") or rec.get("ecarts"):
            return False
        days = sorted(set(rec.get("jours_muet") or []) | set(rec.get("jours_court") or []))
        if len(days) < DOUBT_DAYS:
            return False
        try:
            return (now.date() - datetime.strptime(days[-1], "%Y-%m-%d").date()).days <= DOUBT_VALID_DAYS
        except ValueError:
            return False

    def doubtful_slots(self, fam, slots, now):
        """{(h, m)} des créneaux douteux du programme."""
        return frozenset((int(h), int(m)) for h, m, _c, _d in slots or ()
                         if self.doubtful(fam, f"{int(h):02d}:{int(m):02d}", now))

    def calibrated(self, fam, slots):
        """Créneaux tels que l'automatisme doit les attendre : recalés, sans les créneaux retirés."""
        out = []
        for h, m, code, desc in slots or ():
            hm = f"{int(h):02d}:{int(m):02d}"
            if self.retired(fam, hm):
                continue
            off = self.offset_s(fam, hm)
            if off:
                tot = (int(h) * 60 + int(m)) * 60 + off
                tot %= 86400
                out.append((tot // 3600, (tot % 3600) // 60, code, desc))
            else:
                out.append((h, m, code, desc))
        return tuple(out)

    def calibration_report(self, fam):
        """[(HH:MM, écart s)] recalés et [HH:MM] retirés, pour le journal et l'aide."""
        shifted, retired = [], []
        for hm in sorted(self.data.get(fam) or {}):
            if self.retired(fam, hm):
                retired.append(hm)
            elif self.offset_s(fam, hm):
                shifted.append((hm, self.offset_s(fam, hm)))
        return shifted, retired

    def _slot_times(self, slots, now, fam=None):
        base = now.replace(hour=0, minute=0, second=0, microsecond=0)
        out = []
        for h, m, code, desc in slots or ():
            off = self.offset_s(fam, f"{int(h):02d}:{int(m):02d}") if fam else 0
            for day in (-1, 0):
                out.append((base + timedelta(days=day, hours=int(h), minutes=int(m), seconds=off), code, desc,
                            f"{int(h):02d}:{int(m):02d}"))
        return out

    def note_start(self, fam, when, slots):
        """START reçu : rattaché au créneau le plus proche (±4 min de son heure recalée). Renvoie l'heure HH:MM
        (heure du programme) ou None. 2.28.0 : l'écart à l'heure du programme est relevé jusqu'à ±15 min."""
        best = near = None
        for t, code, desc, hm in self._slot_times(slots, when, fam):
            dt = abs((when - t).total_seconds())
            if dt <= MATCH_S and (best is None or dt < best[0]):
                best = (dt, t, hm)
        for t, code, desc, hm in self._slot_times(slots, when):
            dt = (when - t).total_seconds()
            if abs(dt) <= RECAL_WINDOW_S and (near is None or abs(dt) < abs(near[0])):
                near = (dt, t, hm)
        if near is not None:
            hm0 = near[2]
            day0 = f"{near[1]:%Y-%m-%d}"
            rec0 = self._rec(fam, hm0)
            pts = [p for p in (rec0.get("ecarts") or []) if p[0] != day0]
            rec0["ecarts"] = (pts + [[day0, int(round(near[0]))]])[-6:]
        if best is None:
            if near is not None:
                self.save()
            return None
        t, hm = best[1], best[2]
        day = f"{(t - timedelta(seconds=self.offset_s(fam, hm))):%Y-%m-%d}"
        key = (fam, day, hm)
        if key in self._evaluated:
            if near is not None:
                self.save()
            return hm
        self._evaluated.add(key)
        rec = self._rec(fam, hm)
        rec["recu"] += 1
        rec["jours_recu"] = (rec["jours_recu"] + [day])[-10:]
        self.save()
        return hm

    def tick(self, now, fam, slots, on_air, chart_drawing, signal_ok):
        """Appelée par l'arbitre à chaque évaluation, pour une famille. on_air : le poste écoute cette famille
        en WEFAX. Renvoie les créneaux devenus « muets » [(HH:MM, code, libellé)]."""
        muted = []
        for t, code, desc, hm in self._slot_times(slots, now, fam):
            if self.retired(fam, hm):
                continue  # 2.28.0 — plus attendu : n'ajoute plus de jour muet
            key = (fam, f"{(t - timedelta(seconds=self.offset_s(fam, hm))):%Y-%m-%d}", hm)
            dt = (now - t).total_seconds()
            if -LISTEN_BEFORE_S <= dt <= LISTEN_AFTER_S:
                ok = bool(on_air) and (not chart_drawing) and bool(signal_ok)
                prev = self._listened.get(key)
                self._listened[key] = ok if prev is None else (prev and ok)
                if dt <= LISTEN_SHORT_S and (key in self._short or dt <= 5):
                    self._short[key] = self._short.get(key, True) and ok
            if MATCH_S <= dt <= MATCH_S + 600 and key not in self._evaluated and key in self._listened:
                self._evaluated.add(key)
                if self._listened.get(key):
                    rec = self._rec(fam, hm)
                    rec["muet"] += 1
                    rec["jours_muet"] = (rec["jours_muet"] + [key[1]])[-10:]
                    muted.append((hm, code, desc))
                elif self._short.get(key):  # 2.46.0 — parti vers un bulletin après une minute sans START
                    rec = self._rec(fam, hm)
                    rec["jours_court"] = (rec.get("jours_court") or [])[-9:] + [key[1]]
                    self.save()
        if muted:
            self.save()
        if len(self._listened) > 400:
            for k in sorted(self._listened)[:200]:
                self._listened.pop(k, None)
                self._short.pop(k, None)
        return muted

    def suspects(self, fam=None):
        """Créneaux muets au moins 3 jours différents et jamais reçus : [(famille, HH:MM, jours muets)]."""
        out = []
        for f, slots in self.data.items():
            if fam and f != fam:
                continue
            for hm, rec in slots.items():
                days = sorted(set(rec.get("jours_muet") or []))
                if len(days) >= SUSPECT_DAYS and not rec.get("recu"):
                    out.append((f, hm, days))
        return sorted(out)

    def summary(self, fam):
        slots = self.data.get(fam) or {}
        recu = sorted(hm for hm, r in slots.items() if r.get("recu"))
        muet = sorted(hm for hm, r in slots.items() if r.get("muet") and not r.get("recu"))
        return recu, muet
