# Contrat entre la logique et l'interface (préparation Qt ou autre)

Objectif : remplacer Tkinter par Qt (ou toute autre interface) sans toucher à la logique. L'interface
**affiche** et **transmet les actions de l'opérateur** ; tout le reste vit dans des objets sans écran,
couverts par l'autotest. Ce document liste ce qui est déjà séparé, ce que l'interface doit fournir, et ce
qui reste à séparer. Mis à jour en 2.15.14 (étape 6 terminée : logique entièrement séparée).

## 1. Noyau sans interface (réutilisable tel quel)

| Module | Rôle | Entrées → sorties |
|---|---|---|
| `core/wefax_receiver.py` | `LineSlicer` : audio → lignes de durée exacte | `push(audio)`, `next_line(spl)` |
| | `ChartProtocol` : ligne démodulée → **événements** APT | `step(tone, ligne, attente, décodage, position_phasage, …)`, `traced_line(row, ligne)`, `waiting_line(row)` → `[(événement, données)]` |
| | `ListeningClock`, `chart_is_fragment`, `signal_lost_limit` | règles de carte partielle / fin de carte |
| | `end_by_flat_carrier`, `end_by_silence`, `end_by_structure` | fins de carte sans STOP → événement `END` |
| `core/chart_sheet.py` | `ChartSheet` : feuille (image, confiance, ligne, origine, sauts de ligne) | `add_line`, `crop`, `roll_conf`, `recenter`, `check_line_jump` |
| `core/apt_protocol.py` | seuils START / STOP / phasage, salves lues sur l'image, origine lue sur le phasage | `AptTracker`, `AptImageDetector`, `phasing_offset` |
| `core/chart_archive.py` | fin de carte : géométrie, fichiers, fiche JSON | `finalize_sheet_geometry(sheet, …)`, `write_chart_files(…)` |
| `core/band_order.py` | ordre des scans « une bande après l'autre » | `order_by_band(items, freq_of, départ)` |
| `core/reception_history.py` | qualité des cartes par fréquence et par heure | `ReceptionHistory.advice(ids, heure)`, `table(ids)` |
| `dsp/…` | démodulation, restauration, détection de fin | `restore_chart`, `restore_live_band`, `ChartEndDetector`… |
| `radio/auto_preamp.py`, `radio/auto_rf_gain.py` | automatismes P.AMP et gain RF (décision pure) | `step(...)` → cran à appliquer ou None |
| `hybrid/scheduler.py` | décisions de l'automatisme (carte, bulletin, veille…) | `decide(état)` → `Decision` |

### Événements de la séquence APT (`ChartProtocol`)

Pour chaque ligne, l'interface exécute les événements **dans l'ordre** ; chacun indique s'il faut passer à
la ligne suivante (`continue`) ou finir le passage de boucle (`break`). Exécution actuelle :
`app/reception.py::_apply_protocol_event`.

| Événement | Données | Action attendue |
|---|---|---|
| `START` | `finalize_previous` | archiver la carte en cours si demandé, feuille neuve « avec son haut » → continue |
| `PHASE_SPLIT` | `line`, `phase_run` | retirer les lignes de phasage en fin de feuille, archiver, feuille neuve → la ligne continue |
| `PHASE_HEADER` | `phase_px`, `was_waiting` | carte prise depuis son début ; caler l'origine sur `phase_px` s'il est donné → continue |
| `STOP_UNFOLLOWED` | `line` | abandonner la feuille presque vide, attendre le START → continue |
| `STOP` | `line` | archiver, attendre le START → break |
| `IMAGE_STOP` | `line`, `keep` | garder `keep` lignes, archiver, attendre → break |
| `IMAGE_START` | `line`, `keep` | garder `keep` lignes, archiver, feuille neuve → continue |
| `WAIT_START` | — | feuille neuve « avec son haut » pendant l'attente → continue |
| `END` | `reason`, `log`, `keep` | fin sans STOP : journal, garder `keep` lignes (si donné), archiver (≥ 200 lignes), attendre → break |

## 2. Composition de l'application et services que l'interface doit fournir

Depuis 2.15.14, l'objet application est la réunion de **mixins de logique**, réutilisés tels quels par
toute interface, et de **mixins d'affichage**, propres à Tkinter :

