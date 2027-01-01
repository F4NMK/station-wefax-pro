"""Règles du protocole APT WEFAX (START 300 Hz, phasage, STOP 450 Hz), sans interface graphique (2.15.0).

Le démodulateur dit, ligne par ligne, ce qu'il entend (« START_576 », « PHASE », « STOP » ou rien). Ce module
décide quand c'est confirmé, avec les règles mises au point en réel :

* START : 3 lignes (ou 3 sur les 4 dernières) au repos ; 5 lignes CONSÉCUTIVES si une carte est en cours
  (L.90 à L.1050), pour ne jamais couper une carte sur des traits d'isobares. Une salve n'est traitée qu'une
  fois (elle dure 5 s = 10 lignes) ; une nouvelle salve n'est possible qu'après 4 lignes sans START.
* Phasage en cours de carte (STOP et START manqués) : PHASE_SPLIT_LINES lignes de phasage consécutives dont
  l'impulsion ne bouge pas (± 3 % de la ligne) pour clore la carte en cours (2.11.0 : 40 lignes = 20 s).
* STOP : 2 lignes à 450 Hz sur les 4 dernières.

L'interface (aujourd'hui Tkinter) exécute les conséquences : archiver, feuille vierge, messages.
"""

from __future__ import annotations

PHASE_SPLIT_LINES = 40
MID_CHART = (90, 1050)


def phase_run_is_steady(positions, tol=0.03):
    """2.11.0 — Vrai si l'impulsion de phasage reste au même endroit sur toute la série (± tol de la ligne).

    Un vrai phasage WEFAX place son impulsion toujours à la même position ; une légende, un cadre ou un
    aplat de carte qui ressemble par hasard à une ligne de phasage ne le fait pas. Positions inconnues
    (None) : on ne peut pas confirmer, la carte continue."""
    pos = [float(p) % 1.0 for p in positions if p is not None]
    if len(pos) < max(3, int(0.8 * len(positions))):
        return False
    ref = pos[0]
    return all(min(abs(p - ref), 1.0 - abs(p - ref)) <= tol for p in pos)


class AptTracker:
    PHASE_SPLIT_LINES = PHASE_SPLIT_LINES

    def __init__(self):
        self.start_hits = 0
        self.stop_hits = 0
        self.reset_sheet()
        self.start_burst_handled = False
        self.start_absent_lines = 0

    # 2.54.0 — fin d'une carte et début de la suivante aperçus sans être confirmés (une ou deux lignes, signal faible). Le 31/12 sur
    # GYA2 : STOP à 23:23:17, START à 23:24:03 puis 23:24:06, phasage à 23:24:19 ; rien n'étant confirmé, deux cartes sont sorties
    # collées. Dans cet ordre et à ces délais, les trois ne se rencontrent pas par hasard : une seule fois, la bonne, dans huit
    # journées de journaux (136 STOP et une dizaine de START isolés vus en pleine carte).
    GLIMPSE_MIN_LINE = 300
    GLIMPSE_START_TO_PHASE = (6, 70)  # lignes de 0,5 s
    GLIMPSE_STOP_TO_START = (20, 260)

    def sequence_due(self, tone, line, waiting_after_stop):
        """Ligne de la feuille où la carte en cours s'est arrêtée, ou None."""
        line = int(line)
        if tone in ("STOP", "START_576") and line >= self.GLIMPSE_MIN_LINE:
            self.glimpses = [g for g in self.glimpses if line - g[1] <= 400] + [(tone, line)]
        if tone != "PHASE" or waiting_after_stop:
            return None
        a, b = self.GLIMPSE_START_TO_PHASE
        c, d = self.GLIMPSE_STOP_TO_START
        for _t, s in (g for g in self.glimpses if g[0] == "START_576" and a <= line - g[1] <= b):
            stops = [p for t, p in self.glimpses if t == "STOP" and c <= s - p <= d]
            if stops:
                return stops[0]
        return None

    def reset_sheet(self):
        """Appelé à chaque feuille vierge (comme avant : fenêtres et compteur de phasage remis à zéro)."""
        self.glimpses = []
        self.start_window = []
        self.stop_window = []
        self.phase_run = 0
        self.phase_run_pos = []

    # ------------------------------------------------------------------ START
    def start_step(self, tone, line, waiting_after_stop):
        """Une ligne observée. Renvoie True quand un START est confirmé (une seule fois par salve)."""
        is_start = tone == "START_576"
        self.start_window = (self.start_window + [1 if is_start else 0])[-8:]
        if is_start:
            self.start_absent_lines = 0
            self.start_hits += 1
        else:
            self.start_hits = 0
            self.start_absent_lines += 1
            if self.start_absent_lines >= 4:
                self.start_burst_handled = False
        in_mid_chart = (MID_CHART[0] <= line <= MID_CHART[1]) and not waiting_after_stop
        confirmed = (self.start_hits >= 5) if in_mid_chart else (self.start_hits >= 3 or sum(self.start_window[-4:]) >= 3)
        # 2.15.7 — après un STOP (ou feuille vide), un START est attendu : 4 lignes START sur les 8 dernières
        # suffisent. Le 29/11 à 19:04 (DDH3, 3,8 MHz) la salve alternait START / rien d'une ligne à l'autre :
        # jamais 3 de suite, la carte suivante a été prise « sans START ».
        if not confirmed and (waiting_after_stop or line == 0):
            confirmed = sum(self.start_window[-8:]) >= 4
        if confirmed and not self.start_burst_handled:
            self.start_burst_handled = True
            self.start_hits = max(3, self.start_hits)
            return True
        return False

    # ------------------------------------------------------------------ phasage en cours de carte
    def phase_step(self, tone, position):
        if tone == "PHASE":
            self.phase_run += 1
            self.phase_run_pos = (self.phase_run_pos + [position])[-self.PHASE_SPLIT_LINES :]
        else:
            self.phase_run = 0
            self.phase_run_pos = []

    def phase_split_due(self, line, waiting_after_stop):
        """Phasage de la carte suivante reçu en pleine carte : clore la carte en cours ?"""
        return (
            self.phase_run >= self.PHASE_SPLIT_LINES
            and line > 100
            and not waiting_after_stop
            and phase_run_is_steady(self.phase_run_pos)
        )

    # ------------------------------------------------------------------ STOP
    def stop_step(self, tone, decoding_active, line):
        self.stop_window = (self.stop_window + [1 if tone == "STOP" else 0])[-4:]
        if tone == "STOP" and decoding_active and line > 100:
            self.stop_hits += 1
        elif sum(self.stop_window) == 0:
            self.stop_hits = 0

    def stop_of_unfollowed_chart(self, line, waiting_after_stop):
        """STOP d'une carte non suivie (feuille vide ou presque) : rien à archiver."""
        if sum(self.stop_window) >= 2 and line <= 100 and not waiting_after_stop:
            self.stop_window = []
            return True
        return False

    def stop_confirmed(self, decoding_active, line):
        if decoding_active and line > 100 and (self.stop_hits >= 2 or sum(self.stop_window) >= 2):
            self.stop_hits = 0
            self.stop_window = []
            return True
        return False


