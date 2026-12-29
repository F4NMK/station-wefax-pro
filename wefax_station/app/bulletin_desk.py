"""Poste « Météo & bulletin » : tout ce qu'il faut pour rédiger le bulletin, au même endroit.

Onglets :
1. Réceptions 24 h — cartes WEFAX et bulletins RTTY / NAVTEX archivés (heure, station, fiabilité),
   ouverture du fichier, choix de ce qui entre dans le bulletin ;
2. Bulletin — texte compilé et modifiable : sources reçues, analyse des bulletins texte (prévisions
   ponctuelles vent / mer lues et résumées en français, avertissements), observations de l'opérateur,
   évolution, qualité de réception ; copier, enregistrer, rapport ADRASEC ;
3. Statistiques — par station : cartes et bulletins reçus, fiabilité moyenne, dernière mesure de la
   table de propagation ; aide au choix des fréquences selon l'heure.

Les faits (ce qui a été reçu) et les hypothèses (calculs, projections) restent séparés, comme dans le
bulletin documentaire existant (core/bulletin_text.py), qui est réutilisé pour la partie opérateur.
"""

import os
import subprocess
import sys
import tkinter as tk
from datetime import datetime, timezone
from tkinter import filedialog, messagebox, ttk

from wefax_station.ui.placement import ensure_visible, show_over_root
from wefax_station.ui.theme import UITheme
from wefax_station.version import SOFTWARE_TITLE


def _parse_dt(s):
    try:
        dt = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


