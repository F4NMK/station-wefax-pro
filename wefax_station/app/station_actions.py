"""Actions de l'opérateur, sans interface (2.17.0) : communes à la version Tkinter et à la version Qt.

* tableau des stations (dernière mesure de chaque fréquence), choix manuel d'une station, mesure rapide,
  main rendue à l'automatique, mode de réception, plan de réception ;
* bilan « qualité des cartes par fréquence et par heure » ;
* export de la carte affichée, carte Internet du DWD (consultation), recalage automatique (marge et
  inclinaison), copie corrigée à la main (marge, inclinaison, rotation) ;
* ouverture d'un fichier ou d'un dossier par l'application du système ;
* état de la station pour la fenêtre « Diagnostics ».

Les questions et messages passent par les services de l'interface (ask_yes_no, notify_*) : INTERFACE.md, §2.
"""

from wefax_station.core.errors import note_swallowed
import io
import os
import subprocess
import sys
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
from PIL import Image

from wefax_station.core.stations import RTTY_WEATHER_STATIONS, WEFAX_STATIONS
from wefax_station.hybrid.scheduler import CATEGORIES, PROGRAM_LABEL, PROGRAM_STATIONS, RttyItem
from wefax_station.storage.atomic import atomic_json, atomic_png
from wefax_station.version import SOFTWARE_VERSION

RECEPTION_MODES = (
    ("HYBRIDE", "Cartes + bulletins planifiés (recommandé)"),
    ("WEFAX", "Cartes WEFAX seulement"),
    ("BULLETINS", "Bulletins RTTY / NAVTEX seulement"),
    ("MANUEL", "Manuel (aucune bascule automatique)"),
)
QSY_POLICIES = ("Jamais", "Confirmation", "Automatique")

# cartes du site du DWD (consultation, jamais mêlées aux réceptions radio)
from wefax_station.core.web_charts import WEB_WEATHER_CHARTS  # noqa: E402


def program_of(sid):
    for p, ids in PROGRAM_STATIONS.items():
        if sid in ids:
            return PROGRAM_LABEL[p]
    return ""


