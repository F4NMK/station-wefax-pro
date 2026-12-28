"""Winlink par VARA HF, sans interface (2.17.0) : commun aux versions Tkinter et Qt.

2.8.7 — Station WEFAX ne remplace pas Winlink Express : elle prépare le poste, indique la meilleure
passerelle à l'heure voulue, rédige la demande Saildocs, puis lit les fichiers reçus et les ajoute au
dossier météo. Pendant la session, l'application libère le port CI-V et la carte son du poste
(sinon VARA ne peut pas commander l'émission), puis reprend la réception d'un clic.
Station WEFAX PRO n'émet jamais : c'est VARA HF qui émet.

Service de l'interface : show_winlink_session(passerelle ou None) — bandeau « session en cours ».
"""

from wefax_station.core.errors import note_swallowed
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from wefax_station.weather import grib as grib_mod
from wefax_station.winlink import express as wlx
from wefax_station.winlink import saildocs

GUIDE = """PREMIERS PAS AVEC WINLINK PAR HF (VARA)

Winlink est une messagerie par radio. Votre poste joint une « passerelle » (RMS) tenue par un autre
radioamateur ; elle transmet vos messages vers Internet et vous remet ceux qui vous attendent. En HF,
la passerelle n'a pas besoin d'être proche : entre 300 et 1 000 km, c'est même l'idéal.

UNE FOIS POUR TOUTES
   • Brancher le poste en USB AVANT de lancer VARA HF.
   • Entrée de modulation DATA du poste sur USB, niveau USB ≈ 50 % (IC-705 / IC-7300 : SET › Connectors ›
     MOD Input › DATA MOD = USB, USB MOD Level ; Yaesu FT-991A / FT-710 / FTDX10 : menu DATA, entrée USB).
   • VARA HF › Settings › Soundcard : entrée « Microphone (USB Audio CODEC) », sortie
     « Haut-parleurs (USB Audio CODEC) ».
   • Winlink Express › session « Vara HF Winlink » › Settings › Radio Setup : votre modèle de poste,
     son adresse CI-V s'il est Icom (IC-705 : A4, IC-7300 : 94), le port série du poste (celui de Station WEFAX), mode
     USB-D (données), commande d'émission (PTT) par CAT plutôt que par VOX.
   • Niveau d'émission : bouton « Tune » de VARA, ALC du poste au seuil (indication nulle ou très
     faible). Si le Drive de VARA doit descendre très bas (ex. -25 dB) pour éviter l'ALC, c'est en
     général que USB MOD Level est trop haut : le baisser sur le poste et remonter le Drive.
   • Puissance : réduite pour les modes numériques (émission continue). À vérifier sur votre station.
   • Le bouton « Installation » en haut de l'assistant vérifie ces réglages (sans rien modifier).
   • Station WEFAX PRO n'émet jamais : c'est VARA HF qui émet, quand vous cliquez « Start ».

À CHAQUE SESSION : trois étapes dans l'assistant
   1. Choisir la passerelle (la meilleure pour l'heure est déjà sélectionnée).
   2. « CONNEXION À WINLINK » : le poste est réglé et libéré, Winlink Express s'ouvre, l'indicatif de
      la passerelle est copié. L'assistant affiche ensuite quoi faire dans Winlink Express :
      Open Session « Vara HF Winlink » › Channel Selection › la passerelle › Start.
      Écoutez avant d'émettre : si la fréquence est occupée, attendez ou prenez la suivante.
   3. Une fois « Disconnected », fermer la fenêtre VARA HF Winlink, puis « DÉCONNEXION · RÉCUPÉRER LE
      GRIB · RETOUR WEFAX / RTTY » : les fichiers reçus sont lus et la réception météo reprend seule.

DEMANDER UNE PRÉVISION (GRIB) À SAILDOCS — facultatif
   • « Demander une prévision GRIB » (étape 2) : régler la zone, copier la demande.
   • Winlink Express › Message › New Message. À : query@saildocs.com ; Objet : meteo ; coller la
     demande dans le texte. « Post to Outbox ».
   • La demande part à la connexion ; la réponse arrive en général à la session suivante.

BON À SAVOIR
   • Version gratuite de VARA : débit réduit, mais une demande GRIB bien dosée (quelques ko) passe
     en quelques minutes. Les passerelles « VARA HF 2750 » peuvent refuser la version gratuite.
   • Gardez les messages petits : au-delà de 100 ko, ce n'est plus raisonnable par radio.
   • Le GRIB est une prévision brute de modèle (GFS) : utile pour la tendance, à comparer toujours
     aux bulletins officiels.
"""


