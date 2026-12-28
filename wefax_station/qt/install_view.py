"""Fenêtre « Essais de l'installation » : mesurer, comparer deux montages, voir toutes les données (2.39.0).

En haut : le nom du montage en place et le bouton de mesure. Puis deux choix (référence / nouveau) et quatre onglets.
Aucun calcul ici : radio/install_test.py et app/install_watch.py."""

import html
import re
from datetime import datetime, timedelta, timezone

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit, QProgressBar,
    QSplitter, QTabWidget, QTextBrowser, QVBoxLayout, QWidget,
)

from wefax_station.qt.dialogs import button, note
from wefax_station.radio import install_test as it

COLORS = {"mieux": "#22c55e", "neutre": "#eab308", "moins": "#f97316", "coupure": "#ef4444"}
E = html.escape
GREY = "color:#94a3b8"


def _banner(level, title, text):
    return (f"<table width='100%' cellpadding='8'><tr><td style='background:{COLORS[level]}; color:#0b1120'>"
            f"<b style='font-size:12pt'>{E(title)}</b></td></tr></table><p>{E(text)}</p>")


def _table(head, rows):
    h = "".join(f"<td style='{GREY}'><b>{E(x)}</b></td>" for x in head)
    b = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table cellpadding='5' cellspacing='0' width='100%'><tr>{h}</tr>{b}</table>"


def _delta(v, good_when=None, limit=it.MIN_DB):
    """Écart en dB ; vert ou orange seulement s'il est net et si son sens veut dire quelque chose."""
    if v is None:
        return f"<span style='{GREY}'>—</span>"
    color = "" if good_when is None or abs(v) < limit else ("#4ade80" if (v > 0) == (good_when > 0) else "#fb923c")
    return f"<span style='color:{color or '#e2e8f0'}'>{v:+.0f} dB</span>".replace("-", "−", 1) if v < 0 \
        else f"<span style='color:{color or '#e2e8f0'}'>{v:+.0f} dB</span>"


def single_html(m):
    s = it.summary([m])
    H = [_banner(*it.single_verdict(s))]
    H.append("<p><b>Bruit capté sur des fréquences libres</b></p>" + _table(("Bande", "S-mètre"), [
        (E(z), it.s_text(v["dbm"]) + (f" <span style='{GREY}'>(bas de l'échelle)</span>" if v["bas"] else ""))
        for z, v in s["zones"].items()]))
    H.append("<p><b>Émetteurs du DWD</b></p>" + _table(("Station", "kHz", "S-mètre", "Au-dessus du bruit"), [
        (E(k), f"{v['khz']:.1f}", it.s_text(v["dbm"]), (f"{v['marge']:+.0f} dB" if v["marge"] is not None else "—")
         + ("" if v["entendue"] else f" <span style='{GREY}'>(non reçue)</span>")) for k, v in s["stations"].items()]))
    v = it.vdsl_check([m])
    if v:
        H.append(f"<p><b>Internet par fil téléphonique (VDSL)</b> : <span style='color:{COLORS[v['niveau']]}'><b>{E(v['titre'])}</b></span>"
                 f"<br>{E(v['texte'])}</p>" + _table(("Limite", "Juste avant", "Juste après", "Marche attendue"), [
                     (f"{x['khz'] / 1000:.3f} MHz".replace(".", ","), it.s_text(x["gauche"]), it.s_text(x["droite"]),
                      f"{x['ecart']:+.0f} dB {'✓' if x['nette'] else ''}") for x in v["marches"]]))
    H.append(f"<p style='{GREY}'>{E(m['label'])}, {m['t'][11:16]} UTC. Entre les deux tours, le bruit a varié de "
             f"{s['dispersion']:.1f} dB. L'échelle du S-mètre n'est pas étalonnée : les dB sont indicatifs.</p>")
    return "".join(H)


