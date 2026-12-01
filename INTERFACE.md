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
| `run_on_ui_thread(fn)` | depuis un fil de travail : exécuter `fn` sur le fil de l'interface | `lifecycle` (file `ui_events`) — Qt : signal |
| `log_event(texte)` | journal (écran, CSV, journal tournant) | `lifecycle` |
| `report_loop_error(où, exc)` | erreur d'une boucle périodique (1 rappel par minute) | `lifecycle` |
| `notify_warning(titre, texte)`, `notify_error(titre, texte)` | message à l'opérateur | `messagebox` — Qt : `QMessageBox` |
| `ask_yes_no(titre, texte)` | question Oui / Non (vrai si oui) | `messagebox.askyesno` |
| `set_busy_state(actif, texte)` | bandeau « occupé » (scan, QSY…) | `lifecycle` |
| `save_preferences()` | réglages de l'opérateur enregistrés | `operator_profile` |
| `clear_safety_checkpoint()` | sauvegarde de sécurité de la carte en cours effacée | `lifecycle` |
| `recording_chart_started()`, `recording_chart_ended(raison)` | enregistrement audio automatique (option) | `recording` |
| `refresh_sector_outlook(force)` | situation et prévision 3-6 h recalculées | `lifecycle` |

### Réglages saisis (lecture)

| Méthode / objet | Rôle | Tkinter |
|---|---|---|
| `cat_settings()` | `{"protocol", "civ", "port", "baud"}` saisis par l'opérateur | `station_view` |
| `audio_device_selection()` | entrée audio choisie (« SIMU : … » ou « index: nom ») | `station_view` |
| `operator_observation_form()` | formulaire « Observations locales » (dict) | `station_view` |
| `slant_value()`, `set_slant_value(v)` | pente appliquée à l'image | `station_view` (curseur) |
| options `fft_notch_var`, `tensor_var`, `adapt_bin_var`, `qrn_blanker_var`, `apply_usb_offset`, `zone_var`, `winlink_copy_var` | objets à `.get()` / `.set(v)` | variables Tk — sans Tkinter : `core/options.Option` (`default_options()`) |
| `analysis_zone()`, `is_adrasec()`, `winlink_grib_rows(…)`, `winlink_grib_section(…)` | données de l'opérateur (zone, profil ADRASEC, fichiers GRIB) | `georef_tool`, `menus`, `winlink_desk` |
| `rx_step_banner` (facultatif) | bandeau des étapes de réception : `set_step(étape, état, détail, log_transition)` | `ui/reception_banner.py` |

### Affichage demandé par la logique

| Méthode | Rôle |
|---|---|
| `show_status(texte, couleur=None)` | ligne d'état |
| `show_audio_source(texte)` | titre du spectre BF (source audio) |
| `show_cat_port(port, vitesse)`, `show_com_ports(ports)`, `show_audio_devices(noms, index)` | listes de réglages remplies par la détection automatique |
| `show_option_states()` | boutons des options d'après l'état (P.AMP auto, gain RF auto, conditionneur…) et puces du bandeau |
| `show_decoding_state()` | boutons « Réception WEFAX » d'après `rx_decoding_active` |
| `show_display_mode(mode)` | image affichée (« PROCESSED »…) |
| `show_radio_state(is_rtty, fiabilité, réseau_ok)`, `show_radio_controls()` | poste : fréquence, mode, crans, badge CAT, bandeau VFO |
| `show_auto_button()` | bouton « ⟳ Auto » visible si l'automatisme est suspendu |
| `refresh_station_table()` | table des fréquences WEFAX |
| `show_reception_counter(texte)`, `show_busy_badge(texte, fond, encre)` | état de la réception (ligne, AFC, squelch…) |
| `show_protocol_stage(étape)` | étape APT en cours (PORTEUSE, START, PHASE, IMAGE, STOP, FIN) |
| `show_archive_state(texte)` | carte enregistrée / en mémoire |
| `refresh_image_view()`, `refresh_signal_views()`, `refresh_roi()`, `hide_roi_overlays()` | image, bargraphes et courbe de signal, zone d'intérêt |
| `show_live_view()`, `return_to_live_view()`, `view_idle_check()` | vue en direct / consultation d'archive |
| `restore_displayed_chart()`, `apply_auto_slant(px_par_ligne, confiance)`, `signed_chart(image, heure, raison)` | image restaurée, pente mesurée, cartouche de la carte archivée |
| `warn_operator(texte)` | réglage sous-optimal choisi par l'opérateur (journal + ligne d'état) |
| `show_weather_report(texte)` | bulletin rédigé |
| `refresh_bulletins_view(scanning_station=None, stations_changed=False)`, `append_bulletin_text(texte)` | fenêtre Bulletins & automatisme |
| `show_teleprinter(…)`, `append_teleprinter(texte)` | téléscripteur RTTY / NAVTEX |
| `refresh_programme_view()`, `refresh_propagation_views()` | programme en cours, table de propagation |
| `show_sources_window(refresh)`, `refresh_sources_window()`, `close_sources_window()` | fenêtre « Programmes : sources officielles » (`ui/sources_window.py`) |

Dossier portable inaccessible au démarrage : `storage/portable.PortableWorkspaceManager.ask_root_folder`
(fonction `(dossier, motif) -> chemin ou None`) est fournie par l'interface (Tkinter :
`app/station_view.ask_portable_root`).

### Services fournis par la logique à l'interface

`finish_current_chart(raison)`, `clear_sheet()` (réception), `continue_scan()`, `select_wefax_station(id)`
(scan), `check_audio_passband(mode)`, `sync_radio_view()` (liaison radio), ainsi que les commandes de
l'opérateur (`_toggle_auto_rf_loop`, `_toggle_auto_rf_gain`, `_toggle_rx_decoding`, `_one_click`,
`_apply_optimal_defaults_preset`, `_on_vfo_option(clé)`…), déjà branchées sur les boutons Tkinter.

## 3. Pour une interface Qt

1. Créer la classe application Qt à partir des mixins de logique ci-dessus et d'un mixin d'affichage Qt qui
   fournit les services de la section 2 (modèle : `app/station_view.py`, 400 lignes).
2. Brancher `call_later` sur `QTimer.singleShot`, `run_on_ui_thread` sur un signal, et appeler la boucle
   `_realtime_rx_and_spectrum_loop` comme sous Tkinter (elle se reprogramme toute seule toutes les 180 ms).
3. Les calculs lourds sont déjà hors du fil de l'interface : aperçu restauré (`core/background.LatestJob`,
   2.15.12), connexion CAT, QSY du scan, veille spectrale et sources officielles (fils de travail).
4. Les fenêtres secondaires (réglages, historique, bulletins, aide, archives, outils d'image) sont de
   l'affichage pur : à refaire en Qt, en appelant les mêmes méthodes de logique.

## 4. Règles de chaque étape

Comportement identique, autotest complet au vert, rien de visible ne change ; les anciens noms
(`raw_wefax_img`, `rx_current_line`, `rx_sample_accumulator`…) restent valables comme raccourcis.