| Logique (sans widget ni Tkinter) | Rôle |
|---|---|
| `app/audio_recording.py` (`AudioRecordingMixin`, 2.16.0) | enregistrement WAV et relecture dans la chaîne de décodage |
| `app/chart_stamp.py` (`ChartStampMixin`, 2.16.0) | cartouche des cartes archivées, zone d'analyse, profil ADRASEC |
| `app/operator_profile.py` (`OperatorProfileMixin`, 2.16.0) | indicatif, espace portable de l'opérateur, préférences (lecture / écriture) |
| `app/station_core.py` (`StationCoreMixin`, 2.16.0) | état initial du moteur, journal, file d'événements, tâches périodiques, enregistreur de gel, netteté / filtre / copie Winlink, programmes, `start_station_loops()` |
| `app/reception.py` (`ReceptionMixin`) | boucle de réception, exécution des événements APT, archivage |
| `app/radio_link.py` (`RadioLinkMixin`) | CAT / CI-V, entrée audio, préampli et gain RF automatiques, suivi du VFO |
| `app/scanner.py` (`ScannerMixin`) | scan des fréquences, sélection finale, choix d'une station |
| `app/spectral_watch.py` (`SpectralWatchMixin`) | veille spectrale |
| `hybrid/arbiter.py`, `scheduler.py`, `planner.py` | automatisme cartes / bulletins, programmes, sources officielles |