def compare_html(c, ref, new):
    if c is None:
        return ("<p style='font-size:11pt'>Il faut au moins une mesure de chacun des deux montages.</p>"
                "<p>1. Nommez le montage en place et mesurez.<br>2. Changez une seule chose (le choke, par exemple).<br>"
                "3. Donnez un autre nom et mesurez de nouveau, sans attendre.</p>")
    H = [_banner(c["niveau"], c["titre"], c["texte"])]
    a, b = c["a"], c["b"]
    H.append(f"<p>Référence : <b>{E(ref)}</b> ({a['n']} mesure(s)) · Nouveau : <b>{E(new)}</b> ({b['n']} mesure(s))</p>")
    H.append("<p><b>Bruit</b> (moins, c'est mieux)</p>" + _table(("Bande", "Référence", "Nouveau", "Écart"), [
        (E(z), it.s_text(a["zones"][z]["dbm"]) if z in a["zones"] else "—",
         it.s_text(b["zones"][z]["dbm"]) if z in b["zones"] else "—", _delta(d, -1, c["seuil"])) for z, d in c["zones"].items()]))
    rows = []
    for sid, khz, _z in it.STATIONS:
        x, y, d = a["stations"].get(sid), b["stations"].get(sid), c["stations"].get(sid)
        if x and y:
            rows.append((sid, f"{khz:.1f}", it.s_text(x["dbm"]), it.s_text(y["dbm"]), _delta(d["signal"]) if d else "non reçue",
                         _delta(d["marge"], 1) if d else "—"))
    H.append("<p><b>Stations</b> (la dernière colonne compte : de combien elles dépassent le bruit)</p>"
             + _table(("Station", "kHz", "Référence", "Nouveau", "Signal", "Marge sur le bruit"), rows))
    H += [f"<p style='color:#fcd34d'>⚠ {E(n)}</p>" for n in c["notes"]]
    H.append(f"<p style='{GREY}'>Écart retenu à partir de {c['seuil']:.0f} dB. dB indicatifs : un point S vaut 6 dB sur le papier, "
             "souvent moins sur le poste.</p>")
    return "".join(H)


def history_html(charts, log, labels, ref, new, cuts=()):
    keep = [x for x in (ref, new) if x] or labels
    H = ["<p><b>Coupures d'antenne des 3 derniers jours</b> (S-mètre à zéro, bruit compris)</p>"]
    H.append(_table(("Début UTC", "Durée environ", "Montage"), [
        (f"{c['debut']:%d/%m %H:%M:%S}", f"{c['duree_s']:.0f} s", E(c.get("installation") or "non noté")) for c in reversed(cuts)][:20])
        + "<p style='color:#fca5a5'>Si vous ne touchiez pas aux câbles à ces heures-là : faux contact (fiche, soudure, coax). Ne pas "
        "émettre avant de l'avoir trouvé.</p>" if cuts else f"<p style='{GREY}'>Aucune coupure relevée.</p>")
    H += ["<p><b>Cartes archivées des 7 derniers jours</b>, selon le montage en place à leur heure</p>"]
    rows = [(f"{khz:.1f}", E(lab), g["n"], "—" if g["sn"] is None else f"{g['sn']:.0f} dB",
             "—" if g["pixels"] is None else f"{g['pixels']:.0f} %", f"{g['debut']:%d/%m %H:%M} → {g['fin']:%d/%m %H:%M}")
            for khz, v in sorted(charts.items()) for lab, g in v.items() if lab in keep]
    H.append(_table(("kHz", "Montage", "Cartes", "S/N", "Pixels fiables", "Période UTC"), rows) if rows else
             f"<p style='{GREY}'>Aucune carte complète pour ces montages. Un montage posé plus tôt dans la journée ? Déclarez son "
             "heure en haut (« en place depuis ») : les cartes déjà reçues seront rangées avec.</p>")
    H.append("<p><b>Suivi continu des 3 derniers jours</b> (une ligne toutes les 20 s, médianes)</p>")
    rows = [(f"{khz:.1f}", E(stage), f"P.AMP {pre}", E(lab), f"{g['n'] / 3:.0f} min", it.s_text(g["s"]),
             "—" if g["sn"] is None else f"{g['sn']:+.0f} dB")
            for (khz, stage, pre), v in sorted(log.items()) for lab, g in v.items() if lab in keep]
    H.append(_table(("kHz", "Étape", "Préampli", "Montage", "Durée", "S-mètre", "S/N de la bande"), rows) if rows else
             f"<p style='{GREY}'>Pas encore assez de données (2 minutes au moins par montage). Le suivi a commencé avec la "
             "version 2.39.0.</p>")
    H.append("<p style='color:#fcd34d'>⚠ Ne comparer que la même fréquence, la même étape et le même préampli. Ces moyennes "
             "mêlent des heures différentes : la propagation y compte autant que le montage. La mesure reste juge.</p>")
    return "".join(H)


