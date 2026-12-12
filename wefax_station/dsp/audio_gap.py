"""Audio perdu par la carte son : trou comblé pour que la carte reste alignée (2.26.2).

Constat (F4NMK, 12/12/2026, carte DDK6 de 10:50, très bon signal) : la suite de la carte se décale d'un bloc
d'environ 650 px vers la droite (≈ 180 ms d'audio) aux lignes ≈ 320 et ≈ 470, sans aucun échantillon jeté
par la station (colonne audio_drops du journal à 0). Le pilote de la carte son a perdu des échantillons
avant même de les remettre au programme : son tampon (≈ 0,2 s en latence « haute » MME) déborde dès que
l'interpréteur Python ne peut pas exécuter le rappel audio pendant un instant, et il ne le signale que par
un drapeau (débordement d'entrée) que la station ne regardait pas. 180 ms = 650 px : le détecteur de saut sur
l'image (dsp/line_jump.py) ne corrige que jusqu'à 160 px.

Deux parades :
1. tampon d'entrée porté à 1 s (radio_link.py) : un ralentissement de moins d'une seconde ne perd plus rien ;
2. ce module : la durée réellement écoulée (horloge haute précision du PC) est comparée au nombre
   d'échantillons reçus. Sans perte, l'écart « temps × fréquence − échantillons » reste constant (au retard
   des rappels près, qui ne fait que l'augmenter un moment). Après une perte, il remonte durablement de la
   quantité perdue. Au premier signe (drapeau de débordement, ou rappel arrivé en retard), les blocs suivants
   sont retenus 2,5 s, le temps de mesurer cet écart ; s'il a monté de plus de 8 ms, autant de silence est
   inséré à l'endroit du trou, avant de tout relâcher : la suite de la carte garde son origine de ligne,
   seules les lignes du trou sont vides (réparées par la restauration). Le reste d'erreur (quelques ms, la
   gigue des rappels) est rattrapé par le détecteur de saut sur l'image.
"""

from __future__ import annotations

import threading
from collections import deque

import numpy as np


class GapCompensator:
    EVAL_S = 2.5  # durée de mesure après un incident (blocs retenus pendant ce temps)
    HISTORY_S = 12.0  # écart de référence : minimum sur les rappels de cette durée avant l'incident
    LATE_S = 0.15  # rappel en retard de plus que cela sur la durée de son bloc : incident possible
    MIN_GAP_S = 0.008
    MAX_GAP_S = 5.0

    def __init__(self, fs):
        self.fs = float(fs)
        self.count = 0  # échantillons remis (silence inséré compris)
        self.hist = deque()  # (instant, écart) des rappels
        self.prev_wall = None
        self.prev_n = 0
        self.held = []  # blocs retenus pendant une mesure
        self.pending = None  # (instant de l'incident, écart de référence)
        self.events = deque(maxlen=50)  # (instant, échantillons insérés, motif) pour le journal
        self.lock = threading.Lock()  # rappel audio (fil de la carte son) et station (vidage du flux)

    def clear(self):
        """Flux vidé par la station (changement de fréquence, scan, relecture) : on repart de zéro."""
        with self.lock:
            return self._clear()

    def _clear(self):
        out = self.held
        self.held = []
        self.pending = None
        self.hist.clear()
        self.prev_wall = None
        return out

    def _gap(self, wall):
        return wall * self.fs - self.count

    def push(self, block, wall, overflow=False):
        """Bloc reçu à l'instant `wall` (s, horloge haute précision). Renvoie la liste des blocs à remettre
        au décodeur, dans l'ordre (vide pendant une mesure)."""
        with self.lock:
            return self._push(block, wall, overflow)

    def _push(self, block, wall, overflow):
        n = len(block)
        late = False
        if self.prev_wall is not None:
            late = (wall - self.prev_wall) > self.prev_n / self.fs + self.LATE_S
        if (overflow or late) and self.pending is None and len(self.hist) >= 5:
            ref = min(d for _t, d in self.hist)
            why = "débordement signalé par la carte son" if overflow else "rappel audio en retard"
            self.pending = (wall, ref, why, float("inf"))
        self.prev_wall, self.prev_n = wall, n
        self.count += n
        d = self._gap(wall)
        if self.pending is None:
            self.hist.append((wall, d))
            while self.hist and wall - self.hist[0][0] > self.HISTORY_S:
                self.hist.popleft()
            return [block]
        self.held.append(block)
        t0, ref, why, low = self.pending
        low = min(low, d)  # rappels rattrapés : l'écart redescend à son niveau réel
        self.pending = (t0, ref, why, low)
        if wall - t0 < self.EVAL_S:
            return []
        lost = low - ref
        out = list(self.held)
        self.held = []
        self.pending = None
        if self.MIN_GAP_S * self.fs <= lost <= self.MAX_GAP_S * self.fs:
            k = int(round(lost))
            out.insert(0, np.zeros(k, dtype=np.asarray(block).dtype))
            self.count += k
            self.events.append((wall, k, why))
            self.hist.clear()  # l'historique d'avant le trou ne sert plus de référence
        self.hist.append((wall, self._gap(wall)))
        return out