# ---------------------------------------------------------------------------------------------------------
# 2.15.1 — START et STOP repérés SUR L'IMAGE (secours quand le démodulateur ne les reconnaît pas)
#
# DDH3 du 29/11 07:04 (SNR d'enveloppe 0,8 dB) : ni le STOP ni le START suivant n'ont été reconnus ; la carte
# a continué jusqu'à la hauteur maximale (2 400 lignes) en englobant la fin de carte, le STOP, le START et le
# phasage de la carte suivante, puis le début de celle-ci. Sur l'image, ces signaux sont pourtant nets : le
# START (300 Hz) et le STOP (450 Hz) font exactement 150 et 225 périodes par ligne de 0,5 s, toujours au même
# endroit d'une ligne à l'autre (bandes verticales de 12 et 8 px). En moyennant 6 lignes, ces raies
# ressortent fortement du bruit (×31 pour le STOP de cette carte, ×75 pour le START) alors que le dessin
# d'une carte ne présente jamais une telle périodicité sur toute la largeur.
# Vérifié sur 24 cartes archivées : au-delà de la ligne 300, aucune fausse détection ; tous les STOP de fin
# de carte présents sur l'image sont retrouvés.
# ---------------------------------------------------------------------------------------------------------
TONE_BINS = {"STOP": 225, "START": 150}  # périodes par ligne de 0,5 s : 450 Hz et 300 Hz
TONE_LINES = 6
TONE_RATIO = 30.0  # raie / fond, sur la moyenne de 6 lignes
TONE_SEGMENT_RATIO = 10.0  # et sur chacun des trois tiers de la ligne
TONE_MIN_LINE = 300  # avant : en-tête de carte (START et phasage déjà gérés par le démodulateur)
# 2.15.11 — ronflement secteur. Le 30/11 de 08:33 à 09:38 (DDK3), une raie à 150 périodes par ligne présente
# en permanence (300 Hz = 6e harmonique du 50 Hz : redresseur, moteur de VMC…) a été prise pour un START
# toutes les 300 lignes : 19 cartes coupées en morceaux. Une vraie salve dure 5 s (10 lignes) et va du noir
# au blanc ; un ronflement dure, et reste faible. Deux conditions en plus :
TONE_HISTORY = 18  # la raie ne doit pas être déjà là 12 lignes plus tôt (une salve de 10 lignes ne dure pas 18)
TONE_MIN_AMPLITUDE = 40.0  # amplitude de la raie (sur 0–255) : 162 pour une salve noir/blanc parfaite


