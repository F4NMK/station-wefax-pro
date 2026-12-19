"""Affichage du poste et des automatismes (Tkinter) : services d'affichage appelés par la logique.

2.15.14 — étape 6 du découpage (MODULES.md) : les automatismes radio (`app/radio_link.py`), le scan
(`app/scanner.py`), la veille spectrale, l'arbitre et le planificateur ne touchent plus aucun widget. Ils
appellent les méthodes publiques ci-dessous (liste complète dans INTERFACE.md, section 2). Une interface Qt
fournit les mêmes méthodes sur ses propres widgets ; la logique ne change pas.
"""

from wefax_station.core.errors import note_swallowed
from datetime import datetime, timezone
from tkinter import filedialog, messagebox

from wefax_station.core.stations import WEFAX_STATIONS


def ask_portable_root(default_path, reason):
    """Dossier portable par défaut inaccessible : l'opérateur en choisit un autre (None s'il renonce)."""
    messagebox.showwarning(
        "Dossier portable inaccessible",
        f"Le dossier portable par défaut n'est pas accessible en écriture :\n"
        f"{default_path}\nMotif : {reason}\n\n"
        "Veuillez choisir un dossier pour la racine portable StationWEFAXPro.",
    )
    return filedialog.askdirectory(title="Choisir le dossier racine portable StationWEFAXPro") or None


