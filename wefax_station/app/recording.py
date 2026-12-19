"""Enregistrement et relecture : bouton REC, menu « Enregistrements », choix du fichier (Tkinter).

Le moteur (enregistreur, relecture dans la chaîne de décodage) est dans app/audio_recording.py.
"""

from wefax_station.core.errors import note_swallowed
from tkinter import filedialog
import tkinter as tk


from wefax_station.ui.theme import UITheme


class RecordingMixin:
    # ----------------------------------------------------------- installation
    def _init_recording(self):
        self._init_audio_recording()  # 2.16.0 — app/audio_recording.py
        self.auto_record_var = tk.BooleanVar(master=self.root, value=False)
        if hasattr(self, "controls_slot25"):
            self.btn_rec = tk.Button(
                self.controls_slot25,
                text="⏺ REC",
                command=self._toggle_recording,
                bg="#334155",
                fg="#ffffff",
                font=("Segoe UI", 8, "bold"),
                bd=1,
                relief="raised",
                padx=6,
                pady=2,
                cursor="hand2",
            )
            self.btn_rec.pack(side="left", padx=2)
            try:
                self._register_tip25(
                    self.btn_rec,
                    "audio",
                    "BOUTON COMMUTATEUR : enregistre l'audio brut reçu (WAV) pour le rejouer "
                    "et analyser une réception difficile.",
                )
            except Exception as _exc:
                note_swallowed("app.recording:40", _exc)
        try:
            menubar = self.root.nametowidget(self.root.cget("menu"))
            menu = tk.Menu(menubar, tearoff=False, bg=UITheme.BG_PANEL, fg=UITheme.TEXT_PRIMARY)
            menu.add_command(
                label="⏺ Démarrer / arrêter l'enregistrement audio", command=self._toggle_recording
            )
            menu.add_checkbutton(
                label="Enregistrer automatiquement chaque carte WEFAX (START → fin)",
                variable=self.auto_record_var,
            )
            menu.add_separator()
            menu.add_command(
                label="▶ Rejouer un enregistrement WAV dans le décodeur…", command=self._replay_wav_dialog
            )
            menu.add_command(
                label="⏹ Arrêter la relecture", command=lambda: self._stop_replay("Arrêt opérateur")
            )
            menu.add_separator()
            menu.add_command(
                label="📂 Ouvrir le dossier des enregistrements", command=self._open_recordings_dir
            )
            menubar.add_cascade(label="Enregistrements", menu=menu)
        except tk.TclError:
            pass

    def _open_recordings_dir(self):
        d = self._recordings_dir()
        d.mkdir(parents=True, exist_ok=True)
        self._open_local(str(d)) if hasattr(self, "_open_local") else None

    # ------------------------------------------------------------ enregistrement
    def show_recording_state(self):
        """Bouton REC d'après l'enregistrement en cours."""
        if hasattr(self, "btn_rec"):
            on = self.audio_recorder.active
            self.btn_rec.configure(text="⏺ REC ON" if on else "⏺ REC", bg="#b91c1c" if on else "#334155")

    # ---------------------------------------------------------------- relecture
    def _replay_wav_dialog(self):
        path = filedialog.askopenfilename(
            title="Rejouer un enregistrement audio",
            initialdir=str(self._recordings_dir()),
            filetypes=[("Audio WAV", "*.wav"), ("Tous", "*.*")],
        )
        if path:
            self._start_replay(path)

