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

    def reset_sheet(self):
        """Appelé à chaque feuille vierge (comme avant : fenêtres et compteur de phasage remis à zéro)."""
        self.start_window = []
        self.stop_window = []
        self.phase_run = 0
        self.phase_run_pos = []

    # ------------------------------------------------------------------ START
    def start_step(self, tone, line, waiting_after_stop):
        """Une ligne observée. Renvoie True quand un START est confirmé (une seule fois par salve)."""
        is_start = tone == "START_576"
        self.start_window = (self.start_window + [1 if is_start else 0])[-6:]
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