class StationViewMixin:
    # ------------------------------------------------------------------ réglages saisis
    def cat_settings(self):
        """Réglages CAT saisis par l'opérateur : protocole, adresse CI-V, port, vitesse."""
        try:
            baud = int(self.cmb_baud.get().strip() or "19200")
        except ValueError:
            baud = 19200
        return {
            "protocol": self.cmb_proto.get(),
            "civ": self.ent_civ.get().strip(),
            "port": self.cmb_port.get().strip(),
            "baud": baud,
        }

    def show_cat_port(self, port, baud):
        self.cmb_port.set(port)
        self.cmb_baud.set(str(baud))

    def show_com_ports(self, ports):
        self.cmb_port["values"] = list(ports)
        if ports:
            self.cmb_port.set(ports[0])

    def show_cat_settings(self, protocol=None, port=None, baud=None, civ=None):
        """Champs CAT remplis (préférences de l'opérateur) ; un champ non donné reste tel quel."""
        if protocol is not None and hasattr(self, "cmb_proto"):
            self.cmb_proto.set(protocol)
        if port is not None and hasattr(self, "cmb_port"):
            self.cmb_port.set(port)
        if baud is not None and hasattr(self, "cmb_baud"):
            self.cmb_baud.set(str(baud))
        if civ is not None and hasattr(self, "ent_civ"):
            self.ent_civ.delete(0, "end")
            self.ent_civ.insert(0, str(civ))

    def select_audio_device(self, name):
        """Entrée audio enregistrée choisie, si elle figure dans la liste."""
        if hasattr(self, "cmb_audio") and name in list(self.cmb_audio["values"]):
            self.cmb_audio.set(name)

    def audio_device_selection(self):
        """Entrée audio choisie (« SIMU : … » ou « index: nom »)."""
        return self.cmb_audio.get()

    def show_audio_devices(self, names, index):
        self.cmb_audio["values"] = list(names)
        self.cmb_audio.current(int(index))

    def operator_observation_form(self):
        """Formulaire « Observations locales » (Réglages › Opérateur), tel que saisi."""
        if not hasattr(self, "ent_press"):
            return {}
        get = lambda name: (getattr(self, name).get() if hasattr(self, name) else "")
        return {
            "Date UTC": get("obs_time"),
            "Pression hPa": get("ent_press"),
            "Tendance 3 h": get("cmb_ptrend"),
            "Vent": get("cmb_wind"),
            "Force du vent": get("cmb_wind_force"),
            "Mer": get("cmb_sea"),
        }

    # ------------------------------------------------------------------ messages
    def show_update_indicator(self, info):
        """2.31.2 — interface Tk : la mise à jour disponible est dite dans la ligne d'état."""
        if info:
            self.show_status(f"⬆️ Mise à jour disponible ({info['behind']} modification(s)) : Aide › Mettre à jour "
                             "le logiciel", "#facc15")

    def show_alert_banner(self, text, notify=False):
        """2.28.0 — interface Tk : l'alerte s'affiche en rouge dans la ligne d'état."""
        if text:
            self.show_status(text, "#f87171")

    def show_status(self, text, color=None):
        """Ligne d'état sous l'image."""
        try:
            if color:
                self.lbl_status.configure(text=text, fg=color)
            else:
                self.lbl_status.configure(text=text)
        except Exception as _exc:
            note_swallowed("app.station_view:102", _exc)

    def show_audio_source(self, text):
        """Titre du spectre BF : source audio en cours."""
        try:
            self.lbl_spectrum_header.config(text=text)
        except Exception as _exc:
            note_swallowed("app.station_view:109", _exc)

    def show_weather_report(self, text):
        if hasattr(self, "txt_weather_report"):
            try:
                self.txt_weather_report.delete("1.0", "end")
                self.txt_weather_report.insert("1.0", text)
            except Exception as _exc:
                note_swallowed("app.station_view:117", _exc)

    # ------------------------------------------------------------------ automatismes et réception
    def show_option_states(self):
        """Boutons des options d'après l'état (P.AMP auto, gain RF auto, conditionneur, restauration…)."""
        pairs = (
            ("btn_fft2d", lambda: self.fft_notch_var.get()),
            ("btn_tensor", lambda: self.tensor_var.get()),
            ("btn_bin", lambda: self.adapt_bin_var.get()),
            ("btn_qrn_blanker", lambda: self.qrn_blanker_var.get()),
            ("btn_hf_cond", lambda: self.upstream_hf_cond_active),
            ("btn_auto_margin_once", lambda: self.auto_margin_once_active),
            ("btn_autosave_png", lambda: self.auto_save_png_active),
            ("btn_auto_rf", lambda: self.auto_rf_loop_active),
            ("btn_auto_rf_gain", lambda: getattr(self, "auto_rf_gain_active", False)),
            ("btn_apt_auto", lambda: self.apt_auto_start_active),
            ("btn_daynight", lambda: self.auto_day_night_active),
            ("btn_wefax_bandpass", lambda: getattr(self, "wefax_bandpass_active", False)),
        )
        for name, value in pairs:
            btn = getattr(self, name, None)
            if btn is not None:
                try:
                    btn.set_state(bool(value()))
                except Exception as _exc:
                    note_swallowed("app.station_view:142", _exc)
        self._refresh_vfo_now()

    def show_decoding_state(self):
        """Boutons « Réception WEFAX » d'après rx_decoding_active."""
        on = bool(getattr(self, "rx_decoding_active", True))
        for name in ("btn_rx_start", "btn_top_rx"):
            btn = getattr(self, name, None)
            if btn is not None:
                btn.set_state(on)
        if hasattr(self, "btn_top_rx"):
            try:
                self.btn_top_rx.configure(
                    text="[ON] 🟢 Réception WEFAX" if on else "[OFF] ⚪ Réception WEFAX",
                    bg="#059669" if on else "#334155",
                    fg="#ffffff" if on else "#cbd5e1",
                )
            except Exception as _exc:
                note_swallowed("app.station_view:160", _exc)

    def show_image_settings(self):
        """Réglages d'affichage de l'image (partage brute / restaurée, mode, départements) d'après l'état."""
        if hasattr(self, "sld_split"):
            self.sld_split.set(int(round(self.split_ratio * 100)))
        if hasattr(self, "grp_display_mode"):
            self.grp_display_mode.set_value(self.display_mode, trigger_callback=False)
        if hasattr(self, "btn_overlay_dept"):
            self.btn_overlay_dept.set_state(self.dept_overlay_var.get())

    def show_adrasec_mode(self):
        """Libellés qui dépendent du profil ADRASEC (rapport en un clic)."""
        self._apply_adrasec_mode()

    def show_logo(self):
        """Aperçu du logo de l'opérateur."""
        self._refresh_logo_preview()

    def show_bulletin_draft(self, text):
        """Brouillon du bulletin rechargé dans l'éditeur."""
        self._set_bulletin(text)

    def show_display_mode(self, mode):
        """Affichage de l'image (« PROCESSED », « RAW »…), comme un clic de l'opérateur."""
        if hasattr(self, "grp_display_mode"):
            self.grp_display_mode.set_value(mode, trigger_callback=True)

    def show_auto_button(self):
        """2.12.0 — bouton « ⟳ Auto » visible uniquement quand le contrôle automatique est suspendu :
        mode MANUEL ou RELECTURE, pause manuelle, ou choix de station de l'opérateur."""
        btn = getattr(self, "btn_auto_restore", None)
        if btn is None:
            return
        arb = getattr(self, "hybrid_arbiter", None)
        manual_active = False
        if arb is not None:
            manual_active = (
                arb.requested_mode in ("MANUEL", "RELECTURE")
                or getattr(arb, "manual_hold", False)
                or getattr(arb, "operator_choice", None) is not None
            )
        try:
            if manual_active:
                btn.configure(bg="#b45309", fg="#ffffff", relief="raised")
                btn.grid()
            else:
                btn.grid_remove()
        except Exception as _exc:
            note_swallowed("app.station_view:209", _exc)

    def _refresh_vfo_now(self):
        """2.14.4 — le bandeau du poste montre les automatismes : le redessiner dès qu'on en bascule un."""
        if hasattr(self, "_update_vfo"):
            try:
                self._update_vfo()
            except Exception as _exc:
                note_swallowed("app.station_view:217", _exc)

    # ------------------------------------------------------------------ poste
    def show_radio_controls(self):
        """Crans du poste (P.AMP, ATT, filtre), badge CAT, fréquence, programme, station en surbrillance."""
        if not hasattr(self, "btn_cat_conn"):
            return
        r = self.radio
        self.grp_preamp.set_value(r.actual_preamp, trigger_callback=False)
        self.btn_att.set_state(r.actual_att)
        connected = r.port_open and r.handshake_ok
        self.btn_cat_conn.set_state(connected, custom_label="CAT vérifié" if connected else "Connexion CAT")
        self.lbl_cat_badge.configure(
            text=f"CAT OK · {r.cat_label}" if connected else "CAT non connecté",
            bg="#174936" if connected else "#334155",
            fg="white",
        )
        self.lbl_freq_display.configure(
            text=f"{r.active_station_id}  ·  {r.actual_freq_khz:,.1f} kHz".replace(",", " ")
        )
        self.lbl_radio_details.configure(
            text=f"{r.active_station_name}  |  cadran {r.actual_dial_khz:.2f} kHz  |  {r.actual_mode_str} · {r.actual_filter_str} · AGC {r.actual_agc_str}"
        )
        self._update_programme()
        self._highlight_station()

    def show_radio_state(self, is_rtty, reliability, net_ok):
        """Affichage complet du poste : crans, bandeau VFO, mode WEFAX / RTTY, fiabilité, réseau."""
        self.show_radio_controls()
        if hasattr(self, "grp_if_filter"):
            fil_num = 3 if "3" in self.radio.actual_filter_str else 1
            self.grp_if_filter.set_value(fil_num, trigger_callback=False)
        self._update_startup_readiness_banner25()
        self.show_decoding_state()
        r = self.radio
        freq_txt = f"{r.actual_freq_khz:,.1f} kHz".replace(",", " ")
        self.lbl_freq_display.configure(
            text=f"📻  {r.active_station_id}   ·   {freq_txt}",
            font=("Consolas", 20, "bold"),
            fg="#fef08a",
            pady=2,
        )
        if hasattr(self, "_update_vfo"):
            self._update_vfo()
        if hasattr(self, "btn_net_toggle"):
            self.btn_net_toggle.configure(
                text="[ON] 🌐 Réseau" if net_ok else "[OFF] 🔒 Hors-Ligne",
                bg="#059669" if net_ok else "#7f1d1d",
                fg="#ffffff",
            )
        details_txt = (
            f"{r.active_station_name}   |   Cadran {r.actual_dial_khz:.2f} kHz   |   "
            f"{r.actual_mode_str} · {r.actual_filter_str} · AGC {r.actual_agc_str}   |   "
            f"🛡️ {reliability['badge_text']}"
        )
        if is_rtty:
            self.lbl_radio_details.configure(
                text=f" 📠  TÉLÉSCRIPTEUR RTTY / NAVTEX ACTIF   —   {details_txt} ",
                bg="#b45309",
                fg="#ffffff",
                font=("Segoe UI", 9, "bold"),
                padx=8,
                pady=3,
            )
        else:
            self.lbl_radio_details.configure(
                text=f" 🗺️  RÉCEPTION CARTES MÉTÉO WEFAX (120 RPM)   —   {details_txt} ",
                bg="#92400e",
                fg="#fef3c7",
                font=("Segoe UI", 9, "bold"),
                padx=8,
                pady=3,
            )
        self.show_auto_button()

    # ------------------------------------------------------------------ réception (2.15.14)
    def show_reception_counter(self, text):
        """Ligne d'état de la réception (ligne en cours, AFC, squelch, écoute RTTY…)."""
        if hasattr(self, "lbl_rx_line_counter"):
            self.lbl_rx_line_counter.config(text=text)

    def show_busy_badge(self, text, bg, fg):
        if hasattr(self, "lbl_busy_badge"):
            self.lbl_busy_badge.config(text=text, bg=bg, fg=fg)

    def show_protocol_stage(self, stage_code):
        """Étape APT en cours (PORTEUSE, START, PHASE, IMAGE, STOP…) mise en évidence."""
        for code, lbl_widget in getattr(self, "stage_badge_widgets", {}).items():
            if code == stage_code:
                lbl_widget.config(bg="#f59e0b", fg="#020617", font=("Consolas", 8, "bold"))
            else:
                lbl_widget.config(bg="#1e293b", fg="#94a3b8", font=("Consolas", 7))

    def show_archive_state(self, text):
        if hasattr(self, "lbl_archive_state"):
            self.lbl_archive_state.configure(text=text)

    def refresh_signal_views(self):
        """Bargraphes de qualité et courbe de signal."""
        self._draw_three_quality_bargraphs()
        self._draw_permanent_top_signal_curve()

    def hide_roi_overlays(self):
        self._hide_main_canvas_roi_overlays()

    def show_live_view(self):
        self._show_live()

    def return_to_live_view(self):
        """Une archive était affichée et une nouvelle carte commence : retour à la vue en direct."""
        self._return_to_live_rx_view()

    def view_idle_check(self):
        """Consultation (archive, « Dernière carte ») oubliée pendant une réception : retour au direct."""
        if hasattr(self, "_consultation_idle_check"):
            self._consultation_idle_check()

    def restore_displayed_chart(self):
        """Image restaurée de nouveau avec les réglages en cours (pente, filtres)."""
        self._apply_full_restoration()

    def slant_value(self):
        """Pente appliquée à l'image (réglage de l'opérateur ou mesurée), en commande du curseur."""
        sld = getattr(self, "sld_slant", None)
        return float(sld.get()) if sld is not None else 0.0

    def set_slant_value(self, value):
        sld = getattr(self, "sld_slant", None)
        if sld is not None:
            sld.set(float(value))

    def apply_auto_slant(self, pixels_per_line, confidence):
        """Pente mesurée sur la carte terminée : appliquée si elle est fiable."""
        self._accept_auto_slant(pixels_per_line, confidence)

    def periodic_view_refresh(self):
        """Toutes les 15 s : programme en cours, pente, station en surbrillance, bandeau du poste."""
        self._update_programme()
        self._slant_label()
        self._highlight_station()
        if hasattr(self, "_update_vfo"):
            try:
                self._update_vfo()
            except Exception as _exc:
                note_swallowed("app.station_view:361", _exc)

    def save_bulletin_draft(self):
        """Brouillon du bulletin enregistré s'il a changé."""
        return self._save_draft()

    # ------------------------------------------------------------------ jour / nuit
    def show_day_night(self):
        """Pastille JOUR / NUIT UTC, puis état du poste."""
        utc_h = datetime.now(timezone.utc).hour
        if 6 <= utc_h < 18:
            self.lbl_daynight_badge.config(text=f"☀️ JOUR UTC ({utc_h:02d}h)", bg="#0284c7")
        else:
            self.lbl_daynight_badge.config(text=f"🌙 NUIT UTC ({utc_h:02d}h)", bg="#4338ca")
        self._sync_ui_from_hardware()

    def _toggle_auto_daynight(self):
        self.auto_day_night_active = not self.auto_day_night_active
        self.btn_daynight.set_state(self.auto_day_night_active)

    # ------------------------------------------------------------------ table des stations
    def refresh_station_table(self):
        """Table des fréquences WEFAX (cadran, indicateur de signal mesuré au scan)."""
        self._populate_freq_table()

    def _populate_freq_table(self):
        for item in self.tree_freqs.get_children():
            self.tree_freqs.delete(item)
        offset = self.radio.usb_dial_offset_khz if self.apply_usb_offset.get() else 0.0
        for st in WEFAX_STATIONS:
            dial = st["freq"] + offset
            snr_val = self.station_snr_map.get(st["id"], "-- dB")
            self.tree_freqs.insert(
                "",
                "end",
                iid=st["id"],
                values=(st["id"], st["station"], f"{st['freq']:.1f}", f"{dial:.2f}", st["period"], snr_val),
            )
        self._highlight_station()

    def _highlight_station(self):
        if not hasattr(self, "tree_freqs"):
            return
        self.tree_freqs.tag_configure(
            "active_station", background="#155e75", foreground="#ffffff", font=("Segoe UI", 9, "bold")
        )
        for item in self.tree_freqs.get_children():
            self.tree_freqs.item(item, tags=("active_station",) if item == self.radio.active_station_id else ())

    def _on_station_row_clicked(self, event=None):
        sel = self.tree_freqs.selection()
        if sel:
            self.select_wefax_station(sel[0])

    def refresh_image_view(self):
        """Image de la carte redessinée (après un changement de fréquence, une restauration…)."""
        self._refresh_canvas()

    def refresh_programme_view(self):
        """Lignes « programme en cours / ensuite » sous l'image."""
        self._update_programme()

    def refresh_bulletins_view(self, scanning_station=None, stations_changed=False):
        """Fenêtre Bulletins & automatisme : état (et liste des stations si elle a changé)."""
        ui = getattr(self, "bulletins_ui", None)
        if ui is None:
            return
        if stations_changed:
            ui.sync_station_combo()
        if scanning_station is not None:
            ui.refresh_status(scanning_station=scanning_station)
        else:
            ui.refresh_status()

    def append_bulletin_text(self, text):
        """Texte RTTY / NAVTEX décodé en direct, ajouté dans la fenêtre Bulletins & automatisme."""
        ui = getattr(self, "bulletins_ui", None)
        if ui is not None:
            ui.append_live_rtty_text(text)

    # ------------------------------------------------------------------ sources officielles
    def show_sources_window(self, refresh=True):
        from wefax_station.ui.sources_window import open_sources_window

        return open_sources_window(self, refresh=refresh)

    def refresh_sources_window(self):
        from wefax_station.ui.sources_window import fill_sources_window

        if getattr(self, "_sources_window", None) is not None:
            fill_sources_window(self)

    def close_sources_window(self):
        from wefax_station.ui.sources_window import close_sources_window

        close_sources_window(self)