`outils/verifier_decoupage.py` (et l'autotest, test 2.15.14) vérifie à chaque version que ces fichiers et
les paquets `core`, `dsp`, `radio`, `rtty`, `weather`, `storage`, `winlink`, `sim` n'importent pas
Tkinter, ne touchent aucun widget, n'utilisent ni `after()` ni boîte de dialogue, et n'appellent que les
services publics ci-dessous. La liste est tirée du code : l'autotest échoue si un service appelé par la
logique manque dans ce tableau ou dans l'application.

### Services d'exécution

| Méthode | Rôle | Tkinter |
|---|---|---|
| `call_later(ms, fn)` / `cancel_call(h)` | minuterie sur le fil de l'interface | `lifecycle` (`root.after`) — Qt : `QTimer.singleShot` |
| `run_on_ui_thread(fn)` | depuis un fil de travail : exécuter `fn` sur le fil de l'interface | socle (`station_core`, file `ui_events` vidée par `_pump_events`) |
| `log_event(texte)` | journal (CSV, journal tournant) puis `show_log_line(texte)` | socle (`station_core`) |
| `report_loop_error(où, exc)` | erreur d'une boucle périodique (1 rappel par minute) | socle (`station_core`) |
| `notify_info(titre, texte)`, `notify_warning(titre, texte)`, `notify_error(titre, texte)` | message à l'opérateur | `messagebox` — Qt : `QMessageBox` |
| `ask_update_when(titre, texte, pending)` | mise à jour : « maintenant », « entre deux cartes » ou rien ; `pending` : une mise à jour attend déjà | `messagebox.askyesnocancel` |
| `ask_yes_no(titre, texte)` | question Oui / Non (vrai si oui) | `messagebox.askyesno` |
| `set_busy_state(actif, texte)` | bandeau « occupé » (scan, QSY…) | `lifecycle` |
| `save_preferences()` | réglages de l'opérateur enregistrés | `operator_profile` |
| `clear_safety_checkpoint()` | sauvegarde de sécurité de la carte en cours effacée | socle (`station_core`) |
| `recording_chart_started()`, `recording_chart_ended(raison)` | enregistrement audio automatique (option `auto_record_var`) | socle (`audio_recording`) |
| `new_install_test(nom)`, `install_compare(ref, nouveau)`, `set_installation(nom, depuis)` | mesure de l'installation, comparaison, montage en place | socle (`install_watch`) |
| `local_forecast(…)`, `local_forecast_block(dossier)` | prévision à terre par l'IA embarquée, et ses lignes pour les bulletins | socle (`local_ai`) |
| `refresh_sector_outlook(force)` | situation et prévision 3-6 h recalculées | socle (`station_core`) |

### Réglages saisis (lecture)

| Méthode / objet | Rôle | Tkinter |
|---|---|---|
| `cat_settings()` / `show_cat_settings(protocol, port, baud, civ)` | réglages CAT saisis par l'opérateur (lecture / remplissage depuis les préférences) | `station_view` |
| `audio_device_selection()` / `select_audio_device(nom)` | entrée audio choisie (« SIMU : … » ou « index: nom ») | `station_view` |
| `operator_observation_form()` | formulaire « Observations locales » (dict) | `station_view` |
| `slant_value()`, `set_slant_value(v)` | pente appliquée à l'image | `station_view` (curseur) |
| options `fft_notch_var`, `tensor_var`, `adapt_bin_var`, `qrn_blanker_var`, `apply_usb_offset`, `zone_var`, `winlink_copy_var`, `sharpness_var`, `dept_overlay_var`, `operator_callsign_var`, `adrasec_var`, `prevent_sleep`, `qsy_policy` | objets à `.get()` / `.set(v)` | variables Tk — sans Tkinter : `core/options.Option` (`default_options()`) |
| `analysis_zone()`, `is_adrasec()`, `winlink_grib_rows(…)`, `winlink_grib_section(…)` | données de l'opérateur (zone, profil ADRASEC, fichiers GRIB) | `georef_tool`, `menus`, `winlink_desk` |
| `rx_step_banner` (facultatif) | bandeau des étapes de réception : `set_step(étape, état, détail, log_transition)` | `ui/reception_banner.py` |

### Affichage demandé par la logique

| Méthode | Rôle |
|---|---|
| `show_log_line(texte)` | ligne du journal affichée |
| `show_recording_state()` | bouton REC d'après l'enregistrement en cours |
| `periodic_view_refresh()` | toutes les 15 s : programme en cours, pente, station en surbrillance, bandeau du poste |
| `save_bulletin_draft()` | brouillon du bulletin enregistré s'il a changé |
| `show_day_night()` | pastille JOUR / NUIT UTC (chien de garde du poste, toutes les 6 s) |
| `show_sector_outlook(nowcast)` | situation et prévision 3-6 h du secteur (bouton « Météo & bulletin ») |
| `show_status(texte, couleur=None)` | ligne d'état |
| `show_update_indicator(info)` | voyant « ⬆ Mise à jour (n) » : `{"behind": n, "subjects": [...]}`, ou None pour le cacher (2.31.2) |
| `show_audio_source(texte)` | titre du spectre BF (source audio) |
| `show_cat_port(port, vitesse)`, `show_com_ports(ports)`, `show_audio_devices(noms, index)` | listes de réglages remplies par la détection automatique |
| `show_option_states()` | boutons des options d'après l'état (P.AMP auto, gain RF auto, conditionneur…) et puces du bandeau |
| `show_decoding_state()` | boutons « Réception WEFAX » d'après `rx_decoding_active` |
| `show_display_mode(mode)` | image affichée (« PROCESSED »…) |
| `show_image_settings()` | réglages d'affichage de l'image d'après l'état (`split_ratio`, `display_mode`, `dept_overlay_var`) |
| `show_adrasec_mode()`, `show_logo()`, `show_bulletin_draft(texte)` | profil ADRASEC, logo et brouillon de l'opérateur rechargés avec ses préférences |
| `show_radio_state(is_rtty, fiabilité, réseau_ok)`, `show_radio_controls()` | poste : fréquence, mode, crans, badge CAT, bandeau VFO |
| `show_auto_button()` | bouton « ⟳ Auto » visible si l'automatisme est suspendu |
| `refresh_station_table()` | table des fréquences WEFAX |
| `show_reception_counter(texte)`, `show_busy_badge(texte, fond, encre)` | état de la réception (ligne, AFC, squelch…) |
| `show_protocol_stage(étape)` | étape APT en cours (PORTEUSE, START, PHASE, IMAGE, STOP, FIN) |
| `show_archive_state(texte)` | carte enregistrée / en mémoire |
| `refresh_image_view()`, `refresh_signal_views()`, `refresh_roi()`, `hide_roi_overlays()` | image, bargraphes et courbe de signal, zone d'intérêt |
| `show_live_view()`, `return_to_live_view()`, `view_idle_check()` | vue en direct / consultation d'archive |
| `restore_displayed_chart()`, `apply_auto_slant(px_par_ligne, confiance)`, `signed_chart(image, heure, raison)` | image restaurée, pente mesurée, cartouche de la carte archivée |
| `warn_operator(texte)` | réglage sous-optimal choisi par l'opérateur (journal + ligne d'état ; socle) |
| `show_weather_report(texte)` | bulletin rédigé |
| `refresh_bulletins_view(scanning_station=None, stations_changed=False)`, `append_bulletin_text(texte)` | fenêtre Bulletins & automatisme |
| `show_teleprinter(…)`, `append_teleprinter(texte)` | téléscripteur RTTY / NAVTEX |
| `refresh_programme_view()`, `refresh_propagation_views()` | programme en cours, table de propagation |
| `show_sources_window(refresh)`, `refresh_sources_window()`, `close_sources_window()` | fenêtre « Programmes : sources officielles » (`ui/sources_window.py`) |
| `show_web_chart(image, titre)` | carte Internet affichée en consultation, avec bandeau (2.17.0 ; état préparé par `load_web_chart`) |
| `show_winlink_session(passerelle ou None)` | bandeau « session Winlink en cours » sur la carte, ou retiré (2.17.0) |

