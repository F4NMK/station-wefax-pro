"""Règles de réception WEFAX sans interface (étape 3 de la séparation logique / interface, commencée en 2.15.7).

La boucle de réception (app/reception.py) découpe l'audio en lignes et applique ces règles ; elles vivent
ici, testables sans écran, pour être reprises telles quelles par l'interface Qt.

* `ListeningClock` : depuis quand le poste écoute-t-il, sans interruption, la fréquence en cours ?
* `chart_is_fragment` : une carte terminée a-t-elle son haut ?
* `signal_lost_limit` : combien de lignes sans signal avant de clore une carte ;
* `LineSlicer` : découpe du flux audio en lignes de durée exacte (reste fractionnaire conservé).
"""

from __future__ import annotations

import time

import numpy as np

EXPECTED_CHART_LINES = 1250  # durée habituelle d'une carte (Northwood ≈ 1 300 lignes, DWD ≈ 1 200)
FULL_FRACTION = 0.92  # sans START ni repère d'écoute : 92 % de la durée normale pour être une carte
START_FRACTION = 0.5  # avec START (ou écoute depuis le début) : moins de la moitié = signal perdu, partielle
# 2.15.7 — tracé commencé moins de 25 s après l'arrivée sur la fréquence (QSY, reprise du décodage, fin
# de scan) : le poste est arrivé en cours de carte, le haut manque. Un START manqué pendant l'écoute donne
# au moins 39 s (salve START 5 s + phasage 30 s + 8 lignes de preuve 4 s).
ARRIVAL_GRACE_S = 25.0


class ListeningClock:
    """Début de l'écoute continue de la fréquence en cours (horloge monotone)."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.freq = None
        self.since = clock()
        self.trace_start = None

    def tick(self, listening: bool, freq_khz):
        """À chaque passage de la boucle : `listening` faux (scan, QSY en cours, décodage arrêté, audio
        absent) ou fréquence changée → l'écoute repart de maintenant."""
        f = None if freq_khz is None else round(float(freq_khz), 1)
        if not listening or f != self.freq:
            self.since = self.clock()
            self.freq = f

    def sheet_reset(self):
        self.trace_start = None

    def line_traced(self):
        if self.trace_start is None:
            self.trace_start = self.clock()

    def heard_before_trace_s(self):
        """Secondes d'écoute avant la 1re ligne tracée de la feuille, ou None si rien n'est tracé."""
        if self.trace_start is None:
            return None
        return max(0.0, self.trace_start - self.since)


def chart_is_fragment(n_lines, had_start, heard_before_trace_s=None, expected=EXPECTED_CHART_LINES):
    """Carte incomplète ?

    * START ou phasage reçu : partielle seulement si le signal a été perdu avant la moitié de la carte ;
    * sans START, tracé commencé juste après l'arrivée sur la fréquence : haut manquant, partielle, quelle
      que soit sa longueur (GYA3 du 29/11 à 17:01, reprise du décodage 8 s avant le tracé : 1 160 lignes
      rangées parmi les cartes alors que le haut manquait) ;
    * sans START mais à l'écoute avant le début : START manqué (fading), le haut est là, règle du START ;
    * sans repère : 92 % de la durée normale (règle 2.9.8).
    """
    n = int(n_lines)
    if had_start:
        return n < int(START_FRACTION * expected)
    if heard_before_trace_s is not None:
        if heard_before_trace_s < ARRIVAL_GRACE_S:
            return True
        return n < int(START_FRACTION * expected)
    return n < int(FULL_FRACTION * expected)


def signal_lost_limit(had_start_or_evidence, n_lines, expected=EXPECTED_CHART_LINES):
    """Lignes sans signal tolérées avant de clore la carte (2.8.6 : 4 min pour une carte identifiée qui
    n'a pas encore sa durée normale, sinon 80 s)."""
    return 480 if (had_start_or_evidence and n_lines < expected) else 160