class StationActionsMixin:
    # ------------------------------------------------------------- tableau des stations
    def station_rows(self):
        """[(mode, station, programme, mesure ou None)] : WEFAX puis RTTY puis NAVTEX, meilleure qualité d'abord."""
        arb = getattr(self, "hybrid_arbiter", None)
        prop = arb.prop if arb is not None else None
        rows = [("WEFAX", st, st.get("period", "")) for st in WEFAX_STATIONS]
        for st in RTTY_WEATHER_STATIONS:
            mode = "NAVTEX" if "NAVTEX" in st.get("protocol", "") else "RTTY"
            rows.append((mode, st, program_of(st["id"]) or st.get("period", "")))
        out = [(mode, st, prog, prop.get(st["id"]) if prop is not None else None) for mode, st, prog in rows]
        order = {"WEFAX": 0, "RTTY": 1, "NAVTEX": 2}
        out.sort(key=lambda r: (order[r[0]], -(r[3].quality if r[3] else -1)))
        return out

    def station_table(self):
        """Lignes prêtes à afficher : dict(mode, id, station, freq, prog, qual, state, age, spec, tag, current)."""
        cur = float(getattr(self.radio, "actual_freq_khz", 0.0))
        now = time.time()
        out = []
        adv = self.propagation_advisor() if hasattr(self, "propagation_advisor") else None
        for mode, st, prog, e in self.station_rows():
            if e is None:
                qual, state, age, tag = "—", "jamais mesurée", "—", "none"
            else:
                qual = f"{e.quality} %"
                state = ("✓ émission reconnue · " if e.active else "") + (e.detail or "")
                mins = int((now - e.measured) // 60)
                age = (f"il y a {mins} min" if mins < 120 else f"il y a {mins // 60} h") + f" ({e.source})"
                tag = "good" if e.quality >= 70 and e.active else ("mid" if e.quality >= 40 else "bad")
            out.append(
                dict(
                    mode=mode, id=st["id"], station=st["station"], freq=f"{st['freq']:.1f}", prog=prog,
                    qual=qual, state=state, age=age, tag=tag, current=abs(cur - st["freq"]) < 0.8,
                    spec=self.spectral_cell(st["id"]) if hasattr(self, "spectral_cell") else "—",
                    forecast=self.forecast_cell(adv, st),
                )
            )
        return out

    @staticmethod
    def forecast_cell(adv, st):
        """2.26.0 — colonne « Prévision » : état prévu du trajet maintenant (modèle + ionosondes)."""
        if adv is None:
            return "—"
        try:
            fc = adv.forecast(st)
        except Exception:
            return "—"
        if fc is None:
            return "onde de sol" if float(st.get("freq", 0)) < 1600 else ("position ?" if adv.qth is None else "—")
        icon = "🟢" if fc["verdict"] == "ouverte" else ("🔴" if fc["p_open"] < 0.2 else "🟠")
        return f"{icon} {fc['verdict']} · MUF {fc['muf']:.1f} MHz · abs. {fc['absorption_db']:.0f} dB"

    def tune_station(self, sid):
        """Choix de l'opérateur : le poste passe sur la station sans nouveau scan. Vrai si le choix est appliqué."""
        arb = getattr(self, "hybrid_arbiter", None)
        if arb is None or self.carrier_scan_active or self.connection_busy:
            return False
        if not self.radio.handshake_ok:
            self.notify_warning("Accorder", "La radio n'est pas connectée.")
            return False
        wf = next((s for s in WEFAX_STATIONS if s["id"] == sid), None)
        if wf is not None:
            if self.rx_current_line > 25 and not self.waiting_after_stop:
                if not self.ask_yes_no("Carte en cours", "Une carte est en cours : l'archiver et changer de fréquence ?"):
                    return False
                self._finalize_completed_wefax_chart("QSY opérateur")
                self._reset_blank_rx_sheet()  # 2.31.2 — la carte de la nouvelle fréquence part d'une feuille neuve
            arb.wefax_return_freq_khz, arb.wefax_return_station = float(wf["freq"]), wf["id"]
            if hasattr(arb, "set_manual_hold"):  # 2.11.0 — gardé jusqu'à la fin de la carte suivante
                arb.set_manual_hold(wf["id"])
            if arb.active_pipeline == "RTTY":
                arb.end_rtty_and_return(f"Choix opérateur : {wf['id']} ({wf['freq']:.1f} kHz)")
            else:
                self.radio.set_wefax_frequency(wf["freq"], self.apply_usb_offset.get())
                self._sync_ui_from_hardware()
                self.log_event(f"📻 Choix opérateur : {wf['id']} ({wf['freq']:.1f} kHz), sans nouveau scan.")
            self.show_auto_button()
            self.refresh_propagation_views()
            return True
        st = next((s for s in RTTY_WEATHER_STATIONS if s["id"] == sid), None)
        if st is None:
            return False
        now = datetime.now(timezone.utc)
        # créneau « opérateur » de 15 min : les règles de fin de bulletin s'appliquent ensuite normalement
        arb.current_item = RttyItem(now, now + timedelta(minutes=15), "OPERATEUR", "OPERATEUR", "choix opérateur")
        arb._reset_rtty_tracking()
        arb.switch_to_rtty_pipeline(st, reason=f"Choix opérateur depuis les résultats de scan : {sid}")
        self.refresh_bulletins_view(stations_changed=True)
        self.refresh_propagation_views()
        return True

    def measure_stations(self, ids):
        """Mesure rapide des seules stations choisies (veille). Vrai si la mesure est lancée."""
        arb = getattr(self, "hybrid_arbiter", None)
        ids = list(ids)
        if arb is None or not ids:
            self.notify_info("Mesurer", "Sélectionnez une ou plusieurs stations.")
            return False
        if self.rx_current_line > 25 and not self.waiting_after_stop:
            if not self.ask_yes_no("Carte en cours", "Une carte est en cours : la mesure va l'interrompre. Continuer ?"):
                return False
            self._finalize_completed_wefax_chart("Mesure opérateur")
            self._reset_blank_rx_sheet()
        if not self.radio.handshake_ok or not self.audio_live_connected:
            self.notify_warning("Mesurer", "Radio et audio nécessaires.")
            return False
        arb.run_veille(ids, reason="Mesure demandée par l'opérateur", max_stations=8)
        return True

    def release_manual_hold(self):
        arb = getattr(self, "hybrid_arbiter", None)
        if arb is not None and hasattr(arb, "release_manual_hold"):
            arb.release_manual_hold()
        self.show_auto_button()

    def set_reception_mode(self, mode):
        arb = getattr(self, "hybrid_arbiter", None)
        if arb is not None:
            arb.set_requested_mode(mode, True)
            self.show_auto_button()

    def reception_mode(self):
        arb = getattr(self, "hybrid_arbiter", None)
        return arb.requested_mode if arb is not None else "MANUEL"

    def start_rtty_scan(self):
        arb = getattr(self, "hybrid_arbiter", None)
        if arb is not None:
            arb.trigger_rtty_frequency_scan(family_filter="DWD_RTTY")

    def history_quality_text(self):
        """2.15.3 — texte du bilan : note de chaque fréquence WEFAX par tranche de 2 h UTC (historique)."""
        arb = getattr(self, "hybrid_arbiter", None)
        if arb is None:
            return "Plan de réception indisponible."
        h = arb.reception_history()
        L = [
            "Qualité de VOS cartes (% de pixels fiables, moyenne des 45 derniers jours, les plus récentes",
            "comptant davantage). « · » : aucune carte ; « (n) » : trop peu de cartes pour une note.",
            "L'automatisme choisit la fréquence la mieux notée à l'heure de la carte quand l'écart dépasse",
            "8 points ; sinon les règles générales (jour / nuit) et les mesures de propagation décident.",
            "",
        ]
        fams = []
        for st in WEFAX_STATIONS:
            if st.get("family") and st["family"] not in fams:
                fams.append(st["family"])
        shown = 0
        for fam in fams:
            ids = [st["id"] for st in WEFAX_STATIONS if st.get("family") == fam]
            if not any(r[0] in ids for r in h.records):
                continue
            shown += 1
            L.append(f"== {fam} : " + ", ".join(f"{st['id']} {st['freq']:g} kHz" for st in WEFAX_STATIONS if st["id"] in ids))
            L += h.table(ids)
            L.append("")
        if not shown:
            L.append("Aucune carte archivée pour l'instant : le bilan se remplit au fil des réceptions.")
        return "\n".join(L)

    # ------------------------------------------------------------- plan de réception
    def reception_plan(self):
        arb = getattr(self, "hybrid_arbiter", None)
        return (
            arb.plan if arb is not None
            else {"categories": [], "programs": [1], "rtty_enabled": True, "veille_enabled": True}
        )

    def text_station_states(self):
        """[(clé, nom, activée, état lisible)] des stations texte (NAVTEX / RTTY)."""
        from wefax_station.hybrid.text_station_health import STATION_NAMES

        arb = getattr(self, "hybrid_arbiter", None)
        health = getattr(arb, "text_health", None) if arb is not None else None
        if health is None:
            return []
        return [(k, n, health.is_enabled(k), health.status_text(k)) for k, n in STATION_NAMES.items()]

    def reactivate_text_station(self, key):
        arb = getattr(self, "hybrid_arbiter", None)
        health = getattr(arb, "text_health", None)
        if health is None:
            return
        health.reset(key)
        self.log_event(f"✅ [STATIONS TEXTE] {key} réactivée par l'opérateur (compteur remis à zéro).")

    def next_planned_text(self):
        arb = getattr(self, "hybrid_arbiter", None)
        if arb is None:
            return ""
        items = arb.scheduler.next_items(datetime.now(timezone.utc), n=8)
        return "\n".join(it.describe() for it in items) or "Aucun bulletin d'intérêt dans les 4 h."

    def save_reception_plan(self, values, stations=None):
        """values : categories, programs, rtty_enabled, veille_enabled, athens_enabled, spectral_watch,
        lat, lon, locator, radius_km (textes ou nombres) ; stations : {clé: activée}. Vrai si enregistré.

        2.22.1 — position facultative : laissée vide, elle reste « non renseignée » (aucune position par défaut).
        Le locator, s'il est rempli, l'emporte sur latitude / longitude."""
        from wefax_station.weather.position import maidenhead, parse_position

        arb = getattr(self, "hybrid_arbiter", None)
        if arb is None:
            return False
        try:
            pos = parse_position(str(values.get("lat", "")), str(values.get("lon", "")), str(values.get("locator", "")))
        except ValueError as exc:
            self.notify_warning("Position de la station", str(exc))
            return False
        try:
            radius = float(str(values.get("radius_km", "") or arb.plan.get("radius_km", 500)).replace(",", "."))
        except ValueError:
            self.notify_warning("Position de la station", "Le rayon de la zone à couvrir doit être un nombre (km).")
            return False
        health = getattr(arb, "text_health", None)
        if health is not None:
            for key, on in (stations or {}).items():
                if bool(on) != health.is_enabled(key):
                    health.set_enabled(key, bool(on))
                    self.log_event(f"🗓️ [STATIONS TEXTE] {key} {'activée' if on else 'désactivée'} par l'opérateur.")
        sectors = None  # 2.29.0 — secteur délimité (weather/sectors.py) : liste, ou fonction qui la lit
        if "secteurs_saisie" in values or "secteurs" in values:
            try:
                raw = values.get("secteurs_saisie", values.get("secteurs"))
                sectors = list(raw() if callable(raw) else (raw or []))
                margin = int(float(str(values.get("marge_km", "") or arb.plan.get("marge_km", 50)).replace(",", ".")))
            except ValueError as exc:
                self.notify_warning("Secteur à couvrir", str(exc))
                return False
        progs = [p for p in (1, 2) if p in values.get("programs", ())] or [1]
        upd = {
            "categories": [k for k in CATEGORIES if k in values.get("categories", ())],
            "programs": progs,
            "rtty_enabled": bool(values.get("rtty_enabled", True)),
            "veille_enabled": bool(values.get("veille_enabled", True)),
            "athens_enabled": bool(values.get("athens_enabled", True)),
            "spectral_watch": bool(values.get("spectral_watch", True)),
            "radius_km": max(50, min(3000, int(radius))),
        }
        if sectors is not None:
            upd.update({"secteurs": sectors, "marge_km": max(0, min(500, margin))})
            if sectors != (arb.plan.get("secteurs") or []):
                from wefax_station.weather.sectors import build_sector

                s = build_sector(sectors)
                self.log_event(f"📍 Secteur à couvrir : {s.label(upd['marge_km'])}." if s is not None
                               else "📍 Secteur à couvrir : cercle autour de la position.")
        if pos is not None:
            loc = str(values.get("locator", "")).strip().upper()
            upd.update({"qth": [pos[0], pos[1]], "qth_set": True, "locator": loc or maidenhead(*pos)})
        else:
            upd.update({"qth_set": False, "locator": ""})  # champs vides : position non renseignée
        was = (bool(arb.plan.get("qth_set")), tuple(arb.plan.get("qth", ())), arb.plan.get("radius_km"))
        arb.save_plan(upd)
        now = (bool(arb.plan.get("qth_set")), tuple(arb.plan.get("qth", ())), arb.plan.get("radius_km"))
        if now != was:
            self.log_event(
                f"📍 Position de la station : {arb.plan['qth'][0]:.2f} / {arb.plan['qth'][1]:.2f} "
                f"({arb.plan.get('locator', '')}), zone à couvrir {arb.plan['radius_km']} km."
                if now[0] else "📍 Position de la station retirée : prévisions « chez vous » suspendues."
            )
            self._position_changed()
        return True

    def save_station_position(self, locator="", lat="", lon=""):
        """2.24.0 — position seule (accueil du premier lancement) : locator ou latitude / longitude ; le reste du
        plan de réception est gardé. Renvoie (vrai/faux, message)."""
        from wefax_station.weather.position import maidenhead, parse_position

        arb = getattr(self, "hybrid_arbiter", None)
        if arb is None:
            return False, "plan de réception indisponible"
        try:
            pos = parse_position(str(lat), str(lon), str(locator))
        except ValueError as exc:
            return False, str(exc)
        if pos is None:
            return False, "aucune position saisie"
        loc = str(locator).strip().upper() or maidenhead(*pos)
        arb.save_plan({"qth": [pos[0], pos[1]], "qth_set": True, "locator": loc})
        self.log_event(f"📍 Position de la station : {pos[0]:.2f} / {pos[1]:.2f} ({loc}), zone à couvrir "
                       f"{arb.plan.get('radius_km', 500)} km.")
        self._position_changed()
        return True, f"{pos[0]:.2f} / {pos[1]:.2f} ({loc})"

    def setup_missing(self):
        """2.24.0 — réglages de base manquants : [« indicatif », « position »] (liste vide si tout est réglé)."""
        out = []
        if not self.operator_callsign_var.get().strip():
            out.append("indicatif")
        arb = getattr(self, "hybrid_arbiter", None)
        if arb is not None and not arb.position_known():
            out.append("position")
        return out

    def _position_changed(self):
        """Position modifiée : frise et aperçu du secteur recalculés tout de suite."""
        try:
            self.show_option_states()
        except Exception as _exc:
            note_swallowed("app.station_actions:350", _exc)
        try:
            self.refresh_sector_outlook(force=True)
        except Exception as _exc:
            note_swallowed("app.station_actions:354", _exc)

    # ------------------------------------------------------------- fichiers
    def open_path(self, path):
        """Ouvre un fichier ou un dossier avec l'application du système. Vrai si la demande est partie."""
        try:
            if sys.platform == "win32":
                os.startfile(str(path))  # noqa: S606 — ouverture par l'application associée
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path)])
            return True
        except Exception as exc:
            self.notify_error("Ouverture", str(exc))
            return False

    # ------------------------------------------------------------------ essai A/B du réducteur de bruit (2.29.0)
    NR_PHASE_S = 20
    NR_PHASES = 6

    def nr_ab_test(self):
        """Essai du réducteur de bruit (NR) du poste : 6 périodes de 20 s, NR arrêté puis en marche, SNR mesuré
        par le démodulateur à chaque période. Seulement entre deux cartes ; interrompu par un START. Le NR est
        remis à l'arrêt à la fin (réglage du profil WEFAX).

        2.47.0 — l'essai ne recommande plus jamais le NR. Le 28/12/2026 il a dit à F4NMK « améliore nettement, à essayer »
        pour +2,1 dB : c'était faux deux fois. Il mesure une porteuse fixe, le son qu'un NR nettoie le mieux, alors qu'une
        carte change de fréquence à chaque trait ; et 2 dB sont dans les variations du fading. Au banc, un réducteur de
        bruit par soustraction spectrale abîme la carte à tous les niveaux (détails retrouvés 0,951 → 0,903 à 4 dB,
        0,968 → 0,936 à 8 dB, 0,964 → 0,944 à 12 dB). L'essai sert à voir si le NR du poste dégrade déjà la porteuse."""
        from wefax_station.core import self_update

        r = self.radio
        if not (r.port_open and r.handshake_ok):
            self.notify_warning("Essai du réducteur de bruit", "Poste non relié (liaison CAT).")
            return False
        ok, why = self_update.can_update_now(self)
        if not ok:
            self.notify_warning("Essai du réducteur de bruit", f"Essai impossible maintenant : {why}. À refaire entre "
                                "deux cartes, sur la porteuse de la station.")
            return False
        self._nr_test = {"phase": 0, "samples": {False: [], True: []}, "by_phase": {}, "freq": float(r.actual_freq_khz)}
        self.log_event(f"🔬 Essai A/B du réducteur de bruit sur {r.actual_freq_khz:.1f} kHz : 6 × {self.NR_PHASE_S} s, "
                       "NR arrêté puis en marche.")
        self._nr_phase()
        return True

    def _nr_phase(self):
        t = getattr(self, "_nr_test", None)
        if t is None:
            return
        if t["phase"] >= self.NR_PHASES or abs(float(self.radio.actual_freq_khz) - t["freq"]) > 0.5 \
                or int(getattr(self, "rx_current_line", 0) or 0) >= 10:
            self._nr_done(interrupted=t["phase"] < self.NR_PHASES)
            return
        on = bool(t["phase"] % 2)
        self.radio.set_noise_reduction(on)
        t["phase"] += 1
        t["t_end"] = time.monotonic() + self.NR_PHASE_S
        self.call_later(3000, lambda on=on: self._nr_sample(on))  # 3 s de mise en place

    def _nr_sample(self, on):
        t = getattr(self, "_nr_test", None)
        if t is None:
            return
        try:
            v = float(getattr(self.dsp.stream, "snr_env_db", 0.0) or 0.0)
            t["samples"][on].append(v)
            t["by_phase"].setdefault(t["phase"], []).append(v)
        except Exception as _exc:
            note_swallowed("app.station_actions:417", _exc)
        if time.monotonic() < t["t_end"]:
            self.call_later(1000, lambda: self._nr_sample(on))
        else:
            self._nr_phase()

    def _nr_done(self, interrupted=False):
        t = self.__dict__.pop("_nr_test", None)
        self.radio.set_noise_reduction(False)
        if t is None:
            return
        off, on = t["samples"][False], t["samples"][True]
        if interrupted or len(off) < 5 or len(on) < 5:
            self.log_event("🔬 Essai du réducteur de bruit interrompu (carte commencée ou fréquence changée) : NR remis "
                           "à l'arrêt.")
            return
        m_off, m_on = float(np.median(off)), float(np.median(on))
        d = m_on - m_off
        ph = {k: float(np.median(v)) for k, v in t["by_phase"].items() if v}  # 1, 3, 5 : arrêté ; 2, 4, 6 : en marche
        gaps = [ph[k] - 0.5 * (ph[k - 1] + ph.get(k + 1, ph[k - 1])) for k in (2, 4, 6) if k in ph and k - 1 in ph]
        worse = len(gaps) == 3 and max(gaps) <= -1.0
        verdict = ("le NR dégrade déjà la porteuse, trois fois sur trois : le laisser à l'arrêt" if worse else
                   "le laisser à l'arrêt : un gain sur la porteuse ne dit rien d'une carte")
        spread = " / ".join(f"{g:+.1f}" for g in gaps)
        msg = (f"🔬 Réducteur de bruit sur {t['freq']:.1f} kHz : SNR médian {m_off:.1f} dB à l'arrêt, {m_on:.1f} dB en "
               f"marche ({d:+.1f} dB ; période par période : {spread}) — {verdict}. NR remis à l'arrêt.")
        self.log_event(msg)
        self.notify_info("Essai du réducteur de bruit", msg[2:] + "\n\nPourquoi ne pas le garder même s'il "
                         "« gagne » quelques dB ? La porteuse est un son fixe, ce qu'un réducteur de bruit nettoie le mieux. "
                         "Une carte change de note à chaque trait : le NR les prend en partie pour du bruit. Essayé par "
                         "calcul sur une vraie carte, un réducteur de bruit l'abîme à tous les niveaux de signal. Et quelques "
                         "dB d'écart peuvent venir du seul fading.")

    # ------------------------------------------------------------------ mise à jour différée (2.28.0)
    UPDATE_POLL_MS = 5000
    UPDATE_LAUNCH_S = 120.0  # 2.55.0 — juste après le lancement, rien n'est encore en cours : une mise à jour ne coûte rien
    UPDATE_LAUNCH_MARGIN_MIN = 1.5
    UPDATE_WATCH_MS = 30 * 60 * 1000  # 2.32.4 — GitHub interrogé toutes les 30 min (lecture seule : git fetch ; 3 h avant)

    def _update_watch_loop(self):
        """2.31.2 — voyant « mise à jour disponible » : GitHub est interrogé dans un fil, sans rien installer."""
        from wefax_station.core import self_update

        if getattr(self, "closing", False):
            return
        try:
            ok, _why = self_update.availability()
            if ok and not os.environ.get("WEFAX_NO_UPDATE_WATCH"):
                def worker():
                    res = self_update.check()
                    self.run_on_ui_thread(lambda r=res: self._update_watch_result(r))

                threading.Thread(target=worker, daemon=True, name="maj-veille").start()
        except Exception as exc:
            note_swallowed("app.station_actions:update_watch", exc)
        self.call_later(self.UPDATE_WATCH_MS, self._update_watch_loop)

    def _update_watch_result(self, res):
        if not res.get("ok"):
            return  # hors ligne : le voyant garde son dernier état
        n = int(res.get("behind") or 0)
        prev = getattr(self, "update_available", None)
        self.update_available = {"behind": n, "subjects": list(res.get("subjects") or [])[:6]} if n else None
        if n and (not prev or prev.get("behind") != n):
            first = (res.get("subjects") or [""])[0]
            self.log_event(f"⬆️ Mise à jour disponible sur GitHub : {n} modification(s)"
                           + (f" (dernière : {first[:90]})" if first else "")
                           + ". Voyant « Mise à jour » ou Aide › Mettre à jour le logiciel.")
        try:
            self.show_update_indicator(self.update_available)
        except Exception as exc:
            note_swallowed("app.station_actions:update_indicator", exc)
        # 2.32.4 — mise à jour automatique (option, demande de F4NMK du 19/12 : « la nuit je dors ») : la nouvelle
        # version est programmée sans question, puis faite comme d'habitude entre deux cartes / bulletins
        if n and self.auto_update_enabled() and not getattr(self, "_update_pending", False):
            local = res.get("local_changes") or []
            if local:
                if not getattr(self, "_auto_update_local_logged", False):
                    self._auto_update_local_logged = True
                    self.log_event(f"⬆️ Mise à jour automatique impossible : {len(local)} fichier(s) du programme modifié(s) "
                                   "sur ce PC ; mise à jour à faire à la main.")
                return
            self._update_pending = True
            self._update_wait_logged = ""
            self.log_event(f"⬇️ Mise à jour automatique programmée ({n} modification(s)) : elle sera faite entre deux "
                           "cartes ou bulletins, quand vous serez devant le PC.")
            self.call_later(1000, self._software_update_poll)

    def auto_update_enabled(self):
        try:
            return bool(self.update_prefs().get("auto", False))
        except Exception:
            return False

    def update_prefs(self):
        import json

        p = Path(self.portable_ws.root_dir) / "configuration" / "mise_a_jour.json"
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def set_auto_update(self, on):
        """2.32.4 — Aide › « Mise à jour automatique » (configuration/mise_a_jour.json)."""
        from wefax_station.storage.atomic import atomic_json

        p = Path(self.portable_ws.root_dir) / "configuration" / "mise_a_jour.json"
        prefs = self.update_prefs()
        prefs["auto"] = bool(on)
        atomic_json(p, prefs)
        self.log_event("⬆️ Mise à jour automatique " + ("activée : chaque nouvelle version publiée sur GitHub sera "
                       "installée entre deux cartes, puis la station redémarrera seule." if on else "désactivée."))
        if on and getattr(self, "update_available", None):
            self._update_watch_result({"ok": True, "behind": self.update_available["behind"],
                                       "subjects": self.update_available.get("subjects", []), "local_changes": []})

    def software_update_check(self):
        """Menu Aide › Mettre à jour le logiciel : interroge GitHub dans un fil, puis propose la mise à jour."""
        from wefax_station.core import self_update

        ok, why = self_update.availability()
        if not ok:
            if why == self_update.GIT_HOWTO:  # 2.30.2 — dire où et comment obtenir Git
                if self.ask_yes_no("Mise à jour du logiciel — Git manquant",
                                   why + "\n\nEn attendant, la mise à jour reste possible à la main : "
                                   "« git pull origin main » dans le dossier du programme, entre deux cartes.\n\n"
                                   "Ouvrir la page de téléchargement de Git for Windows ?"):
                    import webbrowser

                    webbrowser.open(self_update.GIT_DOWNLOAD_URL)
                    self.log_event(f"⬇️ Page de téléchargement de Git ouverte : {self_update.GIT_DOWNLOAD_URL}")
                return
            self.notify_info("Mise à jour du logiciel", f"Mise à jour intégrée indisponible : {why}.")
            return
        if getattr(self, "_update_pending", False):
            # 2.55.0 — F4NMK, 02/01/2027 : mise à jour bloquée de 23:33 à 11:22 UTC, rien ne permettait de la forcer
            why = self._update_wait_reason() or "elle part dans quelques secondes"
            if self.ask_update_when("Mise à jour du logiciel", f"Mise à jour déjà programmée. Elle attend : {why}.\n\n"
                                    + self._update_force_cost(), pending=True) == "maintenant":
                self.software_update_force()
            return
        self.show_status("Mise à jour : interrogation de GitHub…")

        def worker():
            res = self_update.check()
            self.run_on_ui_thread(lambda r=res: self._software_update_checked(r))

        threading.Thread(target=worker, daemon=True, name="maj-verif").start()

    def _software_update_checked(self, res):
        if res.get("ok"):
            self._update_watch_result(res)  # 2.31.2 — le voyant suit aussi la vérification demandée
        if not res.get("ok"):
            self.notify_warning("Mise à jour du logiciel", f"Vérification impossible : {res.get('error')}")
            return
        if not res.get("behind"):
            self.notify_info("Mise à jour du logiciel", f"Le logiciel est à jour (version {SOFTWARE_VERSION}).")
            return
        changes = "\n".join("• " + s for s in res.get("subjects", [])[:6])
        local = res.get("local_changes") or []
        warn = (f"\n\nAttention : {len(local)} fichier(s) du programme modifié(s) sur ce PC ({', '.join(local[:3])}"
                f"{'…' if len(local) > 3 else ''}) : la mise à jour sera refusée tant qu'ils le restent." if local else "")
        when = self.ask_update_when(
            "Mise à jour du logiciel",
            f"{res['behind']} modification(s) disponible(s) sur GitHub :\n{changes}{warn}\n\n"
            "Entre deux cartes : elle attend que rien ne soit en cours (carte, bulletin, session Winlink).\n"
            "Maintenant : " + self._update_force_cost() + "\n\nDans les deux cas la station redémarre seule.",
        )
        if when == "maintenant":
            self.software_update_force()
            return
        if when != "entre deux cartes" or getattr(self, "_update_pending", False):
            return
        self._update_pending = True
        self._update_wait_logged = ""
        self.log_event(f"⬇️ Mise à jour programmée ({res['behind']} modification(s)) : elle sera faite à la fin de "
                       "la carte ou du bulletin en cours, sans rien couper.")
        self.call_later(1000, self._software_update_poll)

    def _update_wait_reason(self):
        """Ce qui empêche la mise à jour à cet instant, ou ""."""
        from wefax_station.core import self_update

        up = time.monotonic() - self.__dict__.setdefault("_update_t0", time.monotonic())
        ok, why = self_update.can_update_now(self, self.UPDATE_LAUNCH_MARGIN_MIN if up < self.UPDATE_LAUNCH_S else None)
        if not ok:
            return why
        # 2.45.0 — 28/12 : relancée session verrouillée, la station n'a reçu que du silence, 3 h la nuit et 5 h l'après-midi.
        # Vaut aussi pour une mise à jour demandée au menu : celle de 09:34 n'a pu se faire qu'à 11:01, opérateur parti
        from wefax_station.app.post_mortem import operator_present

        if operator_present() is False:
            return "personne devant le PC : relancée session verrouillée, la station serait sans son"
        return ""

    def _update_force_cost(self):
        """Ce qu'une mise à jour immédiate interrompt, dit à l'opérateur avant son choix."""
        from wefax_station.core import self_update

        ok, why = self_update.can_update_now(self, 0)
        if ok:
            return "rien n'est en cours, une minute d'arrêt environ."
        if why.startswith("carte en cours"):
            return f"{why}, enregistrée telle quelle, incomplète ; la suite est reprise après le redémarrage."
        return f"interrompt ce qui est en cours ({why})."

    def software_update_force(self):
        """2.55.0 — mise à jour immédiate, demandée par l'opérateur : la carte en cours est enregistrée puis la station redémarre."""
        if getattr(self, "_update_running", False):
            return
        self.log_event("⬇️ Mise à jour immédiate demandée par l'opérateur.")
        self._update_forced = True
        self._software_update_start()

    def _software_update_poll(self):
        if getattr(self, "closing", False) or not getattr(self, "_update_pending", False):
            return
        why = self._update_wait_reason()
        if why:
            # 2.55.0 — le motif va au journal (seulement dans la barre d'état, il était perdu au matin) ; sans les numéros, qui changent
            kind = why.split("(")[0].split(" dans ")[0].split(" il y a ")[0]
            if kind != getattr(self, "_update_wait_logged", ""):
                self._update_wait_logged = kind
                self.show_status(f"Mise à jour programmée : attente ({why})")
                self.log_event(f"⏳ Mise à jour en attente : {why}. Pour ne pas attendre : bouton « Mise à jour ».")
            self.call_later(self.UPDATE_POLL_MS, self._software_update_poll)
            return
        self._software_update_start()

    def _software_update_start(self):
        from wefax_station.core import self_update

        self._update_pending = False
        self._update_running = True
        self.show_status("Mise à jour : téléchargement depuis GitHub…")

        def worker():
            res = self_update.apply()
            self.run_on_ui_thread(lambda r=res: self._software_update_applied(r))

        threading.Thread(target=worker, daemon=True, name="maj-pull").start()

    def _software_update_applied(self, res):
        from wefax_station.core import self_update

        ok, msg = res
        forced, self._update_forced, self._update_running = getattr(self, "_update_forced", False), False, False
        if not ok:
            self.notify_warning("Mise à jour du logiciel", f"Mise à jour refusée : {msg}\nLa station continue dans la "
                                "version actuelle.")
            return
        if self_update.supervised():
            if forced and self.rx_current_line >= 10 and getattr(self, "saved_generation", -1) != getattr(self, "generation", 0):
                try:
                    self._finalize_geometry_and_save("Mise à jour demandée par l'opérateur")
                except Exception as exc:
                    self.report_loop_error("carte en cours avant mise à jour", exc)
            self.log_event("⬇️ Mise à jour appliquée : redémarrage dans la nouvelle version.")
            self.restart_for_update(self_update.UPDATE_EXIT_CODE)
        else:
            self.notify_info("Mise à jour du logiciel", "Mise à jour appliquée. Fermez puis relancez la station pour "
                             "utiliser la nouvelle version (relance automatique désactivée).")

    def restart_for_update(self, code):
        """Fermeture propre puis sortie avec `code` (le gardien relance aussitôt). Interface : voir qt/view.py."""
        quit_fn = getattr(self, "quit_with_code", None)
        if quit_fn is None:
            self.notify_info("Mise à jour du logiciel", "Mise à jour appliquée : relancez la station.")
            return
        quit_fn(code)

    def open_illustrated_guide(self):
        """2.10.0 — guide illustré autonome (docs/Guide_Station_WEFAX_PRO.html), lisible sans Internet."""
        from wefax_station.version import PROJECT_ROOT

        guide = Path(PROJECT_ROOT) / "docs" / "Guide_Station_WEFAX_PRO.html"
        if not guide.is_file():
            self.notify_warning("Guide illustré", f"Guide introuvable :\n{guide}")
            return False
        ok = self.open_path(guide)
        if ok:
            self.log_event(f"📘 Guide illustré ouvert : {guide.name}")
        return ok

    def chart_image_for_export(self):
        """Carte affichée, avec son cartouche (carte archivée telle quelle, sinon feuille en cours signée)."""
        if self.pin_completed and self.completed_rgb is not None:
            k = int(getattr(self, "consult_rotation", 0) or 0)  # 2.31.4 — exportée dans le sens affiché
            return np.ascontiguousarray(np.rot90(self.completed_rgb, k=-k)) if k % 4 else self.completed_rgb
        body = self.processed_wefax_img[: self.rx_current_line or len(self.processed_wefax_img)]
        if self.rotation_quarters:
            body = np.rot90(body, k=-self.rotation_quarters)
        return self._signed(body, datetime.now(timezone.utc), "Export manuel")

    def export_chart_png(self, path):
        try:
            atomic_png(str(path), self.chart_image_for_export())
            self.log_event("EXPORT VERIFIE : " + str(path))
            return True
        except Exception as exc:
            self.notify_error("Export", str(exc))
            return False

    def default_export_name(self):
        return "carte_" + datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S") + ".png"

    # ------------------------------------------------------------- carte Internet (consultation)
    def download_web_chart(self, title=None, on_done=None):
        """Télécharge une carte du site du DWD et l'affiche en consultation (jamais à la place d'une réception).
        on_done(ok, message) est appelé sur le fil de l'interface."""
        title = title or next(iter(WEB_WEATHER_CHARTS))
        cfg = WEB_WEATHER_CHARTS.get(title, next(iter(WEB_WEATHER_CHARTS.values())))
        planner = getattr(self, "schedule_planner", None)
        if planner is not None and getattr(planner, "network_cut_off_manual", False):
            msg = "Accès Internet coupé (Réglages) : carte Web non téléchargée."
            self.show_status(msg, "#fbbf24")
            self.log_event("🔒 " + msg)
            if on_done:
                on_done(False, msg)
            return False
        self.set_busy_state(True, "TÉLÉCHARGEMENT CARTE DWD...")
        self.log_event(f"🌐 Téléchargement Web demandé : {title}...")

        def worker():
            err, arr = "Serveur DWD injoignable", None
            for url in cfg["urls"]:
                try:
                    req = urllib.request.Request(
                        url, headers={"User-Agent": f"Mozilla/5.0 (StationWEFAXPro/{SOFTWARE_VERSION})"}
                    )
                    with urllib.request.urlopen(req, timeout=12) as resp:
                        arr = np.array(Image.open(io.BytesIO(resp.read())).convert("L"), dtype=np.uint8)
                    break
                except Exception as exc:
                    err = str(exc)

            def done():
                self.set_busy_state(False)
                if arr is not None:
                    self.show_web_chart(arr, title)
                    msg = f"✅ Carte Web DWD affichée en consultation ({arr.shape[1]}x{arr.shape[0]} px) : {title}"
                    self.show_status(msg, "#34d399")
                else:
                    msg = f"⚠️ Carte Web non téléchargée ({err}) — aucune carte affichée."
                    self.show_status(msg, "#fbbf24")
                self.log_event(msg)
                if on_done:
                    on_done(arr is not None, msg)

            self.run_on_ui_thread(done)

        threading.Thread(target=worker, daemon=True).start()
        return True

    def load_web_chart(self, img_arr, source_label):
        """État de consultation d'une carte Internet (l'affichage est fait par l'interface)."""
        gray = np.asarray(img_arr, dtype=np.uint8)
        self.completed_raw = gray.copy()
        self.completed_rgb = np.dstack([gray, gray, gray])
        self.pin_completed = True
        self.current_metadata_path = None
        name = f"Carte Internet (pas une réception radio) — {source_label}"
        self.consult_rotation = 0
        self.viewing_archived_file = name
        return name

    # ------------------------------------------------------------- géométrie
    def reprocess_chart(self, slope=None):
        """Restauration de la feuille en cours avec l'inclinaison donnée (px par ligne / 25)."""
        slope = self.slant_value() if slope is None else float(slope)
        img = self.raw_wefax_img.copy()
        h, w = img.shape
        conf = getattr(self, "rx_confidence_img", None)
        conf = conf[:h].copy() if conf is not None and conf.shape[1] == w and len(conf) >= h else None
        if abs(slope) > 1e-6:
            shifts = np.round(np.arange(h) * slope * 25.0).astype(int)
            for r in range(h):
                if shifts[r]:
                    img[r, :] = np.roll(img[r, :], -shifts[r])
                    if conf is not None:
                        conf[r, :] = np.roll(conf[r, :], -shifts[r])
        self.processed_wefax_img = self.dsp.restore_image_v1_9(
            img,
            use_fft_notch=self.fft_notch_var.get(),
            use_structure_tensor=self.tensor_var.get(),
            use_adaptive_bin=self.adapt_bin_var.get(),
            conf=conf,
        )
        self.refresh_image_view()

    def auto_margin_and_slant(self):
        """Recalage automatique de la feuille en cours. (vrai, message) ou (faux, raison)."""
        if self.pin_completed:
            return False, "Carte archivée : utiliser la correction à la main (copie non destructive)."
        n = self.rx_current_line if self.rx_current_line >= 40 else self.raw_wefax_img.shape[0]
        margin, slope, confidence = self.dsp.auto_detect_margin_and_slant(self.raw_wefax_img[:n])
        self.last_margin_confidence_pct = confidence
        if confidence < 55.0:
            msg = f"Géométrie automatique refusée : score {confidence:.1f}/100 ; utiliser la correction manuelle"
            self.log_event(msg)
            return False, msg
        if margin > 4:
            self.raw_wefax_img = np.roll(self.raw_wefax_img, -margin, axis=1)
            self._roll_confidence(-margin)
            self.processed_wefax_img = np.roll(self.processed_wefax_img, -margin, axis=1)
            self.line_phase_offset_px = (self.line_phase_offset_px + margin) % self.raw_wefax_img.shape[1]
        self.auto_margin_locked_for_chart = True
        if np.isfinite(slope) and abs(slope) <= 0.12:
            self.set_slant_value(float(slope) / 25.0)
            self.log_event(f"Slant estime : {slope:+.5f} px/ligne ; commande={slope / 25.0:+.6f}")
        self.reprocess_chart()
        return True, f"Marge {margin} px, inclinaison {slope:+.4f} px/ligne (score {confidence:.0f}/100)"

    def geometry_source(self):
        """Image à corriger à la main : carte archivée décodée, sinon feuille en cours. None si indisponible."""
        if self.pin_completed:
            return None if self.completed_raw is None else self.completed_raw.copy()
        return self.raw_wefax_img[: self.rx_current_line or len(self.raw_wefax_img)].copy()

    @staticmethod
    def corrected_geometry(original, margin, slant, rotation):
        work = np.asarray(original).copy()
        for i in range(len(work)):
            work[i] = np.roll(work[i], -int(margin + round(i * slant)))
        return np.rot90(work, k=-int(rotation))

    def estimate_geometry(self, original):
        """(marge, inclinaison) estimées, ou None si l'estimation n'est pas assez sûre."""
        mx, slope, confidence = self.dsp.auto_detect_margin_and_slant(original)
        return None if confidence < 55.0 else (int(mx), float(slope), float(confidence))

    def save_corrected_copy(self, path, original, margin, slant, rotation):
        """Copie corrigée (PNG signé + fiche JSON) ; la carte d'origine n'est jamais modifiée."""
        try:
            image = self._signed(
                self.corrected_geometry(original, margin, slant, rotation), datetime.now(timezone.utc), "Correction manuelle"
            )
            atomic_png(str(path), image)
            atomic_json(
                str(Path(path).with_suffix(".json")),
                {
                    "manual_geometry": True, "margin_px": int(margin), "slant_px_per_line": float(slant),
                    "rotation_quarters": int(rotation), "source_metadata": str(self.current_metadata_path or ""),
                    "annotations": {},
                },
            )
            self.completed_rgb = image
            self.pin_completed = True
            self.refresh_image_view()
            self.log_event("CORRECTION VERIFIEE : " + str(path))
            return True
        except Exception as exc:
            self.notify_error("Correction", str(exc))
            return False

    def toggle_restoration(self, name):
        """Lissage (fft_notch_var), traits fins (tensor_var) ou binarisation (adapt_bin_var) : bascule, avertit si le
        réglage est risqué, retraite la feuille en cours et enregistre les préférences."""
        opt = getattr(self, name)
        opt.set(not opt.get())
        if name == "adapt_bin_var" and opt.get() and float(getattr(self, "current_snr_db", 99.0)) < 10.0:
            self.warn_operator("Binarisation forte activée sur un signal bruité (< 10 dB) : risque de grain noir.")
        if name == "calm_bands_var":
            from wefax_station.dsp.chart_restore import set_calm_bands

            set_calm_bands(opt.get())
        if not self.pin_completed:
            self.reprocess_chart()
        self.save_preferences()
        return bool(opt.get())

    def rotate_view(self, steps):
        """2.31.4 — en consultation (historique, dernière carte, carte Internet), seule la vue tourne : la carte
        archivée garde son sens, et la réception en cours garde le sien. En direct, la rotation vaut aussi pour
        le fichier enregistré à la fin de la carte."""
        if getattr(self, "pin_completed", False) and getattr(self, "completed_rgb", None) is not None:
            self.consult_rotation = (int(getattr(self, "consult_rotation", 0) or 0) + int(steps)) % 4
        else:
            self.rotation_quarters = (self.rotation_quarters + int(steps)) % 4
        self.refresh_image_view()

    # ------------------------------------------------------------- diagnostics
    def diagnostics_text(self):
        r = self.radio
        arb = getattr(self, "hybrid_arbiter", None)
        cat = f"CAT vérifié · {r.cat_label}" if (r.port_open and r.handshake_ok) else "CAT non connecté"
        L = [
            f"Station WEFAX PRO {SOFTWARE_VERSION} — état au {datetime.now(timezone.utc):%d/%m/%Y %H:%M:%S} UTC",
            "",
            f"Poste      : {cat}",
            f"Fréquence  : {r.active_station_id} {r.actual_freq_khz:.1f} kHz (cadran {r.actual_dial_khz:.2f} kHz) · "
            f"{r.actual_mode_str} · {r.actual_filter_str} · AGC {r.actual_agc_str}",
            f"Étage RF   : P.AMP {r.actual_preamp} · ATT {'oui' if r.actual_att else 'non'} · gain RF {r.actual_rf_gain} · "
            f"S {r.s_meter_raw} · OVF {'oui' if r.ovf_active else 'non'}",
            f"Audio      : {'connecté' if self.audio_live_connected else 'non connecté'} · {self.audio_fs} Hz · "
            f"{getattr(self, 'audio_device_name', '') or self.audio_device_selection()}",
            f"Réception  : {'décodage actif' if self.rx_decoding_active else 'décodage arrêté'} · ligne {self.rx_current_line} · "
            f"SNR {float(getattr(self, 'current_snr_db', 0.0)):+.1f} dB",
        ]
        if arb is not None:
            L.append(
                f"Automatisme: mode {arb.requested_mode} · {arb.active_pipeline} · "
                f"{'pause opérateur' if getattr(arb, 'manual_hold', False) else 'actif'}"
                + (f" · choix opérateur {arb.operator_choice['station']}" if getattr(arb, "operator_choice", None) else "")
            )
        errs = getattr(self, "_loop_errors", None) or {}
        L += ["", f"Erreurs de boucle : {len(errs)}"] + [
            f"  {k[0]} : {k[1]} {k[2]} ({v[2]} fois)" for k, v in list(errs.items())[:10]
        ]
        from wefax_station.core.errors import summary as _err_summary  # 2.30.0

        L += [_err_summary()]
        if hasattr(self, "aprs_capability"):
            L += ["", "Veille APRS : " + self.aprs_capability()[1]]
        if hasattr(self, "second_rx_status"):
            L += [self.second_rx_status()]
        ws = getattr(self, "portable_ws", None)
        if ws is not None:
            L += ["", f"Archives : {ws.root_dir}", f"Journal  : {getattr(self, 'csv_path', '')}"]
        return "\n".join(L)
