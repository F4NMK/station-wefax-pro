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
3. 2.45.0 — sur l'IC-705 de F4NMK, la durée perdue était sous-estimée de 26 à 54 ms à chaque fois (cinq cartes des 25 au
   28/12) : juste après la reprise, l'écart passe par un creux avant de se stabiliser. Il est maintenant lu en fin de mesure,
   puis revérifié 8, 16 et 24 s plus tard ; le silence manquant est ajouté, ou retiré. dsp/gap_realign.py contrôle l'image.
4. 2.55.0 — fausse perte. Le 01/01/2027 à 19:12, programme figé 4,2 s : le tampon de 6 s a tout gardé, mais 11 ms de silence
   ont été insérées et la suite de la carte DDH3 décalée de 38 colonnes. Le plus petit écart de 2 s était comparé au plus petit
   de 12 s, toujours un peu plus bas. Il est maintenant comparé à ce que valent des fenêtres de 2 s avant l'incident, et une
   perte doit dépasser leur dispersion. Sans débordement signalé, une perte de moins de 40 ms n'est pas crue : un tampon qui
   déborde perd bien davantage. L'image tranche le reste (dsp/line_jump.py).
"""

from __future__ import annotations

import threading
from collections import deque

import numpy as np


class GapCompensator:
    EVAL_S = 4.0  # durée de mesure après un incident (blocs retenus pendant ce temps)
    SETTLED_S = 2.0  # 2.45.0 — seule la fin de la mesure compte : la reprise passe par un creux
    VERIFY_S = 8.0  # 2.45.0 — écart revérifié sur 8 s, trois fois
    VERIFY_MAX_S = 0.25  # au-delà, ce n'est plus un reste de mesure
    HISTORY_S = 12.0  # écart de référence : minimum sur les rappels de cette durée avant l'incident
    LATE_S = 0.15  # rappel en retard de plus que cela sur la durée de son bloc : incident possible
    MIN_GAP_S = 0.008
    MIN_LATE_GAP_S = 0.040  # 2.55.0 — rappel en retard, mais aucun débordement signalé
    MAX_GAP_S = 5.0

    def __init__(self, fs):
        self.fs = float(fs)
        self.count = 0  # échantillons remis (silence inséré compris)
        self.hist = deque()  # (instant, écart) des rappels
        self.prev_wall = None
        self.prev_n = 0
        self.held = []  # blocs retenus pendant une mesure
        self.pending = None  # (instant de l'incident, écart de référence)
        self.verify = None  # 2.45.0 — [début de la fenêtre, écart de référence, plus petit écart vu, contrôles restants]
        self.floor = 0.0  # plus petit écart avant l'incident (contrôles sur 8 s)
        self.jitter = 0.0  # 2.55.0 — dispersion de l'écart avant l'incident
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
        self.verify = None
        self.hist.clear()
        self.prev_wall = None
        return out

    def _gap(self, wall):
        return wall * self.fs - self.count

    def _usual(self):
        """(écart habituel, dispersion) avant l'incident, lus comme après : plus petit écart de chaque fenêtre de SETTLED_S."""
        t1 = self.hist[-1][0]
        lows = {}
        for t, d in self.hist:
            k = int((t1 - t) / self.SETTLED_S)
            lows[k] = min(d, lows.get(k, d))
        v = sorted(lows.values())
        return v[len(v) // 2], v[-1] - v[0]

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
            ref, self.jitter = self._usual()
            self.floor = min(d for _t, d in self.hist)
            why = "débordement signalé par la carte son" if overflow else "rappel audio en retard"
            self.pending = (wall, ref, why, float("inf"))
            self.verify = None
        self.prev_wall, self.prev_n = wall, n
        self.count += n
        d = self._gap(wall)
        if self.pending is None:
            self.hist.append((wall, d))
            while self.hist and wall - self.hist[0][0] > self.HISTORY_S:
                self.hist.popleft()
            return self._verify(block, wall, d)
        self.held.append(block)
        t0, ref, why, low = self.pending
        if wall - t0 >= self.EVAL_S - self.SETTLED_S:
            low = min(low, d)  # rappels rattrapés : l'écart est revenu à son niveau réel
        self.pending = (t0, ref, why, low)
        if wall - t0 < self.EVAL_S:
            return []
        lost = low - ref
        out = list(self.held)
        self.held = []
        self.pending = None
        least = self.MIN_GAP_S if why.startswith("débordement") else self.MIN_LATE_GAP_S
        if max(least * self.fs, 1.5 * self.jitter) <= lost <= self.MAX_GAP_S * self.fs:
            k = int(round(lost))
            out.insert(0, np.zeros(k, dtype=np.asarray(block).dtype))
            self.count += k
            self.events.append((wall, k, why))
            self.hist.clear()  # l'historique d'avant le trou ne sert plus de référence
            self.verify = [wall, self.floor, float("inf"), 3]
        self.hist.append((wall, self._gap(wall)))
        return out

    def _verify(self, block, wall, d):
        """2.45.0 — après un trou comblé : l'écart doit être revenu à sa valeur d'avant. Sinon le reste est corrigé."""
        v = self.verify
        if v is None:
            return [block]
        v[2] = min(v[2], d)
        if wall - v[0] < self.VERIFY_S:
            return [block]
        rest = int(round(v[2] - v[1]))
        v[0], v[2], v[3] = wall, float("inf"), v[3] - 1
        if v[3] <= 0:
            self.verify = None
        if not self.MIN_GAP_S * self.fs <= abs(rest) <= self.VERIFY_MAX_S * self.fs:
            return [block]
        self.events.append((wall, rest, "vérification"))
        self.hist.clear()
        self.count += rest
        if rest > 0:
            return [np.zeros(rest, dtype=np.asarray(block).dtype), block]
        return [block[-rest:]] if -rest < len(block) else self._drop(block, -rest)

    def _drop(self, block, k):
        """Silence en trop plus long qu'un bloc : seul ce bloc est retiré, le contrôle suivant finira."""
        self.count += k - len(block)
        return []
