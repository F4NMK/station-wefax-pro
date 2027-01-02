"""Cycle de vie : journal, file d'événements, tâches périodiques, fermeture, compilation."""

from wefax_station.core.errors import note_swallowed
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from wefax_station.version import PROJECT_ROOT



def open_build_window(bat):
    """2.54.1 — lance le .bat de compilation dans sa propre fenêtre. Le Python qui fait tourner l'application est
    indiqué au .bat : il peut être portable, donc ni dans le PATH ni connu de Windows. Guillemets doublés et « /s » :
    un dossier avec espace, accent, parenthèse ou « & » est accepté."""
    env = dict(os.environ)
    own = Path(sys.executable).with_name("python.exe")
    if own.is_file():
        env["STATION_WEFAX_PYTHON"] = str(own)
    flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
    return subprocess.Popen(f'cmd.exe /s /c ""{bat}""', cwd=str(Path(bat).parent), env=env, creationflags=flags)


class LifecycleMixin:
    """Partie Tkinter du cycle de vie : affichage du journal, services de l'hôte (minuteries, messages),
    bandeau « occupé », fermeture, compilation. Le journal, les tâches périodiques et l'enregistreur de gel
    sont dans app/station_core.py (sans interface)."""

    # ------------------------------------------------------------- journal
    def show_log_line(self, text):
        """Ligne du journal affichée (onglet Diagnostics) ; le texte affiché est limité à ~1 500 lignes."""
        self._append_log_widget(text)
        for log_attr in ("txt_log", "log_text", "txt_diagnostics"):
            w_log = getattr(self, log_attr, None)
            if w_log is not None:
                try:
                    line_cnt = int(str(w_log.index("end-1c")).split(".")[0])
                    if line_cnt > 1500:
                        w_log.delete("1.0", f"{line_cnt - 1200}.0")
                except Exception as _exc:
                    note_swallowed("app.lifecycle:28", _exc)

    def _build_permanent_log_dock(self, parent):
        frame = tk.LabelFrame(
            parent, text="Journal CAT / Audio / Scan - diagnostics", bg="#090d16", fg="#38bdf8"
        )
        frame.pack(fill="both", expand=True, padx=6, pady=4)
        bar = tk.Frame(frame, bg="#090d16")
        bar.pack(fill="x")
        tk.Button(bar, text="Export log", command=lambda: self._diag_export_log()).pack(
            side="right", padx=4, pady=4
        )
        tk.Button(bar, text="Effacer", command=lambda: self.txt_logs.delete("1.0", "end")).pack(
            side="right", padx=4
        )
        follow = tk.BooleanVar(master=frame, value=True)
        self._diag_log_follow = follow
        tk.Checkbutton(
            bar, text="Suivre la fin", variable=follow, bg="#090d16", fg="#cbd5e1", selectcolor="#1e293b"
        ).pack(side="left")
        body = tk.Frame(frame)
        body.pack(fill="both", expand=True)
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=1)
        self.txt_logs = tk.Text(
            body, wrap="none", height=16, width=40, bg="#020617", fg="#38bdf8", font=("Consolas", 9)
        )
        ys = ttk.Scrollbar(body, orient="vertical", command=self.txt_logs.yview)
        xs = ttk.Scrollbar(body, orient="horizontal", command=self.txt_logs.xview)
        self.txt_logs.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        self.txt_logs.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        xs.grid(row=1, column=0, sticky="ew")

    def _diag_export_log(self):
        p = filedialog.asksaveasfilename(
            parent=self.txt_logs.winfo_toplevel(),
            title="Exporter le journal visible",
            defaultextension=".txt",
            initialfile="WEFAX_log_" + datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%SZ") + ".txt",
            filetypes=[("Journal texte UTF-8", "*.txt")],
        )
        if not p:
            return
        try:
            content = self.txt_logs.get("1.0", "end-1c")
            with open(p, "w", encoding="utf-8-sig") as f:
                f.write("Station WEFAX - export UTC " + datetime.now(timezone.utc).isoformat() + "\n")
                f.write("Journal visible ; Effacer retire les anciennes lignes de cet export.\n")
                f.write("Le CSV de session peut contenir des evenements supplementaires.\n\n")
                f.write(content + "\n")
            self.log_event("Export log termine : " + p)
        except OSError as exc:
            messagebox.showerror("Export log", str(exc), parent=self.txt_logs.winfo_toplevel())

    def _append_log_widget(self, text):
        ts = datetime.now(timezone.utc).strftime("%H:%M:%S")
        try:
            self.txt_logs.insert("end", f"[{ts} UTC] {text}\n")
            if not hasattr(self, "_diag_log_follow") or self._diag_log_follow.get():
                self.txt_logs.see("end")
        except tk.TclError:
            pass
        except AttributeError:
            pass

    # ------------------------------------------------- 2.15.8 : services de l'hôte (contrat d'interface)
    # Ce que la logique (arbitre, planification, automatismes) demande à l'interface. Une autre interface
    # (Qt…) fournit les mêmes méthodes ; voir INTERFACE.md.
    def call_later(self, ms, fn):
        """Exécute fn() sur le fil de l'interface dans ms millisecondes. Renvoie un identifiant annulable."""
        return self.root.after(int(ms), fn)

    def cancel_call(self, handle):
        try:
            self.root.after_cancel(handle)
        except Exception as _exc:
            note_swallowed("app.lifecycle:105", _exc)

    def notify_warning(self, title, text):
        """Avertissement à l'opérateur (fenêtre modale sous Tkinter)."""
        messagebox.showwarning(title, text)

    def ask_yes_no(self, title, text):
        """2.15.14 — question à l'opérateur (Oui / Non). Vrai si l'opérateur accepte."""
        return bool(messagebox.askyesno(title, text))

    def ask_update_when(self, title, text, pending=False):
        """2.55.0 — mise à jour : "maintenant", "entre deux cartes" ou "" (ne rien changer)."""
        if pending:
            return "maintenant" if messagebox.askyesno(title, text + "\n\nMettre à jour maintenant ?") else ""
        r = messagebox.askyesnocancel(title, text + "\n\nOui : maintenant. Non : entre deux cartes.")
        return "" if r is None else ("maintenant" if r else "entre deux cartes")

    def notify_info(self, title, text):
        """2.16.0 — information à l'opérateur (fenêtre modale sous Tkinter)."""
        messagebox.showinfo(title, text)

    def notify_error(self, title, text):
        """2.15.14 — erreur signalée à l'opérateur (fenêtre modale sous Tkinter)."""
        messagebox.showerror(title, text)

    def refresh_propagation_views(self):
        """Met à jour les vues de la table de propagation."""
        return self._refresh_propagation_views()

    # ------------------------------------------------------------------ 2.10.0 : aperçu du secteur
    _OUTLOOK_COLORS = {"VERT": "#166534", "JAUNE": "#a16207", "ORANGE": "#c2410c", "ROUGE": "#b91c1c"}
    _OUTLOOK_DOTS = {"VERT": "🟢", "JAUNE": "🟡", "ORANGE": "🟠", "ROUGE": "🔴"}

    def show_sector_outlook(self, nc):
        """Situation et prévision 3-6 h sur le bouton « Météo & bulletin »."""
        btn = getattr(self, "btn_meteo_desk", None)
        if btn is None:
            return
        rel = nc["reliability"]
        lvl = nc.get("level")
        if nc.get("no_position"):  # 2.22.1
            text = "Météo & bulletin\n📍 position non renseignée"
            bg = "#92400e"
        elif lvl:
            text = f"Météo & bulletin\n{self._OUTLOOK_DOTS.get(lvl, '')} 3-6 h · fiab. {rel['score']} % [{rel['grade']}]"
            bg = self._OUTLOOK_COLORS.get(lvl, "#334155")
        else:
            text = "Météo & bulletin\n3-6 h : pas de prévision reçue"
            bg = "#334155"
        try:
            btn.configure(text=text, bg=bg, fg="#ffffff", activebackground=bg, font=("Segoe UI", 8, "bold"))
            if hasattr(self, "_register_tip25"):
                from wefax_station.weather.nowcast import nowcast_lines

                self._register_tip25(btn, "meteo", "\n".join(nowcast_lines(nc)[:14]))
        except Exception as _exc:
            note_swallowed("app.lifecycle:154", _exc)

    def set_busy_state(self, busy: bool, label_text: str = ""):
        self.is_busy = busy
        if busy:
            self.root.config(cursor="watch")
            self.canvas.config(cursor="watch")
            self.lbl_busy_badge.config(text=f"⏳ {label_text or 'CALCUL...'}", bg="#f59e0b", fg="#000000")
        else:
            self.root.config(cursor="")
            cur = "crosshair" if self.canvas_tool_mode != "NONE" else "fleur"
            self.canvas.config(cursor=cur)
            rx_txt = (
                f"📡 RX L.{self.rx_current_line}"
                if (self.rx_decoding_active and self.rx_current_line > 0)
                else "🟢 ARMÉ 120 RPM"
            )
            self.lbl_busy_badge.config(text=rx_txt, bg="#064e3b", fg="#6ee7b7")
        self.root.update_idletasks()

    # ------------------------------------------------------------ fermeture
    def _close(self):
        if self.connection_busy:
            messagebox.showwarning("Connexion", "Attendre la fin de la connexion.")
            return
        if self.carrier_scan_active and not messagebox.askyesno("Scan", "Fermer pendant le scan ?"):
            return
        if self.rx_current_line > 25 and self.saved_generation != self.generation:
            self._finalize_completed_wefax_chart("Fermeture ; fragment")
            if self.saved_generation != self.generation and not messagebox.askyesno(
                "Sauvegarde échouée", "Fermer malgré la carte non sauvegardée ?"
            ):
                return
        self.close_station()  # 2.16.0 — app/station_core.py
        self.root.destroy()

    # ----------------------------------------------------------- compilation
    def _compile_exe(self):
        """2.22.5 — ouvre Compiler_Station_WEFAX_PRO_exe.bat dans sa propre fenêtre de commande : une seule façon
        de compiler (environnement isolé, guide et logo embarqués, dossier de version et archive .zip)."""
        bat = Path(PROJECT_ROOT) / "Compiler_Station_WEFAX_PRO_exe.bat"
        if sys.platform != "win32" or not bat.is_file():
            messagebox.showinfo("Compiler", f"La compilation se fait sous Windows avec :\n{bat}")
            return
        if not messagebox.askyesno(
            "Compiler",
            "Ouvrir la compilation en .exe dans une fenêtre de commande ?\n\nElle installe ses outils dans un "
            "environnement à part (Internet la première fois) et dure plusieurs minutes. La réception continue.",
        ):
            return
        try:
            open_build_window(bat)  # 2.54.1
            self.log_event(f"Compilation lancée dans une fenêtre à part : {bat.name}")
        except OSError as exc:
            self.log_event("ERREUR compilation : " + repr(exc))