def parse_since(text, now=None):
    """« 11:05 » (UTC, aujourd'hui ou hier) ou « 24/12 15:20 » ; vide = maintenant (None)."""
    now = now or datetime.now(timezone.utc)
    text = text.strip().lower().replace("h", ":").replace("utc", "").strip()
    if not text:
        return None
    m = re.fullmatch(r"(?:(\d{1,2})/(\d{1,2})\s+)?(\d{1,2}):(\d{2})", text)
    if not m:
        raise ValueError("heure attendue comme 11:05, ou 24/12 15:20 (UTC)")
    d, mo, h, mn = m.groups()
    try:
        t = now.replace(hour=int(h), minute=int(mn), second=0, microsecond=0)
        if d:
            t = t.replace(month=int(mo), day=int(d))
            if t > now + timedelta(days=1):
                t = t.replace(year=t.year - 1)
        elif t > now:
            t -= timedelta(days=1)
    except ValueError:
        raise ValueError("cette date ou cette heure n'existe pas") from None
    return t


class InstallDialog(QDialog):
    def __init__(self, station, parent=None):
        super().__init__(parent)
        self.station, self.test, self._done = station, None, None
        self.setWindowTitle("Essais de l'installation (antenne, câble, choke)")
        self.resize(1080, 720)
        lay = QVBoxLayout(self)
        row = QHBoxLayout()
        row.addWidget(QLabel("Montage en place :"))
        self.label = QComboBox()
        self.label.setEditable(True)
        self.label.lineEdit().setPlaceholderText("ex. sans choke, choke simple tore, choke double tore")
        self.label.setMinimumWidth(300)
        row.addWidget(self.label, 1)
        row.addWidget(QLabel("en place depuis"))
        self.since = QLineEdit()
        self.since.setPlaceholderText("maintenant")
        self.since.setToolTip("Heure UTC, par exemple 11:05 ou 24/12 15:20. Vide : maintenant.\n"
                              "Sert à ranger les cartes déjà reçues avec le bon montage.")
        self.since.setFixedWidth(110)
        row.addWidget(self.since)
        row.addWidget(QLabel("UTC"))
        self.b_set = button("Noter", self.declare)
        self.b_set.setToolTip("Noter ce montage sans mesurer")
        row.addWidget(self.b_set)
        self.b_go = button(f"▶ Mesurer ({it.InstallTest.DURATION})", self.measure, "#0e7490")
        row.addWidget(self.b_go)
        lay.addLayout(row)
        lay.addWidget(note("Réception seule. La mesure parcourt 26 fréquences deux fois, puis cherche un bruit de VDSL, en P.AMP 1 et sans NR, puis remet vos réglages. "
                           "À lancer entre deux cartes. Ne changez qu'une chose à la fois, et mesurez avant et après sans attendre."))
        # 2.48.0 — l'application arrête l'accordeur d'un Icom à la connexion ; le rappel reste utile pour un accordeur que le poste ne commande pas
        self.tuner = note("⚠ Accordeur automatique dans la ligne (mAT-705, AH-705…) ? Mettez-le en BYPASS avant de mesurer. Il garde son "
                          "dernier accord, même éteint : hors de cette fréquence, il peut fausser la mesure. Sur l'IC-705 : écran FUNCTION, "
                          "appui BREF sur [TUNER] ; un appui long lance un accord et fait émettre le poste.", "#fcd34d")
        lay.addWidget(self.tuner)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setMaximumHeight(18)
        self.bar.hide()
        lay.addWidget(self.bar)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        self.choice = QWidget()  # 2.39.1 — moment occupé : attendre, ou passer outre
        cl = QHBoxLayout(self.choice)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.addWidget(button("⏳ Mesurer dès que possible", self.wait))
        self.b_force = button("Mesurer maintenant, quitte à manquer la prochaine carte", lambda: self._launch(True))
        cl.addWidget(self.b_force)
        cl.addStretch(1)
        self.choice.hide()
        lay.addWidget(self.choice)
        split = QSplitter(Qt.Horizontal)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.addWidget(QLabel("Mesures (heures UTC)"))
        self.list = QListWidget()
        self.list.currentRowChanged.connect(lambda _i: self._show_single())
        self.list.itemClicked.connect(lambda _i: self.tabs.setCurrentIndex(0))
        ll.addWidget(self.list, 1)
        self.b_del = button("Supprimer la mesure choisie", self.delete)
        ll.addWidget(self.b_del)
        split.addWidget(left)
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(6, 0, 0, 0)
        cmp_row = QHBoxLayout()
        cmp_row.addWidget(QLabel("Comparer"))
        self.new, self.ref = QComboBox(), QComboBox()
        cmp_row.addWidget(self.new, 1)
        cmp_row.addWidget(QLabel("à la référence"))
        cmp_row.addWidget(self.ref, 1)
        rl.addLayout(cmp_row)
        self.tabs = QTabWidget()
        self.v_one, self.v_cmp, self.v_hist = QTextBrowser(), QTextBrowser(), QTextBrowser()
        self.v_raw = QPlainTextEdit()
        self.v_raw.setReadOnly(True)
        self.v_raw.setLineWrapMode(QPlainTextEdit.NoWrap)
        for w, title in ((self.v_one, "Mesure"), (self.v_cmp, "Comparaison"), (self.v_hist, "Cartes et suivi"),
                         (self.v_raw, "Toutes les données")):
            self.tabs.addTab(w, title)
        rl.addWidget(self.tabs, 1)
        split.addWidget(right)
        split.setSizes([270, 800])
        split.setChildrenCollapsible(False)
        lay.addWidget(split, 1)
        foot = QHBoxLayout()
        foot.addWidget(button("📦 Tout réunir dans un zip à envoyer", self.export))
        foot.addStretch(1)
        foot.addWidget(button("Aide", lambda: parent.open_help("essais_installation") if parent is not None else None))
        self.b_close = button("Fermer", self.close)
        foot.addWidget(self.b_close)
        lay.addLayout(foot)
        for c in (self.new, self.ref):
            c.activated.connect(lambda _i: self._show_pair())
        self.tabs.currentChanged.connect(lambda _i: self._show_pair())
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.waiter = QTimer(self)
        self.waiter.timeout.connect(self._try)
        self.reload()

    # ------------------------------------------------------------------ actions
    def say(self, text, bad=False):
        self.status.setText(text)
        self.status.setStyleSheet(f"color:{'#fca5a5' if bad else '#4ade80'};")

    def declare(self):
        try:
            lab = self.station.set_installation(self.label.currentText(), parse_since(self.since.text()))
        except ValueError as exc:
            self.say(f"Montage non noté : {exc}.", True)
            return False
        when = self.since.text().strip()
        self.since.clear()
        self.reload(pick=lab)
        self.say(f"Montage noté : {lab}" + (f", en place depuis {when} UTC." if when else "."))
        return True

    def measure(self):
        if self.test is not None and self.test.running:
            self.test.cancelled = True
            self.say("Arrêt demandé…")
            return
        if self.waiter.isActive():
            self._stop_waiting()
            self.say("Attente annulée.")
            return
        if self.declare():
            self._launch()

    def wait(self):
        """Attend un créneau libre (fin de carte, 3 min avant la suivante) et lance la mesure ; fenêtre à garder ouverte."""
        self.choice.hide()
        self.b_go.setText("■ Annuler l'attente")
        self.waiter.start(3000)
        self._try()

    def _stop_waiting(self):
        self.waiter.stop()
        self.b_go.setText(f"▶ Mesurer ({it.InstallTest.DURATION})")

    def _try(self):
        why = self.station.new_install_test("").blocked()
        if why:
            self.say(f"En attente d'un créneau ({why.split(' ;')[0]}). Gardez cette fenêtre ouverte.")
        else:
            self._stop_waiting()
            self._launch()

    def _launch(self, force=False):
        self.choice.hide()
        self.test = self.station.new_install_test(self.station.install_label())
        if not self.test.start(force):
            self.say(self.test.message, True)
            r = self.station.radio
            if r.port_open and r.handshake_ok:
                self.b_force.setVisible(self.test.blocked(True) == "")  # jamais une carte déjà en cours
                self.choice.show()
            return
        self.b_go.setText("■ Arrêter")
        self.b_set.setEnabled(False)
        self.bar.show()
        self.timer.start(300)

    def _tick(self):
        t = self.test
        self.bar.setValue(int(100 * t.progress))
        self.say(t.message, bad=not t.running and t.result is None)
        if not t.running:
            self.timer.stop()
            self.bar.hide()
            self.b_set.setEnabled(True)
            self.b_go.setText(f"▶ Mesurer ({t.DURATION})")
            if t.result is not None:  # l'enregistrement passe par la file de l'interface : juste après
                QTimer.singleShot(400, lambda: (self.reload(), self.tabs.setCurrentIndex(1 if self.ref.currentText() else 0)))

    def delete(self):
        it_ = self.list.currentItem()
        if it_ is None:
            return
        if self.station.ask_yes_no("Supprimer la mesure", f"Supprimer définitivement la mesure « {it_.text()} » ?"):
            self.station.drop_install_measure(it_.data(Qt.UserRole))
            self.reload()

    def export(self):
        try:
            path = self.station.export_install_zip()
        except OSError as exc:
            self.say(f"Zip non créé : {exc}", True)
            return
        self.say(f"Zip créé : {path}")
        self.station.open_path(path.parent)

    # ------------------------------------------------------------------ affichage
    def reload(self, pick=None):
        st = self.station
        labels = st.install_labels()
        typed = pick or st.install_label() or self.label.currentText()
        self.label.clear()
        self.label.addItems(labels)
        self.label.setEditText(typed)
        ms = st.install_data()["mesures"]
        self.list.blockSignals(True)
        self.list.clear()
        for m in reversed(ms):
            i = QListWidgetItem(f"{m['t'][8:10]}/{m['t'][5:7]} {m['t'][11:16]}  {m['label']}")
            i.setData(Qt.UserRole, m["t"])
            i.setToolTip(m["label"])
            self.list.addItem(i)
        self.list.setCurrentRow(0 if ms else -1)
        self.list.blockSignals(False)
        self.b_del.setEnabled(bool(ms))
        measured = list(dict.fromkeys(m["label"] for m in reversed(ms)))
        order = measured + [x for x in labels if x not in measured]
        for c, k in ((self.new, 0), (self.ref, 1)):
            c.clear()
            c.addItems(order)
            c.setCurrentIndex(k if len(order) > k else -1)
        self._show_single()
        self._show_pair()

    def _show_single(self):
        i = self.list.currentItem()
        m = next((m for m in self.station.install_data()["mesures"] if i is not None and m["t"] == i.data(Qt.UserRole)), None)
        self.v_one.setHtml(single_html(m) if m else "<p style='font-size:11pt'>Aucune mesure pour l'instant.</p><p>Donnez un nom au "
                           "montage en place, puis « Mesurer ».</p>")

    def _show_pair(self):
        ref, new, tab = self.ref.currentText(), self.new.currentText(), self.tabs.currentIndex()
        if tab == 1:
            c = self.station.install_compare(ref, new) if ref and new and ref != new else None
            self.v_cmp.setHtml(compare_html(c, ref, new))
        elif tab == 2:
            log, cuts = self.station.install_log()
            self.v_hist.setHtml(history_html(self.station.install_charts(), log, self.station.install_labels(), ref, new, cuts))
        elif tab == 3:
            self.v_raw.setPlainText(self.station.install_raw_text())

    def closeEvent(self, e):
        self._stop_waiting()
        if self.test is not None and self.test.running:
            self.test.cancelled = True  # les réglages du poste sont remis par la mesure elle-même
        super().closeEvent(e)