class LineSlicer:
    """Découpe l'audio reçu en lignes WEFAX. La durée d'une ligne (en échantillons) n'est pas entière (horloge
    de la carte son corrigée en ppm) : le reste fractionnaire est reporté d'une ligne à l'autre, sinon la
    carte penche."""

    def __init__(self):
        self.acc = np.zeros(0, np.float32)
        self.frac = 0.0

    def clear(self):
        self.acc = np.zeros(0, np.float32)
        self.frac = 0.0

    def push(self, audio):
        if audio is not None and len(audio):
            self.acc = np.concatenate([self.acc, np.asarray(audio, dtype=np.float32)])

    def ready(self, samples_per_line):
        return len(self.acc) >= int(samples_per_line)

    def next_line(self, samples_per_line):
        """Audio de la ligne suivante, ou None s'il n'y en a pas assez."""
        if len(self.acc) < int(samples_per_line):
            return None
        n_take = int(samples_per_line + self.frac)
        self.frac = (samples_per_line + self.frac) - n_take
        out = self.acc[:n_take]
        self.acc = self.acc[n_take:]
        return out

    def trim_backlog(self, samples_per_line):
        """Décodage arrêté : on ne garde qu'une ligne d'avance (pas de retard accumulé à la reprise)."""
        if len(self.acc) > int(samples_per_line * 2):
            self.acc = self.acc[-int(samples_per_line):]

    def cap(self, max_samples):
        """Retard de traitement : l'audio le plus ancien est abandonné au-delà de max_samples."""
        if len(self.acc) > int(max_samples):
            self.acc = self.acc[-int(max_samples):]


# --------------------------------------------------------------------------------------------- événements
# Événements de la séquence APT, dans l'ordre où l'interface doit les exécuter pour une ligne donnée.
EV_START = "START"  # salve START confirmée : nouvelle feuille (data["finalize_previous"] : archiver la carte en cours)
EV_PHASE_SPLIT = "PHASE_SPLIT"  # phasage de la carte suivante en pleine carte : clore la carte en cours
EV_SEQUENCE = "SEQUENCE"  # 2.54.0 — STOP, START puis phasage aperçus sans être confirmés : clore la carte, ouvrir la suivante
EV_PHASE_HEADER = "PHASE_HEADER"  # phasage en tête de feuille : carte prise depuis son début, origine calée
EV_STOP_UNFOLLOWED = "STOP_UNFOLLOWED"  # STOP d'une carte non suivie : feuille vide abandonnée, attente du START
EV_STOP = "STOP"  # STOP confirmé : archiver la carte, attente du START suivant
# 2.15.1 / 2.15.7 — salves reconnues sur l'image tracée (démodulateur gêné par le fading)
EV_IMAGE_STOP = "IMAGE_STOP"  # STOP sur l'image : retirer la salve, archiver, attendre
EV_IMAGE_START = "IMAGE_START"  # START de la carte suivante sur l'image (STOP manqué) : archiver, nouvelle feuille
EV_WAIT_START = "WAIT_START"  # START sur l'image pendant l'attente après un STOP : nouvelle feuille avec son haut
# 2.15.10 — fins de carte sans STOP. Données : reason (fiche), log (journal), keep (lignes gardées ou None)
EV_END = "END"

LINE_PX = 1809


