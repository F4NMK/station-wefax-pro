"""Ordonnancement WEFAX / RTTY / NAVTEX et table de propagation.

Constats terrain (15/11/2026) :
* le DWD émet des cartes WEFAX presque en continu (une carte toutes les 12 min environ, 1 à 2 min de
  pause entre deux cartes) : on ne peut pas « attendre un trou » de 10 min pour faire du RTTY ;
* le RTTY DWD tourne 24 h/24 sur deux programmes (P1 surtout en anglais : DDK2 4583, DDH7 7646,
  DDK9 10100,8 kHz ; P2 surtout en allemand : DDH47 147,3, DDH9 11039, DDH8 14467,3 kHz) ; entre deux
  bulletins, l'émetteur boucle sur « RYRY… CQ CQ CQ DE … FREQUENCIES » ;
* après la fin d'un bulletin (NNNN), l'application restait 8 min sur la boucle de service.

Règles retenues (mode HYBRIDE) :
1. une carte en cours de tracé n'est jamais interrompue ;
2. (2.14.1, F4NMK 28/11 : « cartes WEFAX prioritaires, c'est l'objectif premier ») un bulletin RTTY ou
   NAVTEX « d'intérêt » n'est pris que s'il tient avant la carte suivante du programme suivi (≈ 5 min,
   10 min pour un créneau NAVTEX) ; une carte qui commence interrompt le bulletin en cours, avis compris.
   Seule une écoute choisie par l'opérateur n'est jamais interrompue ;
3. le bulletin se termine sur NNNN, sur 30 s de boucle de service, sur 60 s sans signal RTTY valide ou
   à la fin de son créneau : il est archivé sans la boucle de service et l'on revient aux cartes ;
4. la table de propagation (qualité mesurée par fréquence, avec son heure) est tenue à jour par les
   scans, par la réception elle-même, et par une VEILLE légère : au plus toutes les 30 min le jour
   (45 min la nuit), uniquement dans le temps mort qui suit un STOP, quelques fréquences périmées
   mesurées 2 s chacune. On sollicite donc peu la radio (≤ 8 changements de fréquence par heure) ;
5. au moment de changer de mode, la meilleure fréquence de la table est utilisée directement si sa
   mesure a moins de 30 min ; sinon on mesure d'abord les fréquences du programme.
"""

from wefax_station.core.errors import note_swallowed
import json
import time
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

# ----------------------------------------------------------------------------- programmes RTTY DWD
# Source : plan d'émission RTTY du DWD (programmes 1 et 2, 24 h/24). Horaires UTC de début.
# Catégories : AVIS (avertissements), MED (Méditerranée), ATL (Atlantique / Europe de l'Ouest),
# NORD (mer du Nord, Baltique, côtes allemandes), PREV5 (prévisions 5 jours), OBS (observations),
# SERVICE (informations de service : jamais recherchées).
_P1 = """0000 AVIS Avis de coup de vent / tempête
0005 NORD Bulletin mer du Nord / Baltique
0020 NORD Bulletin côtes allemandes
0030 SERVICE Note d'utilisation des données
0035 OBS Observations SYNOP
0200 OBS Observations de navires
0300 AVIS Avis par zones maritimes
0305 NORD Bulletin mer du Nord / Baltique
0320 NORD Bulletin côtes allemandes
0330 PREV5 Prévision 5 jours Baltique
0355 PREV5 Prévision 5 jours mer du Nord
0415 MED Prévision 5 jours Méditerranée
0440 OBS Observations de navires
0515 AVIS Avis aux navigateurs
0535 NORD Bulletin mer du Nord / Baltique
0550 NORD Bulletin côtes allemandes
0600 AVIS Avis par zones maritimes
0603 SERVICE Note d'utilisation des données
0604 ATL Prévision 5 jours Atlantique Est
0630 OBS Observations SYNOP
0735 OBS Observations de navires
0815 OBS Observations des bouées
0835 NORD Bulletin mer du Nord / Baltique
0850 NORD Bulletin côtes allemandes
0900 AVIS Avis par zones maritimes
0905 NORD Bulletin mer de Norvège / Baltique
0930 ATL Bulletin Atlantique Nord
0955 ATL Bulletin eaux d'Europe de l'Ouest
1015 MED Bulletin Méditerranée occidentale
1035 OBS Observations de navires
1110 SERVICE Informations générales / pannes
1115 MED Bulletin Méditerranée orientale
1135 NORD Bulletin mer du Nord / Baltique
1150 NORD Bulletin côtes allemandes
1200 AVIS Avis par zones maritimes
1205 SERVICE Note d'utilisation des données
1210 OBS Observations SYNOP
1335 OBS Observations de navires
1413 MED Prévision 5 jours Méditerranée
1435 NORD Bulletin mer du Nord / Baltique
1450 NORD Bulletin côtes allemandes
1500 AVIS Avis par zones maritimes
1505 PREV5 Prévision 5 jours Baltique
1530 PREV5 Prévision 5 jours mer du Nord
1550 MED Bulletin Méditerranée (texte)
1557 MED Bulletin Méditerranée orientale
1610 MED Prévision 5 jours Méditerranée
1635 OBS Observations de navires
1715 AVIS Avis aux navigateurs
1735 NORD Bulletin mer du Nord / Baltique
1750 NORD Bulletin côtes allemandes
1800 AVIS Avis par zones maritimes
1803 SERVICE Note d'utilisation des données
1804 ATL Prévision 5 jours Atlantique Est
1830 OBS Observations SYNOP
1935 OBS Observations de navires
2015 OBS Observations des bouées
2035 NORD Bulletin mer du Nord / Baltique
2050 NORD Bulletin côtes allemandes
2100 AVIS Avis par zones maritimes
2105 NORD Bulletin mer de Norvège / Baltique
2130 ATL Bulletin Atlantique Nord
2155 ATL Bulletin eaux d'Europe de l'Ouest
2215 MED Bulletin Méditerranée occidentale
2235 OBS Observations de navires
2315 MED Bulletin Méditerranée orientale"""

