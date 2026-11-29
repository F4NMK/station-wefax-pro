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