class BulletinDeskMixin:
    # ------------------------------------------------------------- données (2.17.0 : app/bulletin_compose.py)
    def _desk_documents(self, hours=24):
        return self.desk_documents(hours)

    @staticmethod
    def _doc_text(doc):
        from wefax_station.app.bulletin_compose import BulletinComposeMixin

        return BulletinComposeMixin.doc_text(doc)

    # ------------------------------------------------------------- fenêtre
    def _open_bulletin_desk(self):
        win = getattr(self, "_desk_win", None)
        if win is not None and win.winfo_exists():
            win.deiconify()
            ensure_visible(win, self.root)  # 2.14.4 — fenêtre rouverte hors écran
            win.lift()
            self._desk_refresh()
            return
        win = tk.Toplevel(self.root)
        win.title(f"Météo & bulletin — {SOFTWARE_TITLE}")
        win.configure(bg=UITheme.BG_PANEL)
        win.geometry("1000x720")
        show_over_root(win, self.root)
        win.minsize(680, 460)
        self._desk_win = win
        nb = ttk.Notebook(win)
        nb.pack(fill="both", expand=True, padx=6, pady=6)
        self._desk_nb = nb

        # --- 1. réceptions
        t1 = tk.Frame(nb, bg=UITheme.BG_PANEL)
        nb.add(t1, text="1 · Réceptions 24 h")
        cols = (
            ("inc", "Bulletin", 64),
            ("time", "UTC", 110),
            ("kind", "Type", 110),
            ("station", "Station", 80),
            ("freq", "kHz", 80),
            ("rel", "Fiabilité", 80),
            ("status", "État", 90),
            ("info", "Contenu", 330),
        )
        tree = ttk.Treeview(t1, columns=[c[0] for c in cols], show="headings", selectmode="extended")
        for k, title, w in cols:
            tree.heading(k, text=title)
            tree.column(k, width=w, stretch=k == "info", anchor="w")
        ys = ttk.Scrollbar(t1, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=ys.set)
        tree.grid(row=1, column=0, sticky="nsew", padx=(6, 0), pady=4)
        ys.grid(row=1, column=1, sticky="ns", pady=4)
        t1.rowconfigure(1, weight=1)
        t1.columnconfigure(0, weight=1)
        tk.Label(
            t1,
            text="Clic sur la colonne « Bulletin » pour inclure / exclure ; double-clic pour ouvrir le fichier.",
            bg=UITheme.BG_PANEL,
            fg=UITheme.TEXT_MUTED,
            anchor="w",
        ).grid(row=0, column=0, sticky="ew", padx=6)
        bar = tk.Frame(t1, bg=UITheme.BG_PANEL)
        bar.grid(row=2, column=0, columnspan=2, sticky="ew", padx=6, pady=(0, 6))
        tk.Button(bar, text="↻ Actualiser", command=self._desk_refresh).pack(side="left", padx=(0, 6))
        tk.Button(bar, text="📂 Ouvrir", command=lambda: self._desk_open(tree)).pack(side="left", padx=(0, 6))
        tk.Button(
            bar,
            text="➜ Rédiger le bulletin avec la sélection",
            bg="#047857",
            fg="#ffffff",
            command=lambda: (self._desk_compile(), nb.select(1)),
        ).pack(side="left")
        tree.bind("<Double-1>", lambda e: self._desk_open(tree))
        tree.bind("<Button-1>", lambda e: self._desk_toggle(tree, e), add="+")
        self._desk_tree = tree

        # --- 2. bulletin
        t2 = tk.Frame(nb, bg=UITheme.BG_PANEL)
        nb.add(t2, text="2 · Bulletin")
        # 2.8.3 — deux rangées (huit boutons sur une ligne débordaient de la fenêtre) : le bulletin en haut,
        # les outils qui l'alimentent en dessous.
        bar2 = tk.Frame(t2, bg=UITheme.BG_PANEL)
        bar2.pack(fill="x", padx=6, pady=(6, 2))
        bar3 = tk.Frame(t2, bg=UITheme.BG_PANEL)
        bar3.pack(fill="x", padx=6, pady=(0, 6))
        tk.Label(bar2, text="Bulletin :", bg=UITheme.BG_PANEL, fg=UITheme.TEXT_MUTED, width=9, anchor="w").pack(
            side="left"
        )
        tk.Label(bar3, text="Alimenter :", bg=UITheme.BG_PANEL, fg=UITheme.TEXT_MUTED, width=9, anchor="w").pack(
            side="left"
        )
        for bar, text, cmd, bg in (
            (bar2, "↻ Recompiler", self._desk_compile, "#047857"),
            (bar2, "📋 Copier", lambda: self._desk_copy(), "#334155"),
            (bar2, "💾 Enregistrer…", lambda: self._desk_save(), "#334155"),
            (bar2, "📋 Rapport ADRASEC", lambda: self.bulletins_ui._generate_orsec_bulletin_dialog(), "#d97706"),
            (bar3, "✏️ Annoter la carte…", self._annotate_card, "#334155"),
            (bar3, "📐 Repérer la carte…", self._start_georef, "#334155"),
            (bar3, "👁 Observations locales…", lambda: self._show_settings("METEO"), "#334155"),
            (bar3, "🧭 Vent géostrophique…", self._weather_dialog, "#334155"),  # (n'est plus dans le menu)
        ):
            b = tk.Button(bar, text=text, command=cmd, bg=bg, fg="#ffffff", relief="flat", padx=8, pady=3)
            b.pack(side="left", padx=(0, 6))
            if "Rapport ADRASEC" in text:
                self.register_report_button(b)
        self._desk_detail = tk.BooleanVar(self._desk_win, value=False)  # 2.51.0 — l'essentiel d'abord, le détail à la demande
        tk.Checkbutton(bar2, text="Tout le détail", variable=self._desk_detail, command=self._desk_compile, bg=UITheme.BG_PANEL,
                       fg="#e2e8f0", selectcolor="#0b1220", activebackground=UITheme.BG_PANEL).pack(side="left", padx=6)
        self._desk_text = tk.Text(
            t2,
            wrap="word",
            bg="#0b1220",
            fg="#e2e8f0",
            insertbackground="#e2e8f0",
            font=("Consolas", 10),
            padx=10,
            pady=8,
        )
        self._desk_text.pack(fill="both", expand=True, padx=6, pady=(0, 6))

        # --- 3. statistiques
        t3 = tk.Frame(nb, bg=UITheme.BG_PANEL)
        nb.add(t3, text="3 · Statistiques de réception")
        self._desk_stats = tk.Text(
            t3, wrap="none", bg="#0b1220", fg="#e2e8f0", font=("Consolas", 10), padx=10, pady=8
        )
        self._desk_stats.pack(fill="both", expand=True, padx=6, pady=6)
        self._desk_included = set()
        self._desk_refresh(first=True)
        self._desk_compile()

    # ------------------------------------------------------------- actions
    def _desk_refresh(self, first=False):
        tree = getattr(self, "_desk_tree", None)
        if tree is None or not tree.winfo_exists():
            return
        docs = self._desk_documents()
        self._desk_docs = {d["id"]: d for d in docs}
        if first:  # par défaut : les bulletins texte et la dernière carte de chaque station
            self._desk_included |= self.default_included(docs)
        tree.delete(*tree.get_children())
        for d in docs:
            info = self.doc_info(d)
            tree.insert(
                "",
                "end",
                iid=d["id"],
                values=(
                    "☑" if d["id"] in self._desk_included else "☐",
                    d["start"].strftime("%d/%m %H:%M"),
                    d["kind"],
                    d["station"],
                    f"{d['freq']:.1f}" if d["freq"] else "",
                    f"{d['rel']} % {d['grade']}" if d["rel"] is not None else "—",
                    d["status"],
                    info,
                ),
            )
        self._desk_fill_stats(docs)

    def _desk_toggle(self, tree, event):
        if tree.identify_column(event.x) != "#1":
            return
        iid = tree.identify_row(event.y)
        if not iid:
            return
        if iid in self._desk_included:
            self._desk_included.discard(iid)
        else:
            self._desk_included.add(iid)
        tree.set(iid, "inc", "☑" if iid in self._desk_included else "☐")

    def _desk_open(self, tree):
        sel = tree.selection()
        if not sel:
            return
        d = self._desk_docs.get(sel[0])
        if not d:
            return
        # 2.8.8 : un bulletin texte s'ouvre dans le téléscripteur (texte reçu + lecture en français)
        if d["kind"] != "Carte WEFAX" and hasattr(self, "bulletins_ui"):
            self.bulletins_ui.show_document(d["id"])
            return
        f = self.doc_file_to_open(d)
        if f is None:
            messagebox.showinfo("Ouvrir", "Fichier introuvable (purgé par la rétention ?).", parent=tree)
            return
        try:
            if sys.platform == "win32":
                os.startfile(str(f))  # noqa: S606 — ouverture par l'application associée
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(f)])
            else:
                subprocess.Popen(["xdg-open", str(f)])
        except Exception as exc:
            messagebox.showwarning("Ouvrir", str(exc), parent=tree)

    def _desk_compile(self):
        txt = getattr(self, "_desk_text", None)
        if txt is None or not txt.winfo_exists():
            return
        docs = [d for d in getattr(self, "_desk_docs", {}).values() if d["id"] in self._desk_included]
        observations = {}
        if hasattr(self, "ent_press"):
            observations = {
                "Date UTC": self.obs_time.get(),
                "Pression hPa": self.ent_press.get(),
                "Tendance 3 h": self.cmb_ptrend.get(),
                "Température °C": self.ent_temp.get(),
                "Humidité %": self.ent_rh.get(),
                "Vent": self.cmb_wind.get(),
                "Ciel": self.cmb_sky.get(),
            }
        txt.delete("1.0", "end")
        full = bool(self._desk_detail.get()) if hasattr(self, "_desk_detail") else False
        txt.insert("1.0", self.compose_desk_bulletin(docs, observations, detail=full))  # 2.17.0 : app/bulletin_compose.py

    def _desk_copy(self):
        text = self._desk_text.get("1.0", "end-1c")
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.lbl_status.configure(text="Bulletin copié dans le presse-papiers.")

    def _desk_save(self):
        path = filedialog.asksaveasfilename(
            parent=self._desk_win,
            initialdir=str(self.bulletin_save_dir()),
            initialfile=self.default_bulletin_name(),
            defaultextension=".txt",
            filetypes=[("Texte", "*.txt")],
        )
        if path:
            self.save_bulletin_file(path, self._desk_text.get("1.0", "end-1c"))

    def _desk_fill_stats(self, docs):
        box = getattr(self, "_desk_stats", None)
        if box is None or not box.winfo_exists():
            return
        box.delete("1.0", "end")
        box.insert("1.0", self.desk_stats_text(docs))