_P2 = """0000 AVIS Avis de tempête
0005 NORD Bulletin mer du Nord / Baltique
0020 NORD Bulletin côtes allemandes
0030 PREV5 Prévision 5 jours Baltique
0055 PREV5 Prévision 5 jours mer du Nord
0125 OBS Observations des stations mer du Nord / Baltique
0130 OBS Observations des stations Méditerranée
0135 MED Prévision 5 jours Méditerranée
0200 ATL Prévision 5 jours Atlantique Est
0235 SERVICE Avis de pannes
0300 AVIS Avis par zones maritimes
0305 NORD Bulletin mer du Nord / Baltique
0320 NORD Bulletin côtes allemandes
0325 NORD Prévision 2 jours mer de Norvège / Baltique
0350 ATL Prévision 2 jours Atlantique Nord
0425 OBS Observations des stations mer du Nord / Baltique
0430 OBS Observations des stations Méditerranée
0435 ATL Prévision 2 jours eaux d'Europe de l'Ouest
0500 AVIS Avis par zones maritimes
0505 NORD Bulletin mer du Nord / Baltique
0520 NORD Bulletin côtes allemandes
0530 OBS Observations des stations mer du Nord / Baltique
0535 MED Prévision 5 jours Méditerranée
0600 AVIS Avis par zones maritimes
0605 NORD Bulletin mer du Nord / Baltique
0620 NORD Bulletin côtes allemandes
0630 NORD Prévision 2 jours mer de Norvège / Baltique
0700 ATL Prévision 2 jours Atlantique Nord
0725 OBS Observations des stations mer du Nord / Baltique
0730 OBS Observations des stations Méditerranée
0734 ATL Prévision 5 jours Atlantique Est
0755 OBS Observations de navires Atlantique Nord
0820 ATL Prévision 2 jours eaux d'Europe de l'Ouest
0840 MED Prévision 2 jours Méditerranée occidentale
0900 AVIS Avis par zones maritimes
0905 NORD Bulletin mer du Nord / Baltique
0920 NORD Bulletin côtes allemandes
0930 MED Prévision 2 jours Méditerranée orientale
0950 AVIS Avis aux navigateurs
1010 SERVICE Utilisation des données / pannes
1025 OBS Observations des stations mer du Nord / Baltique
1030 OBS Observations des stations Méditerranée
1035 PREV5 Prévision 5 jours Baltique
1100 PREV5 Prévision 5 jours mer du Nord
1120 MED Prévision 5 jours Méditerranée
1145 SERVICE Programme navires de recherche
1200 AVIS Avis par zones maritimes
1205 NORD Bulletin mer du Nord / Baltique
1220 NORD Bulletin côtes allemandes
1230 NORD Prévision mer de Norvège (rediffusion)
1300 ATL Prévision Atlantique Nord (rediffusion)
1325 OBS Observations des stations mer du Nord / Baltique
1330 OBS Observations des stations Méditerranée
1335 OBS Observations de navires Atlantique Nord
1420 ATL Eaux d'Europe de l'Ouest (rediffusion)
1440 MED Méditerranée occidentale (rediffusion)
1500 AVIS Avis par zones maritimes
1505 NORD Bulletin mer du Nord / Baltique
1520 NORD Bulletin côtes allemandes
1530 MED Méditerranée orientale (rediffusion)
1545 PREV5 Prévision 5 jours Baltique (rediffusion)
1610 MED Bulletin Méditerranée (texte)
1625 OBS Observations des stations mer du Nord / Baltique
1630 OBS Observations des stations Méditerranée
1635 MED Méditerranée (rediffusion / spécial)
1715 AVIS Avis aux navigateurs
1735 MED Prévision 5 jours Méditerranée (rediffusion)
1800 AVIS Avis par zones maritimes
1805 NORD Bulletin mer du Nord / Baltique
1820 NORD Bulletin côtes allemandes
1830 NORD Prévision mer de Norvège / Baltique
1900 ATL Prévision Atlantique Nord
1925 OBS Observations des stations mer du Nord / Baltique
1930 OBS Observations des stations Méditerranée
1934 ATL Prévision 5 jours Atlantique Est
1955 OBS Observations de navires
2020 ATL Prévision eaux d'Europe de l'Ouest
2040 MED Prévision Méditerranée occidentale
2100 AVIS Avis par zones maritimes
2105 NORD Bulletin mer du Nord / Baltique
2120 NORD Bulletin côtes allemandes
2130 MED Prévision Méditerranée orientale
2155 PREV5 Prévision 5 jours Baltique
2225 OBS Observations des stations mer du Nord / Baltique
2230 OBS Observations des stations Méditerranée
2235 PREV5 Prévision 5 jours mer du Nord
2305 MED Prévision 5 jours Méditerranée"""

CATEGORIES = {
    "AVIS": "Avis de coup de vent, tempête, avis aux navigateurs",
    "MED": "Méditerranée",
    "ATL": "Atlantique / Europe de l'Ouest",
    "NORD": "Mer du Nord, Baltique, côtes allemandes",
    "PREV5": "Prévisions à 5 jours (Baltique, mer du Nord)",
    "OBS": "Observations (SYNOP, navires, bouées, stations)",
    "NAVTEX": "NAVTEX Méditerranée ouest (La Maddalena, Cabo la Nao ; La Garde si réactivée) : bulletins météo",
}
DEFAULT_INTEREST = ("AVIS", "MED", "NAVTEX", "ATL")
DEFAULT_PROGRAMS = (1,)  # anglais : la traduction hors ligne est la plus fiable
PROGRAM_STATIONS = {1: ("DDK2", "DDH7", "DDK9"), 2: ("DDH47", "DDH9", "DDH8")}
PROGRAM_LABEL = {
    1: "Programme 1 (anglais)",
    2: "Programme 2 (allemand)",
    "NAVTEX-INT": "NAVTEX 518 kHz",
    "NAVTEX-FR": "NAVTEX 490 kHz",
}
# NAVTEX, Méditerranée occidentale (créneaux météo de 10 min, horaires UTC). Une seule fréquence par
# service : 518 kHz (international, anglais) et 490 kHz (national). 2.8.6 — ajout de La Maddalena (R/I)
# et de Cabo la Nao (X/M), qui couvrent aussi Provence, Ligure, Lion et Corse : un émetteur muet (La Garde
# était annoncé « temporairement suspendu » par l'OHI en 2023-2024) ne laisse plus la station sans NAVTEX.
NAVTEX_WEATHER = [
    (6 * 60 + 50, "NAVTEX-INT", "NAVTEX", "NAVTEX La Maddalena (R) : météo mer Ligure / Tyrrhénienne (EN)"),
    (18 * 60 + 50, "NAVTEX-INT", "NAVTEX", "NAVTEX La Maddalena (R) : météo mer Ligure / Tyrrhénienne (EN)"),
    (7 * 60 + 50, "NAVTEX-INT", "NAVTEX", "NAVTEX Cabo la Nao (X) : météo Lion, Provence, Ligure, Corse (EN)"),
    (19 * 60 + 50, "NAVTEX-INT", "NAVTEX", "NAVTEX Cabo la Nao (X) : météo Lion, Provence, Ligure, Corse (EN)"),
    (11 * 60 + 40, "NAVTEX-INT", "NAVTEX", "NAVTEX La Garde (W) : prévisions météo (EN)"),
    (23 * 60 + 40, "NAVTEX-INT", "NAVTEX", "NAVTEX La Garde (W) : prévisions météo (EN)"),
    (7 * 60, "NAVTEX-FR", "NAVTEX", "NAVTEX La Garde (S) : bulletin météo (FR)"),
    (19 * 60, "NAVTEX-FR", "NAVTEX", "NAVTEX La Garde (S) : bulletin météo (FR)"),
    (9 * 60 + 20, "NAVTEX-FR", "NAVTEX", "NAVTEX La Maddalena (I) : bulletin météo (IT)"),
    (21 * 60 + 20, "NAVTEX-FR", "NAVTEX", "NAVTEX La Maddalena (I) : bulletin météo (IT)"),
]
NAVTEX_SLOT_MIN = 10


