"""Feuille de réception WEFAX : la carte en cours, sans interface graphique (2.15.0).

Premier morceau de la séparation « logique / interface » : tout ce qui concerne les lignes reçues vit ici,
en numpy pur, et peut être utilisé par Tkinter aujourd'hui comme par Qt demain, ou par un test sans écran.

Contenu :
* raw : lignes démodulées (niveaux 0..255), processed : vue retraitée, conf : confiance par pixel (0..255) ;
* line : nombre de lignes tracées ; phase_offset_px : origine de ligne (calage sur le phasage) ;
* add_line : ajoute une ligne (calée sur l'origine, feuille agrandie au besoin) ;
* crop, roll, recenter : recadrages ;
* check_line_jump : saut de ligne dû à de l'audio perdu, remis en place (dsp/line_jump.py).

L'interface ne fait qu'afficher ces tableaux et transmettre les actions de l'opérateur.
"""

from __future__ import annotations

import numpy as np

from wefax_station.dsp.line_jump import LineJumpDetector

WIDTH = 1809
BLANK = 248
START_HEIGHT = 1200
GROW = 250


class ChartSheet:
    def __init__(self, width: int = WIDTH, height: int = START_HEIGHT):
        self.width = int(width)
        self.start_height = int(height)
        self.reset()

    # ------------------------------------------------------------------ état
    def reset(self):
        """Feuille vierge : rien de tracé, origine de ligne à 0, détecteur de saut remis à zéro."""
        self.raw = np.full((self.start_height, self.width), BLANK, dtype=np.uint8)
        self.processed = self.raw.copy()
        self.conf = np.zeros((self.start_height, self.width), dtype=np.uint8)
        self.line = 0
        self.phase_offset_px = 0
        self.jump_detector = LineJumpDetector()
        self.jumps_fixed = 0
        self.audio_jumps = []  # 2.55.0 — sauts corrigés en direct sur l'image, pas encore dans le son gardé pour la seconde passe
        # 2.25.0 — audio de chaque ligne tracée (int16, ~11 kHz) pour la seconde passe ; suit les recadrages
        self.audio = []
        self.audio_fs = None

    @property
    def height(self) -> int:
        return int(self.raw.shape[0])

    # ------------------------------------------------------------------ tracé
    def _grow(self):
        pad = np.full((GROW, self.width), BLANK, np.uint8)
        self.raw = np.vstack((self.raw, pad))
        self.processed = np.vstack((self.processed, pad.copy()))
        self.conf = np.vstack((self.conf, np.zeros((GROW, self.width), np.uint8)))

    def add_line(self, px_row, conf_row=None, audio=None, audio_fs=None):
        """Ajoute une ligne démodulée (largeur self.width), calée sur l'origine de ligne. Renvoie la ligne
        effectivement écrite (après calage) et sa confiance (0..1). `audio` : l'audio de la ligne, gardé pour
        la seconde passe (une ligne sans audio rend la seconde passe impossible pour cette carte)."""
        if len(self.audio) == self.line:
            self.audio.append(audio)
            if audio_fs:
                self.audio_fs = float(audio_fs)
        px = np.asarray(px_row)
        if self.line >= self.raw.shape[0]:
            self._grow()
        c = np.ones(self.width) if conf_row is None else np.asarray(conf_row, dtype=np.float64)
        if len(c) != self.width:
            c = np.ones(self.width)
        shift = int(self.phase_offset_px) % self.width
        if shift:
            px = np.roll(px, -shift)
            c = np.roll(c, -shift)
        self.conf[self.line, :] = np.clip(c * 255.0, 0, 255).astype(np.uint8)
        self.raw[self.line, :] = px
        self.processed[self.line, :] = px
        self.line += 1
        return px, c

    def chart_audio(self):
        """Audio des lignes tracées, s'il est complet (une entrée par ligne), sinon None."""
        n = int(self.line)
        a = self.audio[:n]
        if n == 0 or len(a) != n or any(x is None for x in a):
            return None
        return list(a)

    # ------------------------------------------------------------------ recadrages
    def crop(self, top: int, bottom: int):
        """Ne garde que les lignes [top, bottom) (image, vue retraitée, confiance)."""
        top, bottom = int(top), int(bottom)
        for name in ("raw", "processed", "conf"):
            arr = getattr(self, name)
            if arr is not None and len(arr) >= bottom:
                setattr(self, name, np.ascontiguousarray(arr[top:bottom]))
        self.audio = self.audio[top:bottom] if len(self.audio) >= bottom else []
        self.line = int(bottom - top)
        self.audio_jumps = [[max(0, r - top), s] for r, s in self.audio_jumps if r < bottom]
        hints = [r - top for r in self.jump_detector.hints if top <= r <= bottom]
        self.jump_detector = LineJumpDetector()  # numéros de ligne changés
        self.jump_detector.hints = hints

    def roll_conf(self, shift: int, rows=None):
        if rows is None:
            self.conf = np.roll(self.conf, shift, axis=1)
        else:
            self.conf[:rows, :] = np.roll(self.conf[:rows, :], shift, axis=1)

    def recenter(self, cut: int):
        """Recadrage en cours de carte : la colonne `cut` devient le début de ligne, pour les lignes déjà
        tracées et pour les suivantes."""
        n = int(self.line)
        self.raw[:n, :] = np.roll(self.raw[:n, :], -cut, axis=1)
        self.roll_conf(-cut, n)
        self.phase_offset_px = (int(self.phase_offset_px) + int(cut)) % self.width

    def shift_tail(self, row: int, s: int):
        """2.45.0 — carte terminée : lignes à partir de `row` décalées de −s colonnes, son compris (seconde passe)."""
        n, row, s = int(self.line), int(row), int(s)
        for name in ("raw", "processed", "conf"):
            arr = getattr(self, name)
            arr[row:n] = np.roll(arr[row:n], -s, axis=1)
        self.phase_offset_px = (int(self.phase_offset_px) + s) % self.width
        self._shift_audio(row, s)

    def _shift_audio(self, row, s):
        """Son des lignes à partir de `row` décalé comme l'image : la seconde passe repart de ce son."""
        n = int(self.line)
        tail = self.audio[row:n]
        if len(self.audio) != n or not tail or any(x is None for x in tail):
            return
        flat = np.concatenate(tail)
        k = int(round(s / self.width * float(np.median([len(x) for x in tail]))))
        pad = np.zeros(abs(k), dtype=flat.dtype)
        flat = np.concatenate([flat[k:], pad]) if k > 0 else np.concatenate([pad, flat[: len(flat) + k]])
        self.audio[row:n] = np.split(flat, np.cumsum([len(x) for x in tail])[:-1])

    def settle_audio(self):
        """2.55.0 — carte terminée : le son suit les sauts corrigés en direct (la seconde passe les retrouvait dans le son)."""
        for row, s in self.audio_jumps:
            self._shift_audio(int(row), int(s))
        self.audio_jumps = []

    # ------------------------------------------------------------------ saut de ligne
    def check_line_jump(self, audio_lost=False):
        """Saut de phase de ligne (audio perdu ; audio_lost : une perte vient d'être mesurée) : la suite est remise d'un seul tenant. Renvoie
        (frontière, décalage) quand une correction vient d'être faite, sinon None."""
        n = int(self.line)
        try:
            hit = self.jump_detector.update(self.raw, n, audio_lost)
        except Exception:
            return None
        if hit is None:
            return None
        b, s = hit
        self.raw[b:n] = np.roll(self.raw[b:n], -s, axis=1)
        self.processed[b:n] = np.roll(self.processed[b:n], -s, axis=1)
        self.conf[b:n] = np.roll(self.conf[b:n], -s, axis=1)
        self.phase_offset_px = (int(self.phase_offset_px) + s) % self.width
        self.audio_jumps.append([b, s])  # 2.55.0 — le son garde le saut, lignes suivantes comprises : remis d'aplomb à la fin
        self.jump_detector.applied(b, s)
        self.jumps_fixed += 1
        return b, s
