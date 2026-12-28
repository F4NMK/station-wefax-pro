"""Assistant Winlink de la version Qt (2.17.0) : passerelle → connexion → fin de session (GRIB, retour météo).

Station WEFAX PRO n'émet jamais : elle règle le poste, libère le port CI-V et la carte son pour VARA HF,
ouvre Winlink Express et lit les fichiers GRIB reçus. La logique est commune : app/winlink_link.py.
"""

from datetime import datetime, timezone

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QScrollArea,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from wefax_station.qt.textfit import roomy
from wefax_station.qt.dialogs import TextDialog, button, note

LEVEL_COLORS = {"OK": "#34d399", "INFO": "#93c5fd", "ATTENTION": "#fbbf24", "BLOQUANT": "#f87171"}


def readonly_text(lines=12):
    t = QPlainTextEdit()
    t.setReadOnly(True)
    t.setMinimumHeight(lines * 16)
    return t


class WinlinkDialog(QDialog):
    def __init__(self, station, parent=None):
        super().__init__(parent)
        from wefax_station.winlink import express as wlx

        self.wlx = wlx
        self.station = station
        self.rows = []
        self.setWindowTitle("Winlink par VARA HF — assistant")
        self.resize(940, 820)
        # 2.19.0 — contenu dans une zone à défilement : l'assistant reste utilisable sur un écran de 720 px
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        content = QWidget()
        scroll.setWidget(content)
        outer.addWidget(scroll)
        lay = QVBoxLayout(content)
        head = QHBoxLayout()
        title = QLabel("📮  Winlink par VARA HF")
        title.setStyleSheet("color:#f5c46b; font-size:15pt; font-weight:bold;")
        head.addWidget(title)
        head.addStretch(1)
        self.b_install = button("Installation", self.show_install)
        head.addWidget(self.b_install)
        head.addWidget(button("❓ Premiers pas", self.show_guide))
        lay.addLayout(head)
        self.l_ident = note("")
        lay.addWidget(self.l_ident)
        # étape 1
        box = QGroupBox("1 · Choisir la passerelle")
        v = QVBoxLayout(box)
        row = QHBoxLayout()
        row.addWidget(QLabel("Heure UTC :"))
        self.s_hour = QSpinBox()
        self.s_hour.setRange(0, 23)
        self.s_hour.setWrapping(True)
        self.s_hour.setValue(datetime.now(timezone.utc).hour)
        self.s_hour.valueChanged.connect(lambda _v: self.refresh_gateways())
        row.addWidget(self.s_hour)
        self.k_free = QCheckBox("VARA gratuit : passerelles « VARA HF » standard d'abord")
        self.k_free.setChecked(bool(station._wl_cfg().get("prefer_free", True)))
        self.k_free.toggled.connect(lambda _v: self.refresh_gateways(save=True))
        row.addWidget(self.k_free)
        row.addStretch(1)
        v.addLayout(row)
        self.table = roomy(QTableWidget(0, 6))
        self.table.setHorizontalHeaderLabels(["Passerelle", "Affichage du poste", "Bande", "Distance · azimut", "Liaison prévue", "Mode"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.Stretch)
        self.table.itemSelectionChanged.connect(self.update_steps)
        self.table.setMinimumHeight(150)
        v.addWidget(self.table)
        self.l_gw = note("")
        v.addWidget(self.l_gw)
        lay.addWidget(box)
        # étape 2
        box = QGroupBox("2 · Se connecter")
        v = QVBoxLayout(box)
        row = QHBoxLayout()
        self.b_connect = button("📡  CONNEXION À WINLINK", self.connect_session, "#047857")
        row.addWidget(self.b_connect)
        row.addWidget(button("📝 Demander une prévision GRIB (facultatif)…", self.show_request))
        row.addStretch(1)
        v.addLayout(row)
        self.t_steps = readonly_text(11)
        v.addWidget(self.t_steps)
        lay.addWidget(box, 1)
        # étape 3
        box = QGroupBox("3 · Terminer et revenir à la météo")
        v = QVBoxLayout(box)
        row = QHBoxLayout()
        self.b_end = button("⏹  DÉCONNEXION · RÉCUPÉRER LE GRIB · RETOUR WEFAX / RTTY", self.finish_session, "#1d4ed8")
        row.addWidget(self.b_end)
        row.addWidget(button("📂 GRIB reçus…", self.show_received))
        row.addStretch(1)
        v.addLayout(row)
        self.l_end = note("")
        v.addWidget(self.l_end)
        lay.addWidget(box)
        self.refresh_identity()
        self.refresh_gateways()

    # ---------------------------------------------------------------- état
    def refresh_identity(self):
        s = self.station
        info = s.winlink_info()
        diag = s.winlink_install_report()
        bad = [d for d in diag if d[0] in ("BLOQUANT", "ATTENTION")]
        block = any(d[0] == "BLOQUANT" for d in diag)
        self.b_install.setText((("⛔ " if block else "⚠️ ") + f"{len(bad)} point(s) à vérifier") if bad else "✅ Installation prête")
        self.l_ident.setText(
            f"Indicatif {info.get('callsign') or '?'} · locator {info.get('grid') or '?'} · "
            f"Winlink Express {'trouvé' if info.get('rms_dir') else 'introuvable'} · "
            f"VARA HF {'trouvé' if info.get('vara_dir') else 'introuvable'}"
        )

    def refresh_gateways(self, save=False):
        s = self.station
        self.rows = s.winlink_gateways(self.s_hour.value(), self.k_free.isChecked() if save else None)
        self.table.setRowCount(len(self.rows))
        for r, g in enumerate(self.rows):
            vals = (
                g["call"], f"{g['dial_khz']:.1f} kHz USB-D", self.wlx.band_name(g["center_khz"]),
                f"{g['dist_km']:.0f} km · {g['bearing']:.0f}°", f"{g['score']}/100" if g["score"] is not None else "—",
                ", ".join(g["modes"]),
            )
            for c, v in enumerate(vals):
                self.table.setItem(r, c, QTableWidgetItem(v))
        if self.rows:
            self.table.selectRow(0)
        self.l_gw.setText(
            "Classées par la prévision de liaison de Winlink Express pour l'heure choisie (moins de 60 km : écartées). "
            "Liste à jour : Winlink Express › Channel Selection › Update Table Via Internet."
            if self.rows else
            "Aucune passerelle : Winlink Express introuvable, locator absent, ou liste des canaux jamais téléchargée "
            "(Winlink Express › Channel Selection › Update Table Via Internet)."
        )
        self.update_steps()

    def selected(self):
        r = self.table.currentRow()
        return self.rows[r] if 0 <= r < len(self.rows) else None

    def update_steps(self):
        s = self.station
        active = bool(getattr(s, "winlink_session_active", False))
        gw = getattr(s, "_wl_gw_active", None) if active else self.selected()
        self.b_connect.setEnabled(not active and gw is not None)
        self.b_end.setEnabled(active)
        if not active:
            if gw is None:
                self.t_steps.setPlainText("Choisissez d'abord une passerelle (étape 1).")
            else:
                self.t_steps.setPlainText(
                    "Le bouton « Connexion à Winlink » va :\n"
                    f"  • régler le poste sur {gw['dial_khz']:.1f} kHz USB-D ({gw['call']}) ;\n"
                    "  • mettre la réception météo en pause et libérer le port CI-V et la carte son ;\n"
                    "  • ouvrir Winlink Express s'il est fermé, et copier l'indicatif de la passerelle ;\n"
                    "  • vous afficher ici, pas à pas, quoi faire dans Winlink Express.\n\n"
                    "Rien n'est émis par Station WEFAX : c'est VARA qui émet, quand vous cliquez « Start »."
                )
            return
        self.t_steps.setPlainText(
            f"SESSION EN COURS — {gw['call']} · {gw['dial_khz']:.1f} kHz USB-D · poste libéré pour VARA\n\n"
            + ("⚠ ACCORDEUR EN BYPASS (mis à l'arrêt pour la réception) : remettez-le en service avant « Start », appui bref sur "
               "TUNER, puis accord si besoin.\n\n" if getattr(s, "tuner_was_on", False) else "") +
            "Dans Winlink Express :\n"
            "  1. En haut, liste « Open Session » : choisir « Vara HF Winlink », puis « Open Session ».\n"
            f"  2. Fenêtre VARA HF Winlink › « Channel Selection » : double-cliquer {gw['call']}\n"
            "     (ou coller l'indicatif déjà copié — Ctrl+V — dans la case de la passerelle).\n"
            f"  3. Vérifier que le poste affiche {gw['dial_khz']:.1f} kHz. Écouter 30 s : fréquence libre ?\n"
            "  4. « Start » : VARA appelle la passerelle ; les messages s'échangent tout seuls.\n"
            "  5. Après « Disconnected », FERMER la fenêtre VARA HF Winlink (elle tient le port du poste).\n"
            "  6. Ici : étape 3.\n\n"
            "Pendant l'émission, l'indicateur Po du poste doit monter. S'il reste à zéro : entrée de modulation DATA sur "
            "USB (IC-705 / IC-7300 : SET › Connectors › MOD Input › DATA MOD = USB, USB MOD Level ≈ 50 %)."
        )

    # ---------------------------------------------------------------- actions
    def connect_session(self):
        s = self.station
        gw = self.selected()
        if gw is None:
            return False
        s.winlink_session_start(gw)
        if not getattr(s, "winlink_session_active", False):
            return False
        s._wl_gw_active = gw
        QGuiApplication.clipboard().setText(gw["call"])
        state = s._wl_launch_express()
        s.log_event(f"📮 Winlink Express {state} ; indicatif {gw['call']} copié dans le presse-papiers.")
        self.l_end.setText("")
        self.update_steps()
        return True

    def finish_session(self):
        s = self.station
        s.winlink_session_end()
        self.l_end.setText(s.winlink_finish_text())
        self.update_steps()

    # ---------------------------------------------------------------- petites fenêtres
    def show_guide(self):
        from wefax_station.app.winlink_link import GUIDE

        TextDialog("Premiers pas avec Winlink", lambda: GUIDE, self, size=(840, 660)).show()

    def show_install(self):
        d = InstallDialog(self.station, self)
        d.finished.connect(lambda _r: (self.refresh_identity(), self.refresh_gateways()))
        d.show()
        return d

    def show_request(self):
        d = RequestDialog(self.station, self)
        d.show()
        return d

    def show_received(self):
        d = TextDialog("Fichiers GRIB reçus par Winlink", self.station.winlink_received_text, self, size=(840, 560))
        d.show()
        return d


class InstallDialog(QDialog):
    def __init__(self, station, parent=None):
        super().__init__(parent)
        self.station = station
        self.setWindowTitle("Vérifier l'installation Winlink / VARA HF")
        self.resize(880, 600)
        lay = QVBoxLayout(self)
        cfg = station._wl_cfg()
        g = QGridLayout()
        self.e_rms = QLineEdit(cfg.get("rms_dir", ""))
        self.e_vara = QLineEdit(cfg.get("vara_dir", ""))
        for r, (label, e) in enumerate((("Dossier Winlink Express (vide = automatique)", self.e_rms),
                                         ("Dossier VARA HF (vide = automatique)", self.e_vara))):
            g.addWidget(QLabel(label), r, 0)
            g.addWidget(e, r, 1)
            g.addWidget(button("Parcourir…", lambda e=e: e.setText(QFileDialog.getExistingDirectory(self) or e.text())), r, 2)
        g.addWidget(button("Vérifier", self.refresh, "#1d4ed8"), 0, 3, 2, 1)
        lay.addLayout(g)
        self.txt = readonly_text(20)
        lay.addWidget(self.txt, 1)
        lay.addWidget(button("Fermer", self.close), 0, Qt.AlignRight)
        self.refresh()

    def refresh(self):
        s = self.station
        c = s._wl_cfg()
        c["rms_dir"], c["vara_dir"] = self.e_rms.text().strip(), self.e_vara.text().strip()
        s._wl_save_cfg(c)
        L = ["Diagnostic (lecture seule : rien n'est modifié sur votre PC)", ""]
        for lvl, what, fix in s.winlink_install_report():
            L.append(f"[{lvl}] {what}")
            if fix:
                L.append(f"        → {fix}")
        self.txt.setPlainText("\n".join(L))


class RequestDialog(QDialog):
    def __init__(self, station, parent=None):
        super().__init__(parent)
        from wefax_station.winlink import saildocs

        self.saildocs = saildocs
        self.station = station
        self.setWindowTitle("Demander une prévision GRIB à Saildocs")
        self.resize(840, 560)
        lay = QVBoxLayout(self)
        row = QHBoxLayout()
        self.combos = {}
        for key, label, vals, default in (
            ("zone", "Zone", tuple(station.SAILDOCS_ZONES), "moyenne (±2,5°)"),
            ("step", "Maille", ("0.5", "1"), "1"),
            ("hours", "Horizon", ("48 h", "72 h", "120 h"), "72 h"),
            ("every", "Pas", ("3 h", "6 h", "12 h"), "6 h"),
        ):
            row.addWidget(QLabel(label))
            c = QComboBox()
            c.addItems(vals)
            c.setCurrentText(default)
            c.currentTextChanged.connect(lambda _v: self.update_text())
            row.addWidget(c)
            self.combos[key] = c
        self.k_waves = QCheckBox("vagues")
        self.k_waves.setChecked(True)
        self.k_waves.toggled.connect(lambda _v: self.update_text())
        row.addWidget(self.k_waves)
        self.k_land = QCheckBox("terre (rafales, pluie, orages)")
        self.k_land.setToolTip("Ajoute GUST, RAIN, AIRTMP et CAPE : utile au bulletin ADRASEC, fichier ≈ 2 fois plus lourd.")
        self.k_land.setChecked(bool(getattr(station, "is_adrasec", lambda: False)()))
        self.k_land.toggled.connect(lambda _v: self.update_text())
        row.addWidget(self.k_land)
        row.addStretch(1)
        lay.addLayout(row)
        self.txt = readonly_text(14)
        lay.addWidget(self.txt, 1)
        self.b_copy = button("📋  Copier la demande", self.copy, "#1d4ed8")
        lay.addWidget(self.b_copy, 0, Qt.AlignLeft)
        self.line = ""
        self.update_text()

    def update_text(self):
        c = self.combos
        self.line, kb, minutes = self.station.saildocs_request(
            c["zone"].currentText(), c["step"].currentText(), c["hours"].currentText(), c["every"].currentText(),
            self.k_waves.isChecked(), self.k_land.isChecked(),
        )
        self.station._wl_req_line = self.line
        if not self.line:  # 2.22.1 — pas de zone GRIB sans position
            from wefax_station.weather.position import UNSET_TEXT

            self.txt.setPlainText("Demande non préparée.\n\n" + UNSET_TEXT)
            self.b_copy.setEnabled(False)
            return
        self.b_copy.setEnabled(True)
        L = [
            "Message à créer dans Winlink Express (Message › New Message)", "",
            f"À      : {self.saildocs.SAILDOCS_ADDRESS}", "Objet  : meteo", "Texte  :", "", f"    {self.line}", "",
            f"Réponse estimée ≈ {kb:.0f} ko, soit ≈ {minutes:.0f} min en VARA HF gratuit.",
        ]
        if kb > 25:
            L.append("Fichier lourd pour la radio : réduire la zone, la maille ou l'horizon.")
        L += ["", "« Post to Outbox », puis connexion (étape 2) : la demande part. La réponse arrive à une session suivante ; "
                  "Station WEFAX la lit toute seule et l'ajoute au rapport météo."]
        self.txt.setPlainText("\n".join(L))

    def copy(self):
        QGuiApplication.clipboard().setText(self.line)
        self.station.log_event("📋 Demande Saildocs copiée dans le presse-papiers.")
        self.b_copy.setText("✅ Copiée — collez-la dans le message Winlink")


class WinlinkMessageDialog(QDialog):
    """2.29.0 — message Winlink du bulletin ADRASEC : texte court et carte réduite, prêts à joindre.

    Rien n'est envoyé par Station WEFAX PRO : l'opérateur crée le message dans Winlink Express (ou Pat), y colle
    le texte, joint la carte, puis se connecte (VARA HF, ou paquet VHF par une passerelle proche)."""

    def __init__(self, station, parent=None):
        super().__init__(parent)
        self.station = station
        self.arb = station.hybrid_arbiter
        self.setWindowTitle("Message Winlink du bulletin")
        self.resize(860, 640)
        lay = QVBoxLayout(self)
        row = QHBoxLayout()
        row.addWidget(QLabel("Destinataire(s)"))
        self.e_to = QLineEdit(str(self.arb.plan.get("winlink_destinataires", "")))
        self.e_to.setPlaceholderText("indicatifs ou adresses, séparés par des virgules (ex. F1ABC, cellule@exemple.fr)")
        row.addWidget(self.e_to, 1)
        row.addWidget(button("Enregistrer", self._save_to))
        lay.addLayout(row)
        self.l_head = note("")
        lay.addWidget(self.l_head)
        self.txt = readonly_text(18)
        lay.addWidget(self.txt, 1)
        bar = QHBoxLayout()
        bar.addWidget(button("🔄 Refaire le bulletin", self.rebuild, "#1d4ed8"))
        bar.addWidget(button("📋 Copier l'objet", self.copy_subject))
        bar.addWidget(button("📋 Copier le texte", self.copy_body))
        bar.addWidget(button("📂 Dossier des pièces jointes", self.open_dir))
        bar.addStretch(1)
        bar.addWidget(button("Fermer", self.close))
        lay.addLayout(bar)
        lay.addWidget(note(
            "Winlink Express : Message › New Message, coller l'objet et le texte, « Attachments » : joindre la carte "
            "_hf.png (liaison HF VARA) ou _vhf.png (passerelle VHF en paquet 1200 bauds, plus lente), « Post to "
            "Outbox », puis connexion par l'assistant Winlink. Pat : nouveau message dans son interface web, même "
            "contenu. Station WEFAX PRO n'émet jamais : c'est votre logiciel Winlink qui transmet."))
        self.msg = getattr(self.arb, "last_winlink_message", None)
        if not self.msg:
            self.rebuild()
        else:
            self.fill()

    def rebuild(self):
        try:
            self.arb.generate_adrasec_orsec_report_1click()
        except Exception as exc:
            self.station.notify_warning("Message Winlink", f"Bulletin non généré : {exc!r}")
            return
        self.msg = getattr(self.arb, "last_winlink_message", None)
        self.fill()

    def fill(self):
        m = self.msg
        if not m:
            self.l_head.setText("Message non préparé : le profil n'est pas « Membre ADRASEC » (Réglages › Opérateur), "
                                "ou le bulletin n'a pas pu être écrit (voir le journal).")
            self.txt.setPlainText("")
            return
        att = m.get("attach_bytes") or {}
        parts = [f"Objet : {m['subject']}", f"texte {m['bytes'] / 1024:.1f} ko"]
        if att.get("HF"):
            parts.append(f"carte HF {att['HF'] / 1024:.0f} ko (≈ {m['minutes_hf']:.0f} min en VARA HF gratuit)")
        if att.get("VHF"):
            parts.append(f"carte VHF {att['VHF'] / 1024:.0f} ko (≈ {m['minutes_vhf']:.0f} min en paquet 1200 bauds)")
        if not att:
            parts.append("aucune carte jointe (pas de carte archivée)")
        self.l_head.setText(" · ".join(parts))
        self.txt.setPlainText(m["body"])

    def _save_to(self):
        self.arb.save_plan({"winlink_destinataires": self.e_to.text().strip()})

    def copy_subject(self):
        if self.msg:
            QGuiApplication.clipboard().setText(self.msg["subject"])

    def copy_body(self):
        if self.msg:
            QGuiApplication.clipboard().setText(self.msg["body"])
            self.station.log_event("📋 Texte du message Winlink copié dans le presse-papiers.")

    def open_dir(self):
        if self.msg:
            from pathlib import Path

            self.station.open_path(Path(self.msg["text_file"]).parent)