class ChartProtocol:
    """Séquence APT d'une ligne démodulée → liste d'événements [(nom, données)].

    Règles reprises telles quelles de la boucle de réception (core/apt_protocol.AptTracker pour les seuils) :
    1. START confirmé → EV_START, rien d'autre pour cette ligne ;
    2. phasage stable en pleine carte (STOP et START manqués) → EV_PHASE_SPLIT, puis la ligne est traitée
       comme la 1re de la nouvelle feuille ;
    3. phasage en tête de feuille (moins de 65 lignes) → EV_PHASE_HEADER (position de l'impulsion si connue),
       rien d'autre pour cette ligne ;
    4. STOP : sur une feuille vide ou presque → EV_STOP_UNFOLLOWED ; sinon confirmé → EV_STOP.
    """

    HEADER_LINES = 65

    def __init__(self, tracker):
        from wefax_station.core.apt_protocol import AptImageDetector

        self.apt = tracker
        self.image_det = AptImageDetector()  # lignes de la feuille en cours
        self.wait_det = AptImageDetector()  # lignes reçues pendant l'attente après un STOP

    def reset_sheet(self):
        self.image_det.reset()

    def reset_wait(self):
        self.wait_det.reset()

    def traced_line(self, row, line):
        """Ligne tracée sur la feuille : salve START / STOP lisible sur l'image ? → [] ou [(événement, données)]."""
        from wefax_station.core.apt_protocol import TONE_LINES

        tone = self.image_det.update(row, line)
        if tone == "STOP":
            return [(EV_IMAGE_STOP, {"line": int(line), "keep": max(1, int(line) - TONE_LINES - 2)})]
        if tone == "START":
            return [(EV_IMAGE_START, {"line": int(line), "keep": max(1, int(line) - TONE_LINES - 2)})]
        return []

    def waiting_line(self, row):
        """Ligne reçue pendant l'attente après un STOP (non tracée) : salve START sur l'image ?"""
        if self.wait_det.update(row, 0, min_line=0, names=("START",)):
            return [(EV_WAIT_START, {})]
        return []

    def step(self, tone, line, waiting_after_stop, decoding_active, phase_position=None,
             phase_split_lines=None, phase_locked=False):
        apt = self.apt
        events = []
        if apt.start_step(tone, line, waiting_after_stop):
            events.append((EV_START, {"finalize_previous": line > 100 and not waiting_after_stop}))
            return events
        if phase_split_lines is not None:
            apt.PHASE_SPLIT_LINES = phase_split_lines
        apt.phase_step(tone, phase_position)
        if apt.phase_split_due(line, waiting_after_stop):
            events.append((EV_PHASE_SPLIT, {"line": int(line), "phase_run": int(apt.phase_run)}))
            line = 0  # la ligne de phasage ouvre la nouvelle feuille
            phase_locked = False
        else:
            end = apt.sequence_due(tone, line, waiting_after_stop)
            if end is not None:
                events.append((EV_SEQUENCE, {"line": int(line), "keep": max(1, end - 1)}))
                line = 0
                phase_locked = False
        if tone == "PHASE" and line < self.HEADER_LINES:
            px = None
            # une feuille en attente après un STOP est remise à neuf : l'origine sera calée de nouveau
            if phase_position is not None and (not phase_locked or waiting_after_stop):
                px = int(round(float(phase_position) * LINE_PX)) % LINE_PX
            events.append((EV_PHASE_HEADER, {"phase_px": px, "was_waiting": bool(waiting_after_stop)}))
            return events
        apt.stop_step(tone, decoding_active, line)
        if apt.stop_of_unfollowed_chart(line, waiting_after_stop):
            events.append((EV_STOP_UNFOLLOWED, {"line": int(line)}))
            return events
        if apt.stop_confirmed(decoding_active, line):
            events.append((EV_STOP, {"line": int(line)}))
        return events


# ------------------------------------------------------------------------------------- fins sans STOP
def end_by_flat_carrier(flat_lines, limit_lines, n_lines):
    """Porteuse non modulée depuis `limit_lines` lignes (2 min) : la carte est finie (STOP non reçu)."""
    if flat_lines < limit_lines:
        return None
    n = int(n_lines)
    return (EV_END, {
        "reason": "Fin de carte (porteuse non modulée)",
        "keep": None,
        "log": f"🏁 Porteuse non modulée depuis 2 min à L.{n} (STOP non reçu) : "
        + ("carte archivée." if n >= 200 else "feuille non archivée.") + " Attente du prochain START.",
    })


def end_by_silence(tail_lines, n_lines, identified, max_lines, expected=EXPECTED_CHART_LINES):
    """Signal perdu trop longtemps (`signal_lost_limit`) ou hauteur maximale atteinte. La queue sans signal est
    retirée (on garde 12 lignes de marge)."""
    n = int(n_lines)
    limit = signal_lost_limit(identified, n, expected)
    if tail_lines < limit and n < max_lines:
        return None
    if n < max_lines:
        reason = f"Fin de carte (signal perdu depuis {int(tail_lines) // 2} s)"
    else:
        reason = f"Fin de carte (hauteur maximale {int(max_lines)} lignes)"
    keep = max(1, n - int(tail_lines) + 12) if (tail_lines >= limit and n > 200) else None
    return (EV_END, {
        "reason": reason,
        "keep": keep,
        "log": f"🏁 {reason} à L.{n} — Sauvegarde et mise en attente du prochain START.",
    })


def end_by_structure(detector, n_lines, expected=EXPECTED_CHART_LINES):
    """Plus de structure d'image depuis 1 min (dsp/chart_end.ChartEndDetector, déjà alimenté pour la ligne)."""
    n = int(n_lines)
    if not detector.should_end(n, expected):
        return None
    cut = detector.crop_line(n)
    return (EV_END, {
        "reason": "Fin de carte (structure perdue, STOP non reçu)",
        "keep": max(1, int(cut)),
        "log": f"🏁 Fin de carte (plus de structure d'image depuis 1 min, STOP non reçu) à L.{n} : "
        f"bruit retiré, carte gardée jusqu'à L.{cut}.",
    })