def _parse(block, program):
    out = []
    for line in block.strip().splitlines():
        hhmm, cat, label = line[:4], line[5:].split(" ", 1)[0], line[5:].split(" ", 1)[1]
        out.append((int(hhmm[:2]) * 60 + int(hhmm[2:]), program, cat, label))
    return out


DWD_RTTY_PROGRAMME = sorted(_parse(_P1, 1) + _parse(_P2, 2))


@dataclass
class RttyItem:
    start: datetime
    end: datetime
    program: object  # 1 / 2 (programmes RTTY DWD) ou identifiant NAVTEX
    category: str
    label: str

    @property
    def key(self):
        return f"P{self.program}-{self.start:%Y%m%d%H%M}"

    @property
    def is_navtex(self):
        return str(self.program).startswith("NAVTEX")

    def describe(self):
        return f"{self.start:%H:%M} UTC · {self.label} ({PROGRAM_LABEL.get(self.program, self.program)})"


def rtty_items(now, horizon_min=180, programs=(1, 2), categories=DEFAULT_INTEREST, lookback_min=30):
    """Bulletins d'intérêt entre now-lookback et now+horizon, durée = jusqu'au bulletin suivant du programme."""
    now = now.astimezone(timezone.utc)
    day0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
    items = []
    for d in (-1, 0, 1):
        base = day0 + timedelta(days=d)
        for prog in (1, 2):
            entries = [e for e in DWD_RTTY_PROGRAMME if e[1] == prog]
            for i, (minute, p, cat, label) in enumerate(entries):
                nxt = entries[i + 1][0] if i + 1 < len(entries) else entries[0][0] + 1440
                start = base + timedelta(minutes=minute)
                end = base + timedelta(minutes=min(nxt, minute + 25))
                if p not in programs or cat not in categories:
                    continue
                if end < now - timedelta(minutes=lookback_min) or start > now + timedelta(
                    minutes=horizon_min
                ):
                    continue
                items.append(RttyItem(start, end, p, cat, label))
        if "NAVTEX" in categories:
            for minute, sid, cat, label in NAVTEX_WEATHER:
                start = base + timedelta(minutes=minute)
                end = start + timedelta(minutes=NAVTEX_SLOT_MIN)
                if end < now - timedelta(minutes=lookback_min) or start > now + timedelta(
                    minutes=horizon_min
                ):
                    continue
                items.append(RttyItem(start, end, sid, cat, label))
    items.sort(key=lambda it: (it.start, str(it.program)))
    return items


# ----------------------------------------------------------------------------- table de propagation
@dataclass
class PropEntry:
    station: str
    freq_khz: float
    mode: str  # WEFAX / RTTY / NAVTEX
    quality: int = 0  # 0..100
    active: bool = False  # émission reconnue (structure WEFAX ou FSK valide)
    detail: str = ""
    measured: float = 0.0  # epoch s
    source: str = ""  # scan / veille / réception

    def age_s(self, now=None):
        return (now or time.time()) - self.measured if self.measured else float("inf")


@dataclass
class PropagationTable:
    path: Path = None
    entries: dict = field(default_factory=dict)

    def load(self):
        if self.path and Path(self.path).is_file():
            try:
                data = json.loads(Path(self.path).read_text(encoding="utf-8"))
                for k, v in data.get("entries", {}).items():
                    self.entries[k] = PropEntry(**v)
            except (OSError, ValueError, TypeError):
                self.entries = {}
        return self

    def save(self):
        if not self.path:
            return
        try:
            from wefax_station.storage.atomic import atomic_json

            atomic_json(
                self.path,
                {"schema": "propagation-1", "entries": {k: vars(v) for k, v in self.entries.items()}},
            )
        except Exception as _exc:
            note_swallowed("hybrid.scheduler:335", _exc)

    def update(self, station, freq_khz, mode, quality, active, detail="", source="scan", when=None):
        e = PropEntry(
            station,
            float(freq_khz),
            mode,
            int(max(0, min(100, quality))),
            bool(active),
            detail,
            when or time.time(),
            source,
        )
        self.entries[station] = e
        return e

    def get(self, station):
        return self.entries.get(station)

    def stale(self, stations, max_age_s, now=None):
        return [s for s in stations if (self.get(s) is None or self.get(s).age_s(now) > max_age_s)]

    def best(self, stations, max_age_s=1800, now=None):
        """Meilleure station mesurée récemment (émission reconnue d'abord), ou None."""
        cands = [
            self.get(s) for s in stations if self.get(s) is not None and self.get(s).age_s(now) <= max_age_s
        ]
        if not cands:
            return None
        return max(cands, key=lambda e: (e.active, e.quality, -e.age_s(now))).station


# ----------------------------------------------------------------------------- décisions
@dataclass
class ScheduleState:
    now: datetime
    pipeline: str  # WEFAX / RTTY
    chart_drawing: bool
    seconds_since_chart: float  # depuis la dernière ligne de carte tracée (inf si jamais)
    rtty_text_active: bool  # texte météo reçu dans les 30 dernières secondes
    rtty_service_s: float  # durée de la boucle de service en cours (RY / CQ)
    rtty_no_signal_s: float  # durée sans FSK valide
    rtty_end_marker: bool  # NNNN reçu depuis le début du bulletin
    current_item: RttyItem = None  # bulletin en cours de réception
    done_keys: tuple = ()
    is_day: bool = True
    manual_text_s: object = None  # 2.8.6 : secondes depuis un accord MANUEL sur une fréquence texte
    wefax_family: str = ""  # 2.8.7 : famille de la station WEFAX écoutée (DWD / GYA / ATH)
    athens_enabled: bool = False
    rtty_end_age_s: object = None  # 2.8.9 : secondes depuis la fin (NNNN) du bulletin d'intérêt, None sinon
    # 2.50.1 : ce qui suit ce NNNN (« attente » pendant que le titre arrive, (catégorie, libellé), None) et titre du bulletin fini
    following: object = None
    ended_title: object = None
    # 2.9.0 : programme des cartes de la famille WEFAX de retour [(h, m, code, libellé)] et bulletins
    # (libellés) reçus en entier dans les 12 dernières heures
    chart_slots: tuple = ()
    received_recent: tuple = ()
    # 2.9.1 : famille de référence (DWD) et son programme
    preferred_family: str = ""
    pref_slots: tuple = ()
    # 2.9.3 : Athènes non identifiée au dernier contrôle (pas de structure WEFAX) : on ne s'y attarde pas
    athens_unconfirmed: bool = False
    # 2.9.5 : la carte en cours a été prise depuis son START (ou son phasage)
    chart_from_start: bool = True
    # 2.11.0 — part des lignes fiables de la carte en cours (0-100), None si moins de 2 min tracées
    chart_reliable_pct: object = None
    # 2.33.4 — structure WEFAX (phasage, START…) reconnue par un scan sur la fréquence écoutée il y a moins de 3 min
    chart_signal_recent: bool = False
    # 2.46.0 — {(h, m)} des créneaux jamais entendus (hybrid/observed_programme.doubtful) : ils ne retiennent plus un bulletin
    doubtful_slots: frozenset = frozenset()
    # 2.48.0 — {(h, m)} des rediffusions déjà bien reçues (hybrid/received_charts) : ne retiennent ni n'interrompent plus rien
    satisfied_slots: frozenset = frozenset()
    pref_satisfied: frozenset = frozenset()  # les mêmes, pour la famille de référence
    pref_doubtful: frozenset = frozenset()  # 2.49.0 — créneaux de la famille de référence jamais entendus
    # 2.48.0 — autre famille à prendre pendant ce temps, et ses créneaux utiles
    other_family: str = ""
    other_slots: tuple = ()