class WinlinkLinkMixin:
    # ------------------------------------------------------------- configuration
    def _wl_cfg_path(self):
        return Path(self.portable_ws.root_dir) / "configuration" / "winlink.json"

    def _wl_cfg(self):
        try:
            return json.loads(self._wl_cfg_path().read_text(encoding="utf-8"))
        except (OSError, ValueError, AttributeError):
            return {}

    def _wl_save_cfg(self, cfg):
        try:
            p = self._wl_cfg_path()
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(cfg, indent=1, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass

    def winlink_info(self):
        cfg = self._wl_cfg()
        return wlx.locate(cfg.get("rms_dir") or None, cfg.get("vara_dir") or None)

    def winlink_grib_dir(self):
        return Path(self.portable_ws.operator_dir()) / "grib"

    # ------------------------------------------------------------- GRIB → dossier
    def winlink_poll_gribs(self, quiet=True):
        info = self.winlink_info()
        udir = wlx.user_dir(info)
        if udir is None:
            return []
        try:
            new = saildocs.collect_gribs(udir, self.winlink_grib_dir())
        except Exception as exc:
            if not quiet:
                self.log_event(f"⚠️ Lecture des messages Winlink impossible : {exc!r}")
            return []
        for g in new:
            self.log_event(f"📨 GRIB reçu par Winlink ({g['received']:%d/%m %H:%M} UTC) : {Path(g['path']).name}")
        return new

    def winlink_grib_rows(self, qth, radius_km, now=None):
        """2.10.0 — (lignes summarize, heure de réception) du GRIB le plus récent de moins de 36 h, sinon (None, None)."""
        now = now or datetime.now(timezone.utc)
        f = saildocs.latest_grib(self.winlink_grib_dir())
        if f is None:
            return None, None
        try:
            received = datetime.strptime(f.name[:14], "%Y%m%d_%H%MZ").replace(tzinfo=timezone.utc)
        except ValueError:
            received = None
        if received is not None and now - received > timedelta(hours=36):
            return None, received
        try:
            fields = grib_mod.read_messages(f.read_bytes())
        except Exception:
            return None, received
        return grib_mod.summarize(fields, qth, radius_km=min(150, radius_km)), received

    def winlink_grib_section(self, qth, radius_km, now=None):
        """(titre, lignes, source) du GRIB le plus récent de moins de 36 h, ou None."""
        if qth is None:
            return None
        now = now or datetime.now(timezone.utc)
        f = saildocs.latest_grib(self.winlink_grib_dir())
        if f is None:
            return None
        try:
            received = datetime.strptime(f.name[:14], "%Y%m%d_%H%MZ").replace(tzinfo=timezone.utc)
        except ValueError:
            received = None
        if received is not None and now - received > timedelta(hours=36):
            return None
        try:
            fields = grib_mod.read_messages(f.read_bytes())
        except Exception as exc:
            return ("PRÉVISION NUMÉRIQUE (GRIB reçu par Winlink)", [f" • Fichier {f.name} illisible : {exc}"], None)
        rows = grib_mod.summarize(fields, qth, radius_km=min(150, radius_km))
        lines = grib_mod.report_lines(rows, received=received, now=now)
        src = ("GRIB Saildocs (Winlink)", f"{received:%d/%m %H:%M} UTC" if received else "?", f.name)
        return ("PRÉVISION NUMÉRIQUE AU CANNET ET ALENTOURS (GRIB GFS reçu par Winlink)", lines, src)

    def _wl_poll_loop(self):
        """Toutes les 10 min : nouveaux GRIB reçus par Winlink (lecture de quelques fichiers seulement)."""
        try:
            if not getattr(self, "closing", False):
                self.winlink_poll_gribs(quiet=True)
        finally:
            if not getattr(self, "closing", False):
                self.call_later(600000, self._wl_poll_loop)

    # ------------------------------------------------------------- session : poste libéré
    def winlink_session_start(self, gw):
        if getattr(self, "winlink_session_active", False):
            return
        if 20 < getattr(self, "rx_current_line", 0) and getattr(self, "rx_decoding_active", False):
            if not self.ask_yes_no(
                "Session Winlink", "Une carte WEFAX est en cours de réception. L'interrompre pour la session Winlink ?"
            ):
                return
        dial = float(gw["dial_khz"])
        arb = getattr(self, "hybrid_arbiter", None)
        if arb is not None:
            arb.manual_hold = True
            arb.current_activity = "WINLINK"
        if getattr(self, "rx_decoding_active", False):
            try:
                self._toggle_rx_decoding_base()
            except Exception:
                self.rx_decoding_active = False
        try:
            if self.radio.port_open and self.radio.handshake_ok:
                self.radio.set_wefax_frequency(dial, apply_usb_offset=False)
            else:
                self.radio.actual_freq_khz = dial
        except Exception as exc:
            self.log_event(f"⚠️ Réglage de la fréquence Winlink : {exc!r}")
        cat = self.cat_settings()
        self._wl_saved_link = {
            "port": cat.get("port", ""),
            "baud": str(cat.get("baud", 19200)),
            "proto": cat.get("protocol", "ICOM CI-V"),
            "civ": cat.get("civ", "A4"),
            "audio": self.audio_device_selection(),
            "had_cat": bool(self.radio.port_open),
            "had_audio": bool(getattr(self, "audio_live_connected", False)),
        }
        if getattr(self, "audio_recorder", None) is not None and self.audio_recorder.active:
            self.audio_recorder.stop("Session Winlink")
        if getattr(self, "audio_stream", None) is not None:
            try:
                self.audio_stream.stop()
                self.audio_stream.close()
            except Exception as _exc:
                note_swallowed("app.winlink_link:202", _exc)
            self.audio_stream = None
            self.audio_live_connected = False
        self.radio.disconnect()
        self.winlink_session_active = True
        self.log_event(
            f"📮 Session Winlink : poste réglé sur {gw['call']} {dial:.1f} kHz (USB-D), réception en pause, "
            "port CI-V et carte son libérés pour VARA HF."
        )
        if getattr(self, "tuner_was_on", False):
            self.log_event("🔀 L'accordeur est en BYPASS pour la réception. " + self.TUNER_NOTE)
        self._wl_gw_active = gw
        self.show_winlink_session(gw)
        try:
            self._sync_ui_from_hardware()
        except Exception as _exc:
            note_swallowed("app.winlink_link:216", _exc)

    def winlink_session_end(self):
        if not getattr(self, "winlink_session_active", False):
            return
        s = getattr(self, "_wl_saved_link", {}) or {}
        self.winlink_session_active = False
        self.show_winlink_session(None)
        if hasattr(self, "_connect_serialized"):
            # 2.8.8 : même boucle que « radio absente au démarrage » : essais silencieux toutes les 15 s
            # tant que Winlink Express garde le port (fenêtre de session VARA encore ouverte), sans
            # boîte d'erreur, puis audio USB et scan dès que le poste répond.
            self._wl_reconnect_hint = True
            self._startup_waiting_radio = False
            self._startup_radio_warned = False
            self._startup_cat_autostart()
        elif s.get("had_cat") and s.get("port"):  # pragma: no cover (ancien chemin)
            try:
                self.radio.connect(s["port"], int(s.get("baud") or 19200), s.get("proto"), s.get("civ") or "A4")
            except Exception as exc:
                self.log_event(f"⚠️ Reconnexion CAT après Winlink : {exc!r}")
        try:
            self._sync_ui_from_hardware()
        except Exception as _exc:
            note_swallowed("app.winlink_link:240", _exc)
        new = self.winlink_poll_gribs(quiet=False)
        self._wl_last_new_gribs = new
        self.log_event(
            "▶️ Fin de session Winlink : réception météo reprise"
            + (f" ; {len(new)} GRIB reçu(s) ajouté(s) au dossier météo." if new else ".")
        )
        if not getattr(self, "rx_decoding_active", False):
            try:
                self._toggle_rx_decoding_base()
            except Exception:
                self.rx_decoding_active = True
        arb = getattr(self, "hybrid_arbiter", None)
        if arb is not None:
            arb.resume_automation()

    # ------------------------------------------------------------- Winlink Express (lancement)
    def _wl_express_running(self):
        """True / False sous Windows, None si on ne peut pas savoir."""
        if sys.platform != "win32":
            return None
        try:
            out = subprocess.run(
                ["tasklist", "/FI", "IMAGENAME eq RMS Express.exe", "/NH"],
                capture_output=True,
                text=True,
                timeout=4,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            ).stdout
            return "RMS Express.exe".lower() in out.lower()
        except (OSError, subprocess.SubprocessError):
            return None

    def _wl_launch_express(self):
        info = self.winlink_info()
        rms = info.get("rms_dir")
        if rms is None:
            return "introuvable"
        if self._wl_express_running():
            return "déjà ouvert"
        exe = Path(rms) / "RMS Express.exe"
        if sys.platform != "win32" or not exe.exists():
            return "non lancé"
        try:
            subprocess.Popen([str(exe)], cwd=str(rms))
            return "lancé"
        except OSError as exc:
            self.log_event(f"⚠️ Lancement de Winlink Express impossible : {exc!r}")
            return "non lancé"

    # ------------------------------------------------------------- assistant (2.17.0 : commun aux interfaces)
    def winlink_install_report(self):
        """Diagnostic de l'installation, en lecture seule : [(niveau, constat, remède)]."""
        return wlx.diagnose(self.winlink_info(), cat_port=self.cat_settings().get("port") or None)

    def winlink_gateways(self, hour=None, prefer_free=None):
        """Passerelles classées par la prévision de liaison de Winlink Express pour l'heure UTC donnée."""
        cfg = self._wl_cfg()
        if prefer_free is None:
            prefer_free = bool(cfg.get("prefer_free", True))
        else:
            cfg["prefer_free"] = bool(prefer_free)
            self._wl_save_cfg(cfg)
        info = self.winlink_info()
        udir = wlx.user_dir(info)
        h = datetime.now(timezone.utc).hour if hour is None else int(hour)
        return wlx.rank_gateways(udir, info.get("grid"), h, prefer_free=bool(prefer_free)) if udir else []

    def winlink_qth(self):
        """Position pour les GRIB : zone de l'opérateur, sinon le locator déclaré dans Winlink Express, sinon None.

        2.22.1 — plus de position par défaut : sans position connue, aucune demande GRIB n'est préparée."""
        zone = self.analysis_zone() if hasattr(self, "analysis_zone") else None
        if zone and zone.get("set", True):
            return (zone["lat"], zone["lon"])
        try:
            from wefax_station.weather.position import is_locator, locator_to_latlon

            grid = str(self.winlink_info().get("grid") or "")
            if is_locator(grid):
                return locator_to_latlon(grid)
        except Exception as _exc:
            note_swallowed("app.winlink_link:322", _exc)
        return None

    SAILDOCS_ZONES = {"petite (±1,5°)": (1.5, 2.5), "moyenne (±2,5°)": (2.5, 4.0), "grande (±4°)": (4.0, 6.0)}

    def saildocs_request(self, zone="moyenne (±2,5°)", step="1", hours="72 h", every="6 h", waves=True, land=False):
        """(ligne de demande, taille estimée en ko, minutes en VARA HF gratuit) ; ("", 0, 0) sans position."""
        if self.winlink_qth() is None:
            return "", 0.0, 0.0
        half = self.SAILDOCS_ZONES.get(zone, (2.5, 4.0))
        line, kb = saildocs.build_request(
            self.winlink_qth(), half_lat=half[0], half_lon=half[1], step_deg=float(step),
            hours=int(str(hours).split()[0]), every_h=int(str(every).split()[0]), waves=bool(waves), land=bool(land),
        )
        return line, kb, saildocs.transfer_minutes(kb)

    def winlink_received_text(self):
        self.winlink_poll_gribs(quiet=False)
        files = sorted(self.winlink_grib_dir().glob("*.grb"), key=lambda p: p.name, reverse=True)
        qth = self.winlink_qth()
        sec = self.winlink_grib_section(qth, 150, now=datetime.now(timezone.utc))
        L = []
        if sec:
            L += [sec[0], *sec[1], ""]
        if not files:
            L.append("Aucun fichier GRIB reçu pour l'instant.")
        L += [f" • {p.name}  ({p.stat().st_size / 1024:.1f} ko)" for p in files[:15]]
        return "\n".join(L)

    def winlink_finish_text(self):
        """Fin de session : message pour l'opérateur (GRIB reçus ou non)."""
        new = getattr(self, "_wl_last_new_gribs", [])
        qth = self.winlink_qth()
        sec = self.winlink_grib_section(qth, 150) if new else None
        if sec:
            msg = f"✅ {len(new)} fichier(s) GRIB reçu(s), ajouté(s) au rapport météo.\n" + "\n".join(sec[1][:6])
        else:
            msg = ("Aucun nouveau GRIB. Une réponse Saildocs arrive souvent quelques minutes après la demande : elle sera "
                   "récupérée à la prochaine session (ou vérifiée automatiquement toutes les 10 min).")
        return msg + "\n▶️ Réception météo reprise : reconnexion du poste en cours."