# ------------------------------------------------------------------------------- 2.15.11 : feuille de bruit
class NoiseSheetDetector:
    """Feuille qui ne contient que du bruit : à clore, même sans STOP ni perte de signal.

    Le 30/11 de 11:47 à 12:30 (DDK6), après un faux START, le poste a tracé 2 250 puis 1 600 lignes de bruit
    rayé (ronflement secteur 100 Hz) : le bruit restait « au-dessus du squelch » et ses rayures trompaient le
    détecteur de fin par structure ; la « carte en cours » bloquait l'automatisme (aucun bulletin RTTY /
    NAVTEX, aucun contrôle de fréquence). Mesure : corrélation entre lignes successives sur 8 lignes
    (dsp/wefax_signature.line_structure), écart-type ≥ 12 (les zones blanches de la carte sont neutres) :
    vraie carte DDH3 du 30/11 05:25, médiane par bloc de 120 lignes 0,48 à 0,78 ; bruit DDK6 0,17 à 0,25.
    Fin quand la médiane sur 2 min de lignes mesurables reste sous NOISE_MEDIAN pendant QUIET lignes
    (4 min pour une carte commencée par un START, comme la règle de perte de signal).

    2.15.13 — nuit du 30/11 : trois vraies cartes faibles en fading (DDH3 18:53, DDK3 21:34 et 21:38, médiane
    0,25 à 0,27) closes comme du bruit, puis rouvertes 10 s plus tard par la détection de structure : 270 à
    670 lignes de carte perdues. Une carte faible a des passages lisibles (fenêtres de 8 lignes à corrélation
    ≥ 0,5, le critère qui ouvre une feuille) ; un bruit stationnaire n'en a pas. Tant qu'il y a au moins
    EVIDENCE_MIN passages lisibles dans la fenêtre de 2 min, la feuille n'est pas du bruit."""

    NOISE_MEDIAN = 0.30
    STRUCT_MEDIAN = 0.45
    WINDOW = 240
    MIN_SAMPLES = 160
    QUIET = 240
    QUIET_WITH_START = 480
    MIN_STD = 12.0
    EVIDENCE_CORR = 0.5  # = dsp/wefax_signature.IMAGE_MIN_CORR : 8 lignes lisibles comme une carte
    EVIDENCE_MIN = 6  # passages lisibles dans la fenêtre : 2,5 % (bruit stationnaire : 0)

    def __init__(self):
        from collections import deque

        self.samples = deque(maxlen=self.WINDOW)
        self.evidence = deque(maxlen=self.WINDOW)
        self.noise_run = 0
        self.last_structured = 0
        self.median = None
        self.bursts = 0

    def update(self, line_index, corr, std):
        if std is None or std < self.MIN_STD:
            return  # ligne blanche (fond de carte) ou presque : ni preuve de carte, ni preuve de bruit
        self.samples.append(float(corr))
        self.evidence.append(float(corr) >= self.EVIDENCE_CORR)
        if len(self.samples) < self.MIN_SAMPLES:
            return
        s = sorted(self.samples)
        self.median = s[len(s) // 2]
        self.bursts = sum(self.evidence)
        if self.median >= self.STRUCT_MEDIAN or self.bursts >= self.EVIDENCE_MIN:
            self.last_structured = int(line_index)
            self.noise_run = 0
        elif self.median < self.NOISE_MEDIAN:
            self.noise_run += 1
        else:
            self.noise_run = max(0, self.noise_run - 1)

    def end_event(self, line_index, had_start):
        quiet = self.QUIET_WITH_START if had_start else self.QUIET
        if self.noise_run < quiet:
            return None
        n = int(line_index)
        keep = min(n, self.last_structured + self.WINDOW // 2) if self.last_structured > 0 else 0
        return (EV_END, {
            "reason": "Fin de carte (bruit sans structure de carte, STOP non reçu)",
            "keep": max(1, keep),
            "log": f"🏁 Plus de carte depuis {self.noise_run // 2} s à L.{n} (bruit sans structure de carte, "
            f"corrélation entre lignes {self.median:.2f}) : "
            + (f"carte gardée jusqu'à L.{keep}." if keep >= 200 else "rien à archiver.")
            + " Attente du prochain START.",
        })