@dataclass
class Decision:
    action: str  # STAY / GO_RTTY / GO_WEFAX / VEILLE / WEFAX_RECHECK
    reason: str = ""
    item: RttyItem = None


class ReceptionScheduler:
    # 2.11.0 — RÈGLE DE BASE F4NMK (20/11) : une carte en cours n'est jamais coupée, SAUF si sa fiabilité est
    # faible : moins de LOW_RELIABILITY_PCT % de lignes fiables mesurées sur au moins 2 min de tracé.
    LOW_RELIABILITY_PCT = 40
    VEILLE_DAY_S = 1800
    VEILLE_NIGHT_S = 2700
    WEFAX_SILENCE_RECHECK_S = 480  # 8 min sans carte : on vérifie les autres fréquences WEFAX

    def __init__(self, programs=DEFAULT_PROGRAMS, categories=DEFAULT_INTEREST, rtty_enabled=True):
        self.programs = tuple(programs)
        self.categories = tuple(categories)
        self.rtty_enabled = rtty_enabled
        self.last_veille = 0.0
        self.last_wefax_recheck = 0.0
        self.recheck_streak = 0
        # 2.9.2 — filtre des stations texte (désactivées ou en sommeil) : callable(item) -> bool
        self.station_filter = None

    # 2.11.0 — contrôles espacés quand ils ne trouvent rien : 8 puis 16 min.
    # 2.11.3 — RECHECK_MAX_STEPS réduit de 2 à 1 : avec 2 étapes le backoff atteignait 32 min, bloquant
    # toutes les cartes DWD (08:42, 08:54, 09:00, 09:06) quand le streak montait à 2 après deux scans sans
    # résultat. 16 min max est un compromis raisonnable : on évite les allers-retours incessants tout en
    # gardant une réactivité correcte sur les fréquences DWD.
    RECHECK_MAX_STEPS = 1
    # 2.15.9 — longue nuit sans rien : après LONG_SILENCE_STREAK contrôles de suite sans aucune carte (≈ 1 h 10),
    # les contrôles passent à 32 min. Nuit du 29 au 30/11 : 15 contrôles de Northwood (4 fréquences, 3 bandes
    # chacun) de 22:11 à 04:09 sans une émission reconnue — commutations du poste inutiles. Les retours vers la
    # famille de référence pour ses cartes programmées ne dépendent pas de ce délai.
    LONG_SILENCE_STREAK = 5

    def recheck_interval(self):
        streak = int(getattr(self, "recheck_streak", 0))
        steps = self.RECHECK_MAX_STEPS + (1 if streak >= self.LONG_SILENCE_STREAK else 0)
        return self.WEFAX_SILENCE_RECHECK_S * (2 ** min(streak, steps))

    def _allowed(self, it, now=None):
        f = self.station_filter
        if f is None:
            return True
        try:
            return bool(f(it))
        except Exception:
            return True

    def due_item(self, st: ScheduleState, exclude=()):
        if not self.rtty_enabled:
            return None
        due = []
        for it in rtty_items(st.now, horizon_min=2, programs=self.programs, categories=self.categories):
            if it.key in st.done_keys or it.key in exclude:
                continue
            if not self._allowed(it):
                continue
            remaining = (it.end - st.now).total_seconds()
            if it.start - timedelta(seconds=60) <= st.now and remaining >= 120:
                due.append(it)
        if not due:
            return None

        # priorité : ordre des catégories choisi par l'opérateur, puis ordre des programmes
        def rank(it):
            prog = self.programs.index(it.program) if it.program in self.programs else 0
            return (self.categories.index(it.category), prog, it.start)

        return min(due, key=rank)

    FOLLOWING_MIN = 10  # durée laissée au moins à un bulletin adopté en route (OVERRUN_MAX_MIN s'y ajoute)

    def following_item(self, st: ScheduleState):
        """2.50.1 — créneau du programme auquel rattacher le bulletin qui commence, d'après sa catégorie : le plus ancien pas
        encore reçu (l'émetteur est en retard, jamais en avance de plusieurs bulletins). À défaut, un créneau « maintenant »."""
        cat, label = st.following
        cur = st.current_item
        done = set(st.done_keys)
        if st.ended_title is not None and st.ended_title[0] == cur.category:
            done.add(cur.key)  # c'est bien le bulletin attendu qui vient de finir
        end = st.now + timedelta(minutes=self.FOLLOWING_MIN)
        for it in rtty_items(st.now, horizon_min=2, programs=(cur.program,), categories=(cat,)):
            if it.key not in done and it.start - timedelta(seconds=120) <= st.now:
                return replace(it, end=max(it.end, end))
        return RttyItem(st.now.replace(second=0, microsecond=0), end, cur.program, cat, f"Bulletin {label}")

    def next_items(self, now, n=4):
        if not self.rtty_enabled:
            return []
        return [
            it
            for it in rtty_items(
                now, horizon_min=240, programs=self.programs, categories=self.categories, lookback_min=0
            )
            if it.start >= now and self._allowed(it)
        ][:n]

    def veille_due(self, st: ScheduleState, mono_now=None):
        mono_now = mono_now if mono_now is not None else time.monotonic()
        period = self.VEILLE_DAY_S if st.is_day else self.VEILLE_NIGHT_S
        return (mono_now - self.last_veille) >= period

    END_GRACE_S = 12.0
    OVERRUN_MAX_MIN = 6
    # 2.9.0 — carte prioritaire : on rejoint les cartes 45 s avant l'heure (START 300 Hz puis phasage) ;
    # jusqu'à 60 s après l'heure on peut encore la prendre dès le début du tracé
    PRIORITY_LEAD_S = 45
    PRIORITY_LATE_S = 60
    LATE_BULLETIN_S = 300  # 2.9.7 : bulletin commencé depuis plus de 5 min = bulletin déjà bien entamé
    ANALYSE_GUARD_S = 180  # pas de départ en RTTY dans les 3 min qui précèdent une analyse de surface
    RECHECK_AFTER_START_S = 300  # 2.11.0 : 5 min (le 23/11, contrôle à 16:38:01, 2 min après l'analyse de 16:36 : carte prise sans son haut) ; 2.9.1 : ni contrôle des fréquences dans les 2 min qui suivent l'heure d'une carte
    # 2.41.0 — quand rien n'est en cours, retour 4 min 15 avant : la comparaison des fréquences (3 passages, 1 min) a le
    # temps de se faire. Le 27/12, arrivée à 12:34:13 pour la carte de 12:36 : une seule écoute de 5 s, DDK6 dans un creux,
    # et la carte prise sur DDK3 était illisible
    FAMILY_RETURN_LEAD_S = 255
    FAMILY_LEAD_S = 120  # 2.9.1 : retour sur la famille de référence 2 min avant l'heure de sa carte
    FAMILY_LATE_S = 60

    def priority_chart(self, st: ScheduleState, before_s=None, after_s=None):
        """Carte prioritaire commençant dans la fenêtre [now - after_s, now + before_s], ou None.
        Renvoie (datetime, code, libellé, priorité)."""
        from wefax_station.core.schedules import chart_priority, chart_slots_around

        before_s = self.PRIORITY_LEAD_S if before_s is None else before_s
        after_s = self.PRIORITY_LATE_S if after_s is None else after_s
        for t, code, desc in chart_slots_around(st.chart_slots, st.now, before_s=before_s, after_s=after_s):
            pr = chart_priority(code, desc)
            if pr:
                return t, code, desc, pr
        return None

    # 2.14.1 — durée probable de réception d'un bulletin (28/11 : avis DWD de 12:00 reçu de 11:59:26 au NNNN
    # de 12:03:44) ; un créneau NAVTEX dure 10 min et le message peut commencer n'importe où dedans
    BULLETIN_EST_S = 300
    BULLETIN_AFTER_CHART_S = 180  # 2.33.4 — pas de départ vers un bulletin dans les 3 min qui suivent l'heure d'une carte
    NAVTEX_EST_S = 600
    BULLETIN_MARGIN_S = 30

    def next_chart(self, st: ScheduleState, before_s, after_s):
        """Première carte (tout type, toute rediffusion) du programme suivi commençant dans
        [now - after_s, now + before_s] : (datetime, code, libellé), ou None."""
        from wefax_station.core.schedules import chart_slots_around

        slots = chart_slots_around(st.chart_slots, st.now, before_s=before_s, after_s=after_s)
        slots = [s for s in slots if (s[0].hour, s[0].minute) not in st.doubtful_slots
                 and (s[0].hour, s[0].minute) not in st.satisfied_slots]
        return slots[0] if slots else None

    OTHER_LEAD_MIN_S = 25  # le temps de changer de fréquence avant le START
    OTHER_LEAD_MAX_S = 100
    OTHER_WAIT_S = 480  # la rediffusion superflue va commencer (elle ne pourrait plus être quittée) : on part l'attendre là-bas
    CHART_LEN_S = 660

    def bulletin_within(self, st, before_s):
        """2.49.0 — bulletin choisi par l'opérateur qui commence d'ici before_s secondes, ou None."""
        if not self.rtty_enabled:
            return None
        for it in rtty_items(st.now, horizon_min=int(before_s // 60) + 1, programs=self.programs, categories=self.categories):
            if it.key not in st.done_keys and self._allowed(it) and 0 <= (it.start - st.now).total_seconds() <= before_s:
                return it
        return None

    def _pref_useful(self, st, before_s, after_s, doubt=True):
        """Créneaux proches de la famille de référence, sans les rediffusions déjà bien reçues (ni, si doubt est faux, les
        créneaux jamais entendus)."""
        from wefax_station.core.schedules import chart_slots_around

        return [s for s in chart_slots_around(st.pref_slots, st.now, before_s=before_s, after_s=after_s)
                if (s[0].hour, s[0].minute) not in st.pref_satisfied
                and (doubt or (s[0].hour, s[0].minute) not in st.pref_doubtful)]

    on_loan = False  # sur l'autre famille par GO_OTHER, et pas encore revenu

    def _loan_ends(self, st):
        """2.48.0 — parti prendre une carte ailleurs : retour AVANT la carte suivante de l'autre famille si elle devait
        déborder sur une carte utile de la famille de référence (une carte commencée n'est jamais coupée)."""
        from wefax_station.core.schedules import chart_slots_around

        if not self.on_loan:
            return []
        nxt = chart_slots_around(st.chart_slots, st.now, before_s=180, after_s=0)
        if not nxt:
            return []
        lead = (nxt[0][0] - st.now).total_seconds()
        return self._pref_useful(st, before_s=lead + self.CHART_LEN_S, after_s=self.FAMILY_LATE_S, doubt=False)

    def other_family_now(self, st: ScheduleState):
        """2.48.0 — le créneau de la famille de référence est superflu (rediffusion déjà bien reçue) et une autre famille
        commence une carte utile : on va la prendre, si rien d'utile n'est manqué d'ici sa fin.

        2.49.0 — aussi pendant les temps morts : dans la nuit du 29/12, le poste a passé 2 h 36 sur la porteuse du DWD sans
        carte à recevoir. Un bulletin choisi par l'opérateur qui commence avant la fin de la carte passe devant."""
        from wefax_station.core.schedules import chart_short_label, chart_slots_around

        if not st.other_family or st.wefax_family != st.preferred_family:
            return None
        near = [s for s in chart_slots_around(st.pref_slots, st.now, before_s=360, after_s=self.CHART_LEN_S)
                if (s[0].hour, s[0].minute) in st.pref_satisfied]
        starting = 0 <= (near[-1][0] - st.now).total_seconds() <= self.OTHER_LEAD_MAX_S if near else False
        ahead = self.OTHER_WAIT_S if starting else self.OTHER_LEAD_MAX_S
        soon = [s for s in chart_slots_around(st.other_slots, st.now, before_s=ahead, after_s=0)
                if (s[0] - st.now).total_seconds() >= self.OTHER_LEAD_MIN_S]
        if not soon:
            return None
        t, code, desc = soon[0]
        lead = (t - st.now).total_seconds()
        if self._pref_useful(st, before_s=lead + self.CHART_LEN_S, after_s=self.RECHECK_AFTER_START_S, doubt=False):
            return None
        if self.bulletin_within(st, lead + self.CHART_LEN_S) is not None:
            return None
        why = (f"Carte {st.preferred_family} de {near[-1][0]:%H:%M} déjà bien reçue : créneau donné à" if near
               else f"Temps mort sur {st.preferred_family} : le poste va écouter")
        return Decision("GO_OTHER", f"{why} {st.other_family}, carte de {t:%H:%M} ({chart_short_label(code, desc)})")

    def chart_interrupt(self, st: ScheduleState):
        """Règle F4NMK du 28/11/2026 : « cartes WEFAX prioritaires, c'est l'objectif premier de cette
        application ». Toute carte du programme suivi (analyse, prévision, vagues, rediffusion…) qui commence
        interrompt le bulletin en cours : prévision ou avis RTTY, créneau NAVTEX. Seule une écoute choisie par
        l'opérateur n'est jamais interrompue.
        (Avant le 28/11 : seules l'analyse de surface et, sous condition, les prévisions courtes passaient
        devant ; un avis n'était interrompu par aucune carte.)
        Renvoie une Decision, ou None si aucune carte ne commence."""
        from wefax_station.core.schedules import chart_short_label

        it = st.current_item
        if it is None or it.program == "OPERATEUR":
            return None
        if self.on_loan and st.preferred_family:
            # 2.51.0 — bulletin pris pendant un prêt : seule une carte utile de la famille de référence passe devant, comme pour
            # le départ. Le 29/12 à 17:23, un avis reçu à 95 % a été quitté au bout de 15 s pour une carte de Northwood que
            # personne n'a entendue. Lead doublé : il faut repasser par la famille de référence.
            soon = self._pref_useful(st, before_s=2 * self.PRIORITY_LEAD_S, after_s=self.PRIORITY_LATE_S, doubt=False)
            nc = soon[0] if soon else None
        else:
            nc = self.next_chart(st, before_s=self.PRIORITY_LEAD_S, after_s=self.PRIORITY_LATE_S)
        if nc is None:
            return None
        t, code, desc = nc
        kind = "NAVTEX" if it.is_navtex else ("avis RTTY" if it.category == "AVIS" else "prévision RTTY")
        return Decision(
            "GO_WEFAX", f"Carte {t:%H:%M} {chart_short_label(code, desc)} : cartes prioritaires, {kind} interrompu"
        )

    def bulletin_blocked_by_chart(self, st: ScheduleState, it):
        """2.14.1 — une carte commence-t-elle avant la fin probable de ce bulletin ? Si oui, on ne part pas :
        la carte d'abord (cartes prioritaires), le bulletin seulement s'il tient dans un trou du programme."""
        if it is None or it.program == "OPERATEUR":
            return None
        est = self.NAVTEX_EST_S if it.is_navtex else self.BULLETIN_EST_S
        # 2.33.4 — 3 min après l'heure d'une carte (et non 1) quand un scan vient d'y reconnaître une carte : le 20/12 à 10:30:23, après un redémarrage, départ vers
        # le bulletin DWD de 10:15 (déjà entamé) 83 s après l'heure de la carte de 10:29, alors que le scan venait de
        # reconnaître son phasage sur DDK3 ; la carte n'a été reprise qu'à 10:32:57, sans son haut
        after = self.BULLETIN_AFTER_CHART_S if st.chart_signal_recent else self.PRIORITY_LATE_S
        if self.on_loan and st.wefax_family != st.preferred_family:  # 2.49.0
            soon = self._pref_useful(st, before_s=est + self.BULLETIN_MARGIN_S, after_s=after, doubt=False)
            return soon[0] if soon else None
        return self.next_chart(st, before_s=est + self.BULLETIN_MARGIN_S, after_s=after)

    def decide(self, st: ScheduleState, mono_now=None) -> Decision:
        if st.pipeline == "WEFAX":
            if st.chart_drawing:
                # 2.9.5 — carte d'une autre famille prise en cours de route (sans START) : elle cède la place à
                # une carte de la famille de référence (hors rediffusion) qui va commencer. Le 19/11 à 12:49,
                # une carte de Northwood prise au milieu a retenu le poste pendant la carte DWD de 12:56.
                low_rel = st.chart_reliable_pct is not None and float(st.chart_reliable_pct) < self.LOW_RELIABILITY_PCT
                if (
                    not st.chart_from_start
                    and low_rel
                    and st.preferred_family
                    and st.wefax_family
                    and st.wefax_family not in (st.preferred_family, "ATH")
                    and st.pref_slots
                ):
                    from wefax_station.core.schedules import chart_short_label

                    soon = [
                        x
                        for x in self._pref_useful(st, before_s=self.FAMILY_LEAD_S, after_s=self.FAMILY_LATE_S)
                        if "rediffusion" not in str(x[2]).lower()
                    ]
                    if soon:
                        t, code, desc = soon[0]
                        return Decision(
                            "GO_FAMILY",
                            f"Carte {st.preferred_family} prévue à {t:%H:%M} ({chart_short_label(code, desc)}) : la carte "
                            f"{st.wefax_family} prise en cours de route, peu fiable ({float(st.chart_reliable_pct):.0f} % de "
                            "lignes fiables), lui cède la place",
                        )
                it = self.due_item(st)
                return Decision(
                    "STAY",
                    "Carte en cours : jamais interrompue"
                    + (f" (bulletin {it.describe()} pris après le STOP)" if it else ""),
                )
            if self.on_loan and st.wefax_family == st.preferred_family:
                self.on_loan = False
            if self.on_loan:
                # 2.49.0 — carte prise ailleurs pendant un temps mort : la famille de référence, puis les bulletins choisis,
                # passent avant la suivante
                soon = self._pref_useful(st, before_s=self.FAMILY_RETURN_LEAD_S, after_s=self.FAMILY_LATE_S, doubt=False)
                soon = soon or self._loan_ends(st)
                if soon:
                    from wefax_station.core.schedules import chart_short_label

                    self.on_loan = False
                    t, code, desc = soon[0]
                    return Decision("GO_FAMILY", f"Carte {st.preferred_family} prévue à {t:%H:%M} ({chart_short_label(code, desc)}) : "
                                                 f"retour de {st.wefax_family or 'une autre famille'} vers {st.preferred_family}")
            it = self.due_item(st)
            if it is not None:
                # 2.14.1 — cartes prioritaires (F4NMK, 28/11) : on ne part vers un bulletin que s'il tient avant
                # la carte suivante du programme suivi (toute carte, rediffusion comprise). Le 28/11 à 11:59,
                # départ vers l'avis DWD de 12:00 : la carte GYA de 12:00 n'a été reprise qu'à 12:03:57, sans
                # son haut (874 lignes). Remplace les règles 2.9.0 (analyse imminente) et 2.9.7 (bulletin entamé).
                nc = self.bulletin_blocked_by_chart(st, it)
                if nc is not None:
                    from wefax_station.core.schedules import chart_short_label

                    t, code, desc = nc
                    return Decision(
                        "STAY",
                        f"Carte {t:%H:%M} {chart_short_label(code, desc)} avant la fin probable du bulletin "
                        f"{it.describe()} : cartes prioritaires, bulletin non pris",
                    )
                return Decision("GO_RTTY", f"Bulletin RTTY d'intérêt : {it.describe()}", it)
            # 2.8.7 — créneau quotidien d'Athènes (cartes centrées sur la Méditerranée)
            from wefax_station.core.schedules import ATHENS_WINDOW_MIN

            m = st.now.hour * 60 + st.now.minute
            in_win = ATHENS_WINDOW_MIN[0] <= m < ATHENS_WINDOW_MIN[1]
            pref_soon = ()
            if st.preferred_family and st.pref_slots:
                # 2.33.1 — après l'heure d'une carte de la famille de référence, 5 min d'attente (et non 1) : le 20/12 à
                # 08:43:07, départ vers Athènes 67 s après l'heure de la carte DWD de 08:42, START pas encore vu,
                # alors que DDK3 portait fort (+54) ; la carte a été perdue
                pref_soon = self._pref_useful(st, before_s=self.FAMILY_LEAD_S + 60,
                                              after_s=max(self.FAMILY_LATE_S, self.RECHECK_AFTER_START_S))
            if st.athens_enabled and in_win and st.wefax_family != "ATH" and not st.athens_unconfirmed and not pref_soon:
                return Decision("GO_ATHENS", "Créneau d'Athènes (08:45-10:45 UTC) : cartes de la Méditerranée")
            if st.wefax_family == "ATH" and not in_win:
                return Decision("LEAVE_ATHENS", "Fin du créneau d'Athènes : retour aux cartes habituelles")
            # 2.9.3 — le 19/11, Athènes n'a jamais été identifiée (contrôles de 08:51, 09:03, 09:11) mais le poste
            # y est resté tout le créneau : cartes DWD de 08:54, 09:06, 09:30, 09:45… perdues, DDK3 fort
            if st.wefax_family == "ATH" and st.athens_unconfirmed:
                return Decision(
                    "LEAVE_ATHENS",
                    "Athènes non identifiée (aucune structure WEFAX) : retour à la famille de référence, nouvel essai "
                    "dans 30 min",
                )
            # 2.9.1 — carte de la famille de référence (DWD) imminente alors que le poste est sur une autre famille
            # (hors créneau d'Athènes) : retour sur la famille de référence pour prendre la carte dès son START
            if (
                st.preferred_family
                and st.wefax_family
                and st.wefax_family not in (st.preferred_family, "ATH")
                and st.pref_slots
            ):
                from wefax_station.core.schedules import chart_short_label

                soon = self._pref_useful(st, before_s=self.FAMILY_RETURN_LEAD_S, after_s=self.FAMILY_LATE_S)
                if soon and not self.on_loan:
                    t, code, desc = soon[0]
                    return Decision(
                        "GO_FAMILY",
                        f"Carte {st.preferred_family} prévue à {t:%H:%M} ({chart_short_label(code, desc)}) : "
                        f"retour de {st.wefax_family} vers {st.preferred_family}",
                    )
            other = self.other_family_now(st)  # 2.48.0
            if other is not None:
                self.on_loan = True
                return other
            if self.veille_due(st, mono_now):
                return Decision("VEILLE", "Veille de propagation (temps mort entre deux cartes)")
            # 2.11.3 — le streak est remis à 0 dès qu'une carte a été tracée depuis la dernière remontée
            # (seconds_since_chart < WEFAX_SILENCE_RECHECK_S). En 2.11.0, le streak grimpait jusqu'à 2 même
            # quand une carte arrivait entre deux RECHECK, parce que la remise à 0 ne s'appliquait que si
            # la carte était très récente.
            if st.seconds_since_chart < self.WEFAX_SILENCE_RECHECK_S:
                self.recheck_streak = 0
            interval = self.recheck_interval()
            if st.seconds_since_chart >= self.WEFAX_SILENCE_RECHECK_S:
                mono_now = mono_now if mono_now is not None else time.monotonic()
                # 2.9.0 — pas de contrôle des autres fréquences dans les 3 min qui précèdent une carte prévue :
                # le 18/11, ce contrôle a précédé de peu les cartes de 18:47 et 19:39 (START non vus ensuite)
                from wefax_station.core.schedules import chart_slots_around

                # 2.9.1 — fenêtre prolongée après l'heure : le 18/11 à 21:00:00 le contrôle est parti à la seconde
                # même où la carte prévue commençait (garde « avant » seulement)
                soon = chart_slots_around(
                    st.chart_slots, st.now, before_s=self.ANALYSE_GUARD_S, after_s=self.RECHECK_AFTER_START_S
                )
                if soon and mono_now - self.last_wefax_recheck >= interval:
                    return Decision("STAY", f"Carte prévue à {soon[0][0]:%H:%M} : contrôle des fréquences reporté")
                if mono_now - self.last_wefax_recheck >= interval:
                    self.recheck_streak = getattr(self, "recheck_streak", 0) + 1
                    return Decision(
                        "WEFAX_RECHECK",
                        f"Aucune carte depuis {st.seconds_since_chart / 60:.0f} min : contrôle des autres fréquences "
                        f"WEFAX (prochain contrôle dans {self.recheck_interval() / 60:.0f} min si rien ne change)",
                    )
            return Decision("STAY", "Attente de la carte suivante")
        # ----- RTTY
        # 2.8.6 — NAVTEX : l'émission occupe un créneau de 10 min et peut commencer n'importe quand dans le
        # créneau (file d'attente de l'émetteur). Le 16-17/11 l'écoute était abandonnée après 6 s à 1 min.
        if st.current_item is not None and (st.current_item.is_navtex or st.current_item.program == "OPERATEUR"):
            # 2.8.9 — créneaux NAVTEX consécutifs (La Maddalena 18:50, La Garde 19:00) : on enchaîne
            # directement au lieu de repasser par les cartes (le 18/11, 2 min 30 du créneau de 19:00 perdues)
            if st.now >= st.current_item.end and not (
                st.rtty_text_active and st.now < st.current_item.end + timedelta(minutes=1)
            ):
                nxt = self.due_item(st, exclude=(st.current_item.key,))
                if nxt is not None and nxt.start > st.current_item.start:
                    return Decision("NEXT_RTTY", f"Fin du créneau, créneau suivant : {nxt.describe()}", nxt)
            if st.now < st.current_item.end + timedelta(minutes=1):
                if st.rtty_end_marker and not st.rtty_text_active and st.now >= st.current_item.start + timedelta(minutes=3):
                    return Decision("GO_WEFAX", "Message NAVTEX terminé (NNNN) : retour aux cartes")
                # 2.14.1 — cartes prioritaires : une carte qui commence interrompt le créneau NAVTEX (jamais
                # l'écoute choisie par l'opérateur : chart_interrupt l'exclut)
                ci = self.chart_interrupt(st)
                if ci is not None:
                    return ci
                if st.current_item.program == "OPERATEUR":
                    return Decision("STAY", "Écoute de la station choisie par l'opérateur : jusqu'à la fin du créneau")
                return Decision("STAY", "Créneau NAVTEX en cours (choix automatique) : écoute jusqu'à la fin")
            return Decision("GO_WEFAX", "Fin du créneau d'écoute : retour aux cartes")
        # délai de grâce : on arrive 60 s avant l'heure, la boucle de service précède le bulletin
        if st.current_item is not None and st.now < st.current_item.start + timedelta(seconds=90):
            if st.rtty_no_signal_s >= 120:
                return Decision(
                    "GO_WEFAX", "Aucun signal RTTY exploitable sur cette fréquence : retour aux cartes"
                )
            ci = self.chart_interrupt(st)
            if ci is not None:
                return ci
            return Decision("STAY", "Attente du début du bulletin")
        # 2.8.9 — le DWD enchaîne souvent un autre bulletin juste après le NNNN, sans boucle RY/CQ : le
        # 18/11, la prévision 5 jours Atlantique s'est terminée à 18:33:33 et l'application est restée sur les
        # SYNOP qui suivaient (attente de 30 s de boucle de service qui n'est jamais venue).
        # Désormais : 12 s après le NNNN du bulletin d'intérêt, bulletin d'intérêt suivant s'il est dû,
        # sinon retour aux cartes.
        if st.rtty_end_marker and st.rtty_end_age_s is not None and st.rtty_end_age_s >= self.END_GRACE_S:
            # 2.50.1 — le bulletin suivant est jugé à son titre, pas à l'horaire : le 29/12 à 16:05, le DWD avait 10 min de
            # retard et le poste est parti 20 s après le début du bulletin de Méditerranée orientale
            if st.following is not None and st.current_item is not None and self.rtty_enabled:
                late = self.chart_interrupt(st)
                if late is not None:
                    return late
                if st.following == "attente":
                    return Decision("STAY", "Un autre bulletin commence : lecture de son titre avant de décider")
                if st.following[0] in self.categories:
                    return Decision("NEXT_RTTY", f"Bulletin terminé (NNNN), un autre bulletin choisi commence ({st.following[1]}) : "
                                    "on le reçoit", self.following_item(st))
            cur = (st.current_item.key,) if st.current_item is not None else ()
            nxt = self.due_item(st, exclude=cur)
            if nxt is not None and (st.current_item is None or nxt.start > st.current_item.start):
                return Decision("NEXT_RTTY", f"Bulletin terminé (NNNN), bulletin suivant : {nxt.describe()}", nxt)
            return Decision("GO_WEFAX", "Bulletin terminé (NNNN) : retour aux cartes")
        if st.rtty_end_marker and st.rtty_service_s >= 5:
            return Decision("GO_WEFAX", "Bulletin terminé (NNNN) : retour aux cartes")
        # 2.8.9 — garde-fou : jamais plus de 6 min au-delà du créneau prévu, même si du texte arrive encore
        if st.current_item is not None and st.now >= st.current_item.end + timedelta(minutes=self.OVERRUN_MAX_MIN):
            return Decision(
                "GO_WEFAX",
                f"Créneau du bulletin dépassé de {self.OVERRUN_MAX_MIN} min (fin du NNNN non reçue) : retour aux cartes",
            )
        if st.rtty_service_s >= 30:
            return Decision(
                "GO_WEFAX", "Boucle de service RTTY (RY / CQ) : bulletin terminé, retour aux cartes"
            )
        if st.rtty_no_signal_s >= 60:
            return Decision("GO_WEFAX", "Plus de signal RTTY valide depuis 60 s : retour aux cartes")
        if (
            st.current_item is not None
            and st.now >= st.current_item.end + timedelta(minutes=2)
            and not st.rtty_text_active
        ):
            return Decision("GO_WEFAX", "Fin du créneau du bulletin : retour aux cartes")
        if st.current_item is None and not st.rtty_text_active and st.rtty_service_s >= 10:
            return Decision("GO_WEFAX", "RTTY manuel sans bulletin en cours : retour aux cartes")
        ci = self.chart_interrupt(st)
        if ci is not None:
            return ci
        return Decision("STAY", "Bulletin RTTY en cours")


# ----------------------------------------------------------------------------- texte RTTY
_SERVICE_TOKENS = ("RYRY", "YRYR", "CQ CQ", "FREQUENCIES", " DE DDH", " DE DDK")


def service_ratio(text):
    """Part du texte récent qui est de la boucle de service (RY, CQ, liste des fréquences)."""
    t = (text or "").upper()
    if len(t) < 40:
        return 0.0
    hits = 0
    for tok in _SERVICE_TOKENS:
        hits += t.count(tok) * len(tok)
    ry = t.count("RY") * 2
    return min(1.0, max(hits, ry) / len(t))


def strip_service(text):
    """Retire la boucle de service (lignes RY/CQ/FREQUENCIES) d'un texte de bulletin."""
    keep = []
    for line in (text or "").replace("\r", "\n").split("\n"):
        u = line.upper().strip()
        if not u:
            keep.append(line)
            continue
        if len(u) > 80:
            # 2.32.3 — ligne très longue (fin de ligne perdue dans le fading) : le bulletin et la boucle de service
            # qui le suit sont collés. On garde le texte avant la boucle au lieu de jeter toute la ligne (le 19/12 à
            # 21:37, 1 800 caractères du bulletin Atlantique Nord de DDK9 auraient disparu ainsi).
            cut = min((i for i in (u.find(tok) for tok in _SERVICE_TOKENS) if i >= 0), default=-1)
            if cut >= 45:
                line, u = line[: len(line) - len(line.lstrip())] + line.strip()[:cut], u[:cut]
            elif cut >= 0:
                continue
        if service_ratio(u + " " * max(0, 40 - len(u))) > 0.45 or u.startswith("CQ CQ") or "FREQUENCIES" in u:
            continue
        if set(u.replace(" ", "")) <= set("RY"):
            continue
        keep.append(line)
    out = "\n".join(keep)
    while "\n\n\n" in out:
        out = out.replace("\n\n\n", "\n\n")
    return out.strip()

_BULLETIN_WORDS = None
_GERMAN_WORDS = (
    "WIND", "WINDE", "SEE", "NORD", "OST", "SUED", "WEST", "STURM", "BOEN", "VORHERSAGE", "WETTERLAGE", "TIEF",
    "HOCH", "ZUNEHMEND", "ABNEHMEND", "DIESIG", "SICHT", "MAESSIG", "SCHWACH", "STARK", "UMLAUFEND", "BIS",
    "UND", "DER", "DIE", "DAS", "FUER", "WARNUNG", "KUESTE", "SEEGANG", "METER", "SPAETER", "ANFANGS",
)


def has_bulletin_content(text):
    """2.21.1 — vrai s'il y a un vrai bulletin dans le texte : marqueur ZCZC / NNNN, ou au moins 4 mots du vocabulaire
    des bulletins marins (anglais, allemand). La porteuse d'attente abîmée (« HRYRYYRZVYRYO KAIQ … FNN8#8+ KHZ ») n'en
    contient pas."""
    import re

    global _BULLETIN_WORDS
    up = (text or "").upper()
    if "ZCZC" in up or "NNNN" in up:
        return True
    # tableaux de prévision par points (« FR  4. 12Z: NE-E 5-6 … », « (40.0N  30.0W) SST: 20 C ») : sans phrases
    if len(re.findall(r"\d{2}Z\s*:", up)) >= 2 or re.search(r"\d+\.\dN\s+\d+\.\d[EW]", up):
        return True
    if _BULLETIN_WORDS is None:
        from wefax_station.weather import marine_translate as mt

        words = set(_GERMAN_WORDS)
        for name in ("SEAS", "PHRASES", "PLACES", "SYNOPTIC", "_SMALL", "_DIR_ADJ", "_DIR_NOUN", "_FORCE_WORDS",
                     "_DAYS_EN", "_PARTS"):
            for key in getattr(mt, name, {}) or {}:
                words.update(w for w in re.findall(r"[A-Z]{3,}", str(key).upper()))
        words -= {"KHZ", "FREQUENCIES", "DDK", "DDH", "CQ"}
        _BULLETIN_WORDS = words
    found = [w for w in re.findall(r"[A-Z]{3,}", up) if w in _BULLETIN_WORDS]
    return len(found) >= 4