def _line_peak_ratio(row, k):
    import numpy as np

    r = row - row.mean()
    F = np.abs(np.fft.rfft(r)) ** 2
    lo, hi = max(1, k - 20), min(len(F), k + 21)
    ref = float(np.median(F[lo:hi])) + 1e-9
    return float(F[max(1, k - 1) : k + 2].max()) / ref


def tone_amplitude(rows, name):
    """Amplitude (0–255) de la raie START / STOP sur la moyenne des lignes données."""
    import numpy as np

    k = TONE_BINS[name]
    m = np.asarray(rows, dtype=np.float64).mean(axis=0)
    F = np.abs(np.fft.rfft(m - m.mean()))
    return float(2.0 * F[max(1, k - 1) : k + 2].max() / len(m))


def tone_score(rows, name):
    """(rapport sur la ligne entière, rapports sur chaque tiers) pour la moyenne des lignes données."""
    import numpy as np

    k = TONE_BINS[name]
    m = np.asarray(rows, dtype=np.float64).mean(axis=0)
    w = len(m)
    total = _line_peak_ratio(m, k)
    thirds = [_line_peak_ratio(m[i * w // 3 : (i + 1) * w // 3], k // 3) for i in range(3)]
    return total, thirds


class AptImageDetector:
    """Repère sur les lignes tracées une salve START ou STOP que le démodulateur n'a pas reconnue."""

    def __init__(self):
        self.rows = []
        self.cooldown = 0

    def reset(self):
        self.rows = []
        self.cooldown = 0

    def update(self, row, line, min_line=TONE_MIN_LINE, names=("STOP", "START")):
        """`row` : ligne tracée ; `line` : nombre de lignes de la feuille. Renvoie "STOP", "START" ou None.
        2.15.7 — `min_line=0, names=("START",)` : salve START cherchée pendant l'attente après un STOP."""
        import numpy as np

        self.rows = (self.rows + [np.asarray(row, dtype=np.float64)])[-TONE_HISTORY:]
        if self.cooldown > 0:
            self.cooldown -= 1  # même salve, déjà signalée
            return None
        if line < min_line or len(self.rows) < TONE_LINES:
            return None
        window = self.rows[-TONE_LINES:]
        earlier = self.rows[:TONE_LINES] if len(self.rows) >= TONE_HISTORY else None
        for name in names:
            total, thirds = tone_score(window, name)
            if not (total >= TONE_RATIO and all(t >= TONE_SEGMENT_RATIO for t in thirds)):
                continue
            if tone_amplitude(window, name) < TONE_MIN_AMPLITUDE:
                continue  # raie trop faible : ronflement ou parasite, pas une salve noir / blanc
            if earlier is not None and tone_score(earlier, name)[0] >= TONE_RATIO / 2:
                continue  # raie déjà présente 12 lignes plus tôt : signal permanent, pas une salve de 5 s
            self.cooldown = TONE_HISTORY  # l'historique est gardé : un signal permanent sera reconnu comme tel
            return name
        return None


def phasing_offset(rows, min_rows=10, max_rows=200):
    """2.15.1 — Origine de ligne lue sur les lignes de phasage tracées en tête de feuille (fond noir et
    impulsion blanche de 5 % de la ligne, toujours à la même place). Renvoie (colonne du début de
    l'impulsion, ligne de fin du phasage) ou (None, 0). Sert quand le démodulateur n'a pas reconnu le
    phasage (signal faible) : la carte est alors calée comme si le phasage avait été reçu."""
    import numpy as np

    a = np.asarray(rows)[:max_rows]
    if a.shape[0] < min_rows:
        return None, 0
    dark = (a < 128).mean(axis=1) >= 0.55
    # plus longue suite de lignes noires (deux lignes manquantes tolérées)
    best, cur_start, gap, run = (0, 0, 0), None, 0, 0
    for i, d in enumerate(dark):
        if d:
            if cur_start is None:
                cur_start, run = i, 0
            run, gap = i - cur_start + 1, 0
            if run > best[2] - best[0] + 0:
                best = (cur_start, i + 1, i + 1)
        elif cur_start is not None:
            gap += 1
            if gap > 2:
                cur_start, gap = None, 0
    s0, s1 = best[0], best[1]
    sel = [i for i in range(s0, s1) if dark[i]]
    if len(sel) < min_rows:
        return None, 0
    white = (a[sel] > 180).mean(axis=0).astype(np.float64)
    w = len(white)
    width = max(10, int(round(0.05 * w)))  # impulsion de 25 ms sur 500 ms
    band = np.convolve(np.tile(white, 2), np.ones(width) / width, mode="valid")[:w]
    start = int(np.argmax(band))  # début de la fenêtre qui contient le plus de blanc
    if band[start] < 0.5 or float(np.median(white)) > 0.25:
        return None, 0
    return start % w, int(s1)