Dossier portable inaccessible au démarrage : `storage/portable.PortableWorkspaceManager.ask_root_folder`
(fonction `(dossier, motif) -> chemin ou None`) est fournie par l'interface (Tkinter :
`app/station_view.ask_portable_root`).

### Services fournis par la logique à l'interface

Depuis 2.17.0, trois mixins de logique supplémentaires servent les deux interfaces : `app/station_actions.py`
(tableau des stations, `tune_station(id)`, `measure_stations(ids)`, mode et plan de réception, export, carte
Internet, recalage et correction de géométrie, `diagnostics_text()`), `app/bulletin_compose.py` (réceptions
archivées, bulletin compilé, statistiques) et `app/winlink_link.py` (passerelles, session, GRIB).

`finish_current_chart(raison)`, `clear_sheet()` (réception), `continue_scan()`, `select_wefax_station(id)`
(scan), `check_audio_passband(mode)`, `sync_radio_view()` (liaison radio), ainsi que les commandes de
l'opérateur (`_toggle_auto_rf_loop`, `_toggle_auto_rf_gain`, `_toggle_rx_decoding`, `_one_click`,
`_apply_optimal_defaults_preset`, `_on_vfo_option(clé)`…), déjà branchées sur les boutons Tkinter.

## 3. Interface Qt (2.16.0 ; toutes les fenêtres en 2.17.0)

`wefax_station/qt/` : `app.py` (`QtStationApp` = mixins de logique + `QtViewMixin` ; fenêtre `StationWindow`),
`view.py` (services de la section 2 en Qt), `widgets.py` (bandeau du poste, image de la carte, thème),
`dialogs.py` (stations, texte, géométrie, aide, à propos, sources officielles), `settings.py` (Réglages en 4
onglets), `bulletins.py` (téléscripteur et bulletins reçus, Météo & bulletin), `winlink.py` (assistant),
`history.py` (historique), `quick_panel.py` (commandes rapides de l'écran principal, 2.18.0), `ham_panel.py`
(façade de transceiver et thème `STYLE_HAM` de la présentation « radioamateur », 2.19.0 ; logo et chute d'eau
`WaterfallWidget` en 2.20.0), `tele_panel.py` (téléscripteur en onglet à côté du journal, 2.20.0 ; le logo de la
façade vient de `face_logo()`, logique de `operator_profile.py`). Toute boîte de
dialogue est ramenée à l'écran (`fit_to_screen`, filtre d'évènements `ScreenFitter`) ; un long message
(`notify_*`) s'ouvre dans une fenêtre à défilement et seule sa première ligne va au journal. Menus dans
`StationWindow.build_menus()` (dont Affichage : panneaux, zoom, présentation « standard » ou « radioamateur »),
une seule fenêtre de chaque sorte ; disposition gardée dans `configuration/interface_qt.json`.
Lancement : `python station_wefax_pro_qt.py` ou `python -m wefax_station.qt`. Ordre de démarrage :
état (`_init_state_*`, `_init_options`, `_init_engine_state`), journal et feuille, programmes et
préférences, espace de l'opérateur, services (`_init_station_services`), puis `start_station_loops()`
(mêmes délais que la version Tkinter).

`outils/essai_qt.py` (repris par l'autotest) lance la station Qt hors écran, vérifie que Tkinter n'est jamais
chargé, que tous les services existent, que les puces et la fermeture fonctionnent, puis rejoue une émission
WEFAX simulée (canal HF) : START, phasage, STOP, carte enregistrée et fidèle à l'originale.

Depuis 2.17.0, l'essai passe aussi chaque fonction des menus hors écran (`exercise_all`) : stations, qualité,
diagnostics, réglages (4 onglets, plan de réception enregistré), export, recalage, copie corrigée, carte
Internet, téléscripteur (bulletin archivé à son NNNN, lecture en français), Météo & bulletin (compilation,
enregistrement, statistiques), rapport en un clic, sources officielles, Winlink (demande GRIB, installation,
GRIB reçus, bandeau de session), aide. Le texte RTTY reçu passe par `arbiter.receive_rtty_text()` (archivage
par bulletin), commun aux deux interfaces : avant la 2.17.0, la version Qt affichait le texte sans l'archiver.

Restent propres à la version Tkinter : outils de pointage à la souris sur la carte (placer la marge, le repère
06/83 et la zone d'analyse, repérage géographique), annotations de carte et analyse assistée du poste météo.

## 4. Règles de chaque étape

Comportement identique, autotest complet au vert, rien de visible ne change ; les anciens noms
(`raw_wefax_img`, `rx_current_line`, `rx_sample_accumulator`…) restent valables comme raccourcis.
