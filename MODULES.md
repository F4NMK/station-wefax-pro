# Rôle des modules

## Principe du découpage

* **Bibliothèques sans interface** (`core/`, `radio/`, `dsp/`, `weather/`, `rtty/`, `storage/`) :
  fonctions et classes indépendantes de la fenêtre. Ce sont les meilleurs candidats à la
  validation terrain, car elles évoluent peu.
* **Composants d'interface** (`ui/`) : thème, widgets, bandeau des étapes, aide.
* **Fenêtre principale** (`app/`) : la classe `StationWefaxApp` est composée de « mixins »,
  un par domaine fonctionnel. Une méthode n'est définie qu'une seule fois.
* **Méthodes en étages** : quand l'ancienne version empilait plusieurs couches sur une même
  fonction (ex. fin de carte : 4 couches), les couches sont devenues des méthodes nommées,
  appelées dans le même ordre, dans le même fichier. Exemple (`app/reception.py`) :

  ```
  _finalize_completed_wefax_chart   préparation dossier portable + indexation du document
   └ _finalize_with_banner          étapes STOP / SAUVEGARDE du bandeau
      └ _finalize_geometry_and_save marge + slant automatiques de fin de carte
         └ _save_completed_chart    restauration, signature, PNG + JSON vérifiés
  ```

## Séparation logique / interface (en cours depuis la 2.15.0)

Contrat détaillé entre la logique et l'interface : voir `INTERFACE.md`.

Objectif : Tkinter aujourd'hui, Qt demain, ne font qu'**afficher et transmettre les actions de
l'opérateur**. Toute la logique (réception, protocole, automatismes, planification) vit dans des objets
sans interface, testables sans écran. Règle de chaque étape : comportement identique, autotest complet
au vert, rien de visible ne change.

| Étape | Contenu | État |
|---|---|---|
| 1 | Feuille de réception : `core/chart_sheet.py` (`ChartSheet` : image, confiance, ligne, origine, recadrages, sauts de ligne) | fait (2.15.0) |
| 2 | Protocole APT : `core/apt_protocol.py` (`AptTracker` : START, phasage en cours de carte, STOP) | fait (2.15.0) |
| 3 | Boucle de réception → `core/wefax_receiver.py`. Fait (2.15.7) : règles de fin et de carte partielle (`chart_is_fragment`, `signal_lost_limit`), suivi de l'écoute (`ListeningClock`), découpe de l'audio en lignes (`LineSlicer`), séquence START / phasage / STOP en événements (`ChartProtocol`, 2.15.8), fins de carte sans STOP (`end_by_*`, 2.15.10). L'interface n'exécute plus que des événements (voir INTERFACE.md) ; séquence START / phasage / STOP sous forme d'événements (ligne tracée, carte commencée, carte terminée, message) | fait (2.15.10) |
| 4 | Restauration en direct dans un fil de calcul : `core/background.LatestJob` (un calcul à la fois, résultat appliqué sur le fil de l'interface, résultat périmé ignoré si la feuille a changé). La sauvegarde de fin de carte (1 à 2 s, une fois par carte) reste sur le fil de l'interface | fait (2.15.12) |
| 5 | Archivage d'une carte terminée → `core/chart_archive.py` : nettoyage de la géométrie (`finalize_sheet_geometry`) et écriture des fichiers + fiche JSON (`write_chart_files`) ; restent dans l'interface : curseur de pente, restauration, signature visuelle | fait (2.15.6) |
| 5b | Ordre des scans « une bande après l'autre » : `core/band_order.py` ; historique de qualité par fréquence : `core/reception_history.py` | fait (2.15.3, 2.15.6) |
| 6 | Automatismes radio (P.AMP, gain RF, suivi VFO), scan, veille spectrale, boucle de réception, arbitre et planificateur sans widget ni Tkinter : affichage par services publics (`app/station_view.py`, fenêtre des sources `ui/sources_window.py`), options `core/options.Option`, contrôle automatique `outils/verifier_decoupage.py` (0 écart sur 75 fichiers) | fait (2.15.14) |
| 7 | Interface Qt mince sur ce noyau, en parallèle de Tkinter, même autotest. Fait (2.16.0) : socle commun `app/station_core.py`, cartouche / zone `app/chart_stamp.py`, enregistrement et relecture `app/audio_recording.py`, préférences sans widget ; `wefax_station/qt/` (bandeau du poste, carte, journal, téléscripteur, REC, relecture) ; essai `outils/essai_qt.py`. 2.17.0 : toutes les fenêtres secondaires (menus, réglages, stations, bulletins, Météo & bulletin, Winlink, sources, géométrie, aide, diagnostics), logique commune `app/station_actions.py`, `app/bulletin_compose.py`, `app/winlink_link.py`. Reste : pointage à la souris sur la carte (marge, repère, zone, repérage), annotations | presque fait (2.17.0) |

Les anciens noms (`raw_wefax_img`, `rx_current_line`, `apt_start_hits`…) restent valables dans
l'application : ce sont des raccourcis vers ces objets (`self.sheet`, `self.apt`).

## Fenêtre principale (`wefax_station/app/`)

| Fichier | Domaine |
|---|---|
| `main_window.py` | Composition de la classe et séquence d'initialisation (phases nommées, ordre historique conservé) |
| `lifecycle.py` | Journal unique (affichage, CSV, journal tournant), file d'événements inter-threads, tâches périodiques, fermeture, compilation |
| `layout.py` | Structure de la fenêtre : navigation, bandeau supérieur « cockpit 3 colonnes », zone carte, fenêtres Réglages / Diagnostics |
| `settings_tabs.py` | Onglets Radio, Image & opérateur, Bulletin |
| `styling.py` | Styles ttk et thème sombre des fenêtres |
| `help_system.py` | Aide F1, recherche, infobulles |
| `radio_link.py` | Connexion CAT/CI-V, entrée audio USB, réglages RF, boucle RF automatique, synchronisation de l'affichage radio |
| `scanner.py` | Scan des fréquences WEFAX (QSY, préparation RF vérifiée, mesures, sélection) |
| `reception.py` | Boucle temps réel, décodage (cœur 2.0 inchangé), START / PHASE / STOP, feuille de réception, fin de carte |
| `image_tools.py` | Slant, marge, rotation, filtres de restauration, correction non destructive |
| `canvas_view.py` | Rendu de la carte, pied de page, zoom / déplacement, repère QTH, zone d'analyse |
| `telemetry.py` | Spectre BF, bargraphes de qualité, horaires UTC |
| `archives.py` | Signature des cartes, historique, consultation, logo |
| `weather_desk.py` | Analyse assistée, annotations, bulletin, cartes Internet |
| `operator_profile.py` | Indicatif, espace opérateur, préférences |
| `recording.py` | Enregistrement WAV des réceptions, relecture d'un enregistrement dans la chaîne |
| `reception_plan.py` | Fenêtre « Résultats du dernier scan » (accorder sans rescanner, mesurer la sélection) et onglet Réglages « Plan de réception » | nouveau (2.8) |
| `bulletin_desk.py` | Fenêtre « Météo & bulletin » : réceptions 24 h, bulletin compilé (analyse des bulletins texte en français), statistiques | nouveau (2.8) |
| `georef_tool.py` | Zone d'analyse = case de l'opérateur ; outil de repérage de la carte (3 clics + coordonnées) | nouveau (2.8.2) |
| `responsive.py` | Mise en page adaptative : barre en flux, paliers du tableau de bord, F9 / F11, menu Affichage |
| `teleprinter_panel.py` | Téléscripteur intégré à la fenêtre principale ; fenêtre « À propos » (placée sur la fenêtre principale, 2.9.0) | nouveau (2.8.6) |
| `spectral_watch.py` | Veille spectrale : lecture périodique du spectre de l'IC-705, niveau des stations visibles, message d'arrêt | nouveau (2.8.9), corrigé (2.9.0) |
| `winlink_desk.py` | Assistant Winlink en 3 étapes (passerelle, connexion, GRIB) | nouveau (2.8.7) |

## Modules ajoutés par l'audit du 19/12/2026 (2.28.0 – 2.30.0)

| Module | Rôle |
| --- | --- |
| `core/self_update.py` | mise à jour par Git après la carte en cours, relance par le gardien (code 75) |
| `core/errors.py` | erreurs avalées comptées par endroit (Diagnostics, journal technique) |
| `core/freeze_watch.py` | piles des fils et surveillance de blocage de l'interface (2.41.2) |
| `core/readability.py` | indice de lisibilité (points isolés, fond grisé), étalonnage sur l'avis de l'opérateur |
| `core/winlink_attach.py` | carte réduite en PNG 1 bit sous 30 ko (HF) ou 12 ko (VHF) |
| `propagation/calibration.py` | prévision de propagation étalonnée sur le bilan des cartes reçues |
| `weather/sectors.py` | secteurs ADRASEC : départements (assets/departements.json), zone tracée, GeoJSON |
| `weather/station_meteo.py` | station météo de l'opérateur (Cumulus, Weather Display, JSON), tendance 3 h |
| `weather/essential.py` | l'essentiel du bulletin en dix lignes : un niveau, à terre, en mer, le plus fort, les jours suivants, la confiance |
| `weather/adrasec.py` | rubriques ADRASEC : vigilance, échéances, à terre, par secteur, message Winlink |
| `hybrid/frequency_choice.py` | choix de la fréquence d'une famille (sorti de `arbiter.py`, classe de base de l'arbitre) |
| `radio/second_rx.py` | second récepteur SDR : commande rigctl, entrée audio, décodage d'une copie |
| `app/aprs_watch.py` | veille APRS en VHF avec le poste (capacité HF + VHF et antenne vérifiées) |
| `app/second_receiver.py` | conduite du second récepteur (fréquence sœur, copie fusionnée, APRS continu) |

Interface : depuis la 2.30.0 seule l'interface Qt (`qt/`) est maintenue. Les modules Tkinter (`ui/`, `app/main_window.py`,
`app/layout.py`, `app/canvas_view.py`, `app/settings_tabs.py`, `app/menus.py`…) restent pour `--tk` (outils de pointage sur la
carte) et comme banc d'essai de `outils/autotest.py` ; ils ne reçoivent plus de nouvelles fonctions.

## Bibliothèques

| Fichier | Contenu | Ancien emplacement |
|---|---|---|
| `version.py` | `SOFTWARE_VERSION`, titres, chemins du projet | part01 |
| `deps.py` | pyserial / sounddevice optionnels | part01 |
| `app/station_core.py`, `chart_stamp.py`, `audio_recording.py` | Socle commun sans interface : état, journal, tâches périodiques, préférences, cartouche, zone d'analyse, enregistrement / relecture (2.16.0) | nouveau |
| `app/post_mortem.py` | Arrêts brutaux : marqueur de session, trace faulthandler gardée, santé du processus, cause lue dans le journal de Windows (2.23.2) | nouveau |
| `dsp/fast_psd.py`, `qt/welcome.py` | Spectre de Welch rapide (identique à scipy) ; accueil du premier lancement (indicatif, locator) (2.24.0) | nouveau |
| `dsp/second_pass.py`, `rtty/navtex_merge.py` | Seconde passe WEFAX sur l'audio de la carte (boucle avant + arrière) ; combinaison des rediffusions NAVTEX (2.25.0) | nouveau |
| `dsp/multipath.py` | Échos de propagation : retard et force des deux trajets mesurés dans le son de la carte, trajets séparés, remis à l'heure et additionnés (2.43.0) | nouveau |
| `dsp/mains_noise.py` | Recherche de QRM dans le son de la carte (parasite du secteur, autres rythmes, porteuses fixes) et correction du parasite du secteur (2.44.0) | nouveau |
| `radio/qrm_hunt.py` | Chasse au parasite du secteur : lecture en direct et verdict par appareil (2.46.0) | nouveau |
| `qt/noise_view.py` | Fenêtre unique « Bruit et antenne » : les essais de bruit, un onglet par question (2.48.0) | nouveau |
| `qt/qrm_view.py` | Fenêtre « Parasite du secteur en direct » (2.46.0) | nouveau |
| `dsp/sequence2d.py` | Décodeur à deux dimensions des cartes en noir et blanc : phase de l'onde suivie point par point, aidée des lignes voisines ; preuves (log-cotes) par point (2.52.0) | nouveau |
| `dsp/neighbour_prior.py` | Aide des lignes voisines du décodeur à deux dimensions : poids mesurés sur des cartes nettes (2.54.0) | nouveau |
| `dsp/chart_repeat.py` | Rediffusion d'une même carte reconnue au niveau du bruit, recalée, preuves additionnées (2.52.0) | nouveau |
| `dsp/gap_realign.py` | Suite d'une carte remise en place après une perte de son (2.45.0) | nouveau |
| `dsp/noise_shape.py` | Pente du son du poste, mesurée des deux côtés du signal : S/N juste sur n'importe quelle station (2.47.0) | nouveau |
| `core/chart_job.py` | Seconde passe d'une carte calculée dans un programme séparé, à priorité basse (2.44.0) | nouveau |
| `propagation/model.py`, `propagation/space_weather.py`, `propagation/advisor.py`, `qt/propagation_view.py` | Prévision de propagation : modèle F2 / MUF / absorption, flux solaire, Kp et ionosondes, conseil de fréquence, fenêtre des 24 h (2.26.0) | nouveau |
| `qt/app.py`, `qt/view.py`, `qt/widgets.py`, `qt/dialogs.py`, `qt/settings.py`, `qt/bulletins.py`, `qt/winlink.py`, `qt/history.py` | Interface Qt (PySide6) : 2.16.0, toutes les fenêtres en 2.17.0 | nouveau |
| `qt/quick_panel.py`, `qt/ham_panel.py`, `qt/tele_panel.py` | Commandes rapides (2.18.0) ; façade de transceiver de la présentation « radioamateur » (2.19.0, logo 2.20.0) ; téléscripteur de la fenêtre principale (2.20.0) | nouveau |
| `core/options.py` | `Option` (get / set / observateurs) et liste des réglages lus par la logique (2.15.14) | nouveau |
| `core/background.py` | `LatestJob` : calcul long hors du fil de l'interface, appliqué par `poll()` (2.15.12) | nouveau |
| `core/stations.py` | `WEFAX_STATIONS`, `RTTY_WEATHER_STATIONS`, identification de fréquence | part01, hf_bulletins |
| `core/schedules.py` | Programmes UTC WEFAX (DWD d'après la NOAA, 2.9.0) et bulletins texte, révision des programmes enregistrés, priorité des cartes, prochaines diffusions | part01, part06, part08, hf_bulletins |
| `core/web_charts.py` | Sources Internet des cartes | part01 |
| `core/bulletin_text.py` | Rédaction du bulletin documentaire | part06 |
| `core/chart_sheet.py` | Feuille de réception WEFAX sans interface (2.15.0) | — |
| `core/apt_protocol.py` | Règles START / phasage / STOP sans interface (2.15.0) | — |
| `radio/controller.py` | `UnifiedRadioController` (+ fréquences RTTY, polling CI-V limité à 2 s) | part02 + patch hf_bulletins |
| `radio/yaesu.py` | Commandes CAT Yaesu réception seule : ASCII (FT-991A, FT-891, FT-710, FTDX10/101…) et 5 octets (FT-817/818/857/897), identification du modèle | nouveau (2.8) |
| `radio/rf_verify.py` | `RFVerified705` : écriture + relecture CI-V, liste blanche RX ; P.AMP de référence imposé pendant les scans (2.9.0) | part10 |
| `radio/auto_preamp.py` | P.AMP automatique : essai du cran supérieur, mesure du gain de SNR, retour au réglage de base | nouveau (2.8.8) |
| `radio/scope.py` | Spectre CI-V 27 00 : trames recollées d'une lecture à l'autre (`FrameStream`, 2.9.0), assemblage du balayage, analyse des stations | nouveau (2.8.9) |
| `radio/profiles.py` | Profil de réception unique et justifié (USB-D, 3 kHz, AGC FAST, NR/notch OFF, NB conservé) ; bandes audio utiles par mode | nouveau (2.7) |
| `dsp/engine.py` | `WefaxSignalAndImageEngine` (interface de démodulation, analyse spectrale, restauration) | part03 |
| `dsp/wefax_demod.py` | Démodulateur WEFAX continu : anti-QRN, bande de base, confiance, START/STOP/phasage, AFC, horloge | nouveau (2.7) |
| `dsp/chart_restore.py` | Restauration guidée par la confiance (lignes abîmées réparées verticalement, stries, fond papier, netteté horizontale), recadrage sans repli (`find_wrap_cut`), retrait des lignes vides | nouveau (2.8) |
| `dsp/chart_end.py` | Fin de carte par perte de structure (STOP manqué), ligne de coupe | nouveau (2.11) |
| `dsp/wefax_signature.py` | Reconnaissance d'une carte WEFAX par sa structure (scan) | nouveau (2.7) |
| `dsp/passband.py` | Mesure de la bande passante audio réelle du récepteur | nouveau (2.7) |
| `dsp/scan_diagnostics.py` | `assess_scan_audio` (heuristiques de scan) | part10 |
| `weather/synoptic.py` | `SynopticWeatherAnalysisEngine` | part04 |
| `weather/geometry.py` | `estimate_geometry`, `geostrophic_estimate`, `local_line_axis` | part07 |
| `weather/georef.py` | Transformation pixels <-> lat/lon (affine par moindres carrés), saisie des coordonnées, mémorisation par type de carte | nouveau (2.8.2) |
| `weather/plain_language.py` | Lecture en clair : situation géographique et distance, niveau d'attention, heure de Paris, Beaufort en mots et km/h, état de la mer, conduite à tenir ; bulletins par zones | nouveau (2.8.1) |
| `weather/rtty_parse.py` | Lecture des prévisions ponctuelles DWD (vent, Beaufort, mer, phénomènes) et résumé en français, repérage des avertissements | nouveau (2.8) |
| `weather/reliability.py` | `WeatherReliabilityEstimator` | hf_bulletins |
| `weather/synop.py` | Décodeur SYNOP / navires / bouées (AAXX, BBXX) | nouveau (2.8.7) |
| `weather/grib.py` | Décodeur GRIB 1 sans bibliothèque externe | nouveau (2.8.7) |
| `weather/local_model.py` | IA embarquée : réseau de neurones en numpy, climat des stations voisines, choix des questions (`assets/ia_meteo.npz`) ; `WorldModel` pour les lieux hors de France, climat inconnu (`assets/ia_meteo_monde.npz`, 2.47.0) | nouveau (2.38.0) |
| `weather/local_forecast.py` | Prévision à terre 0-12 h : questions, données reçues, mémoire du lieu, lignes du bulletin | nouveau (2.38.0) |
| `rtty/burst_weight.py` | RTTY : instants de bruit fort (salves du secteur, clics) écartés avant le décodage (2.52.0) | nouveau |
| `rtty/second_reading.py`, `rtty/reread.py`, `rtty/text_corpus.py` | Seconde lecture d'un bulletin reçu, à lire à côté de l'original ; jamais utilisée par la synthèse (2.52.0) | nouveau |
| `weather/edition_merge.py` | Même édition d'un tableau de prévisions reconnue à son contenu, trous comblés (2.52.0) | nouveau |
| `rtty/sequence.py` | RTTY décodé par séquence complète : vraisemblance des deux tonalités, suite de caractères la plus probable | nouveau (2.40.0) |
| `radio/install_test.py` | Essais de l'installation : mesure à réglages fixes, comparaison de deux montages, verdict | nouveau (2.39.0) |
| `app/install_watch.py` | Mémoire des montages et des mesures, suivi continu du signal, zip à envoyer | nouveau (2.39.0) |
| `qt/install_view.py` | Fenêtre « Essais de l'installation » | nouveau (2.39.0) |
| `app/local_ai.py` | Lien entre la station et la prévision locale (réponses, calcul, contrôle périodique) | nouveau (2.38.0) |
| `qt/local_forecast_view.py` | Onglet « Chez vous (IA) » | nouveau (2.38.0) |
| `weather/nowcast.py` | Situation actuelle et prévision 3-6 h du secteur, indice de fiabilité (faits / prévisions reçues / estimation séparés) | nouveau (2.10.0) |
| `winlink/express.py`, `winlink/saildocs.py` | Lecture de l'installation Winlink Express / VARA (sans modification), demandes et réponses Saildocs | nouveau (2.8.7) |
| `rtty/decoder.py` | Façade de réception texte (squelch par validité de trame, AFC, métriques) | hf_bulletins, réécrit (2.7) |
| `rtty/fsk.py` | Démodulateur FSK : filtres adaptés, ATC, contraste des tonalités | nouveau (2.7) |
| `rtty/ita2_async.py` | Décodeur RTTY ITA2 asynchrone | nouveau (2.7) |
| `rtty/sitorb.py` | Décodeur NAVTEX SITOR-B (horloge, 4B/3Y, DX/RX, ZCZC…NNNN, doublons) | nouveau (2.7) |
| `rtty/codes.py` | Tables ITA2 et CCIR 476 (source unique) | nouveau (2.7) |
| `rtty/segmenter.py`, `translator.py` | Découpage des bulletins, traduction hors ligne | hf_bulletins |
| `weather/rtty_repair.py` (`fix_shifted_words`) | Mots tombés dans la rangée des chiffres (LTRS perdu) remis en lettres pour la lecture et la traduction, seulement si le mot obtenu est du vocabulaire météo ; texte brut jamais modifié | 2.23.1 |
| `core/station_clock.py` | Écart d'horloge de chaque émetteur, appris des cartes bien mesurées et appliqué dès la première ligne | nouveau (2.55.0) |
| `weather/two_readings.py` | Décodage direct et seconde lecture d'un bulletin réunis, pour la traduction et la synthèse | nouveau (2.55.0) |
| `aprs/afsk.py`, `ax25.py`, `wx.py` | APRS météo VHF : démodulateur AFSK 1 200 Bd (trois poids du 2 200 Hz, horloge par passages par zéro), trames AX.25 (CRC), relevés météo APRS 1.01 en unités métriques ; hors réception en direct (outil `outils/decoder_aprs.py`) | nouveau (2.23.1) |
| `hybrid/received_charts.py` | Cartes du jour déjà bien reçues : leur rediffusion laisse la place à un bulletin ou à une autre station (2.48.0) | nouveau |
| `hybrid/scheduler.py` | Ordonnancement WEFAX / RTTY / NAVTEX : programmes RTTY réels du DWD, créneaux NAVTEX, décisions (dont carte prioritaire contre bulletin, 2.9.0), table de propagation, nettoyage de la boucle de service | nouveau (2.8) |
| `hybrid/planner.py`, `arbiter.py`, `window.py` | Planification, arbitre WEFAX/RTTY, fenêtre téléscripteur | hf_bulletins |
| `hybrid/official_sources.py` | 2.9.2 — sources officielles : téléchargement borné, PDF, comparaison, programmes acceptés | — |
| `hybrid/observed_programme.py` | 2.9.3 — programme observé : START reçus / créneaux muets, créneaux à vérifier | — |
| `hybrid/bulletin_title.py` | 2.50.1 — bulletin RTTY reconnu à son en-tête (code OMM, titre) : enchaînement quand l'émetteur est en retard | — |
| `hybrid/text_station_health.py` | 2.9.2 — stations NAVTEX / RTTY optionnelles, mise en sommeil automatique | — |
| `storage/atomic.py` | `atomic_png`, `atomic_json` | part06 |
| `storage/layout.py` | Arborescence d'un jour de réception (noms des dossiers, anciens noms lus) | nouveau (2.11) |
| `storage/portable.py` | `PortableWorkspaceManager` | hf_bulletins |
| `storage/recorder.py` | Enregistreur WAV (thread dédié) et lecture WAV | nouveau (2.7) |
| `sim/fake_rigs.py` | Postes Yaesu simulés au niveau du port série (tests sans matériel) | nouveau (2.8) |
| `sim/` | Signaux conformes (WEFAX OMM, ITA2, SITOR-B), canal HF (bruit, Watterson, QRN, accord, ppm), métriques | nouveau (2.7), essais uniquement |
| `ui/theme.py`, `widgets.py` | Thème, infobulles, interrupteurs | part01 |
| `ui/vfo_display.py` | Afficheur façon façade de poste (fréquence 7 segments, indicatif, puces de réglage, S-mètre) | nouveau (2.8) |
| `ui/reception_banner.py` | Bandeau des 7 étapes | reception_banner |
| `ui/help_content.py`, `help_tip.py` | Rubriques d'aide | part08, part09 |
| `ui/placement.py` | Placement des fenêtres annexes et bulles d'aide par rapport à la fenêtre principale (multi-écran, coordonnées négatives) | nouveau (2.9.0) |
| `ui/text_fit.py` | Textes ajustés à une largeur sans couper un élément (ligne « Ensuite », nom de station) | nouveau (2.9.0) |
| `ui/logo.py` | Logo par défaut | part06 |

## Index des méthodes de la fenêtre principale

| Méthode | Fichier |
|---|---|
| `_accept_auto_slant` | `app/image_tools.py` |
| `_add_layout_menu` | `app/responsive.py` |
| `_add_tip` | `app/help_system.py` |
| `analysis_zone` | `app/chart_stamp.py` |
| `_annotate_card` | `app/weather_desk.py` |
| `_annotate_card_window` | `app/weather_desk.py` |
| `append_bulletin_text` | `app/station_view.py` |
| `_append_log_csv` | `app/station_core.py` |
| `_append_log_widget` | `app/lifecycle.py` |
| `append_teleprinter` | `app/teleprinter_panel.py` |
| `_apply_adrasec_mode` | `app/menus.py` |
| `_apply_auto_rf_gain` | `app/radio_link.py` |
| `apply_auto_slant` | `app/station_view.py` |
| `_apply_full_restoration` | `app/image_tools.py` |
| `_apply_operator_change25` | `app/operator_profile.py` |
| `_apply_optimal_defaults_preset` | `app/radio_link.py` |
| `_apply_protocol_event` | `app/reception.py` |
| `_apply_sharpness` | `app/station_core.py` |
| `_apply_slant_and_filters` | `app/image_tools.py` |
| `_apply_slant_and_filters_base` | `app/image_tools.py` |
| `_apply_wefax_bandpass` | `app/station_core.py` |
| `_apply_winlink_copy` | `app/station_core.py` |
| `_apt_alias` | `app/reception.py` |
| `_apt_obj` | `app/reception.py` |
| `ask_yes_no` | `app/lifecycle.py` |
| `_audio_device_key` | `app/reception.py` |
| `audio_device_selection` | `app/station_view.py` |
| `_auto_connect_ic705_audio` | `app/radio_link.py` |
| `_auto_preamp_chart_active` | `app/radio_link.py` |
| `_auto_preamp_snr` | `app/radio_link.py` |
| `_auto_preamp_tick` | `app/radio_link.py` |
| `_auto_record_chart_end` | `app/audio_recording.py` |
| `_auto_record_chart_start` | `app/audio_recording.py` |
| `_auto_rf_gain_obj` | `app/radio_link.py` |
| `_auto_rf_gain_tick` | `app/radio_link.py` |
| `_await_audio_then_scan` | `app/radio_link.py` |
| `_band_ordered_scan_list` | `app/scanner.py` |
| `_bar_help25` | `app/help_system.py` |
| `_begin_consultation` | `app/canvas_view.py` |
| `_build_folder_navigation_bar` | `app/layout.py` |
| `_build_permanent_log_dock` | `app/lifecycle.py` |
| `_build_permanent_top_bar` | `app/layout.py` |
| `_build_permanent_top_bar_base` | `app/layout.py` |
| `_build_right_map_area` | `app/layout.py` |
| `_build_right_map_area_base` | `app/layout.py` |
| `_build_tab_image_and_operator` | `app/settings_tabs.py` |
| `_build_tab_image_and_operator_base` | `app/settings_tabs.py` |
| `_build_tab_plan` | `app/reception_plan.py` |
| `_build_tab_radio` | `app/settings_tabs.py` |
| `_build_tab_weather` | `app/settings_tabs.py` |
| `_build_text_station_frame` | `app/reception_plan.py` |
| `_build_ui` | `app/layout.py` |
| `_bulletin_modified` | `app/weather_desk.py` |
| `call_later` | `app/lifecycle.py` |
| `cancel_call` | `app/lifecycle.py` |
| `_cancel_georef` | `app/georef_tool.py` |
| `_canvas_to_image_coords` | `app/canvas_view.py` |
| `cat_settings` | `app/station_view.py` |
| `_chart_family` | `app/chart_stamp.py` |
| `_chart_programme_meta` | `app/reception.py` |
| `_chart_protocol` | `app/reception.py` |
| `chart_quality` | `app/reception.py` |
| `_check_audio_passband` | `app/radio_link.py` |
| `check_audio_passband` | `app/radio_link.py` |
| `_check_line_jump` | `app/reception.py` |
| `_checkpoint_path` | `app/station_core.py` |
| `_choose_custom_logo` | `app/archives.py` |
| `_clean_ui_label25` | `app/styling.py` |
| `_clear_safety_checkpoint` | `app/station_core.py` |
| `clear_safety_checkpoint` | `app/station_core.py` |
| `clear_sheet` | `app/reception.py` |
| `_clock_store_path` | `app/reception.py` |
| `_close` | `app/lifecycle.py` |
| `_close_audio_stream` | `app/radio_link.py` |
| `close_sources_window` | `app/station_view.py` |
| `close_station` | `app/station_core.py` |
| `_com_signature` | `app/radio_link.py` |
| `_compact_groups` | `app/layout.py` |
| `_compile_exe` | `app/lifecycle.py` |
| `_compose_display_image_base` | `app/canvas_view.py` |
| `_compose_display_image_with_footer` | `app/canvas_view.py` |
| `_connect_serialized` | `app/radio_link.py` |
| `_connection_done` | `app/radio_link.py` |
| `_consultation_idle_check` | `app/canvas_view.py` |
| `continue_scan` | `app/scanner.py` |
| `_copy_bulletin` | `app/weather_desk.py` |
| `_crop_sheet_rows` | `app/reception.py` |
| `_current_mode_label` | `app/audio_recording.py` |
| `_dashboard_tick25` | `app/layout.py` |
| `_desk_compile` | `app/bulletin_desk.py` |
| `_desk_copy` | `app/bulletin_desk.py` |
| `_desk_documents` | `app/bulletin_desk.py` |
| `_desk_fill_stats` | `app/bulletin_desk.py` |
| `_desk_open` | `app/bulletin_desk.py` |
| `_desk_refresh` | `app/bulletin_desk.py` |
| `_desk_save` | `app/bulletin_desk.py` |
| `_desk_toggle` | `app/bulletin_desk.py` |
| `_diag_export_log` | `app/lifecycle.py` |
| `_doc_text` | `app/bulletin_desk.py` |
| `_download_web_weather_chart` | `app/weather_desk.py` |
| `_draft_path` | `app/operator_profile.py` |
| `_draw_permanent_top_signal_curve` | `app/telemetry.py` |
| `_draw_three_quality_bargraphs` | `app/telemetry.py` |
| `_draw_wefax_spectrum` | `app/telemetry.py` |
| `_enumerate_audio_input_devices` | `app/radio_link.py` |
| `_execute_closed_loop_rf_control` | `app/radio_link.py` |
| `_exit_fullscreen` | `app/responsive.py` |
| `_fill_station_tree` | `app/reception_plan.py` |
| `_filter_help25` | `app/help_system.py` |
| `_finalize_completed_wefax_chart` | `app/reception.py` |
| `_finalize_geometry_and_save` | `app/reception.py` |
| `_finalize_with_banner` | `app/reception.py` |
| `finish_current_chart` | `app/reception.py` |
| `_finish_georef` | `app/georef_tool.py` |
| `_finish_scan` | `app/scanner.py` |
| `_fit_programme_text` | `app/telemetry.py` |
| `_fit_window` | `app/layout.py` |
| `_fix_contrast25` | `app/styling.py` |
| `_focused_help25` | `app/help_system.py` |
| `_footer_logo` | `app/chart_stamp.py` |
| `_freeze_heartbeat` | `app/station_core.py` |
| `_freeze_target` | `app/station_core.py` |
| `_freeze_watch_start` | `app/station_core.py` |
| `_general_help` | `app/help_system.py` |
| `_generate_bulletin` | `app/weather_desk.py` |
| `_generate_realistic_test_wefax` | `app/reception.py` |
| `_geometry_dialog` | `app/image_tools.py` |
| `_geometry_window` | `app/image_tools.py` |
| `_georef_click` | `app/georef_tool.py` |
| `_georef_store` | `app/chart_stamp.py` |
| `_get_effective_scale_and_origin` | `app/canvas_view.py` |
| `_give_back_to_auto` | `app/radio_link.py` |
| `_hide_main_canvas_roi_overlays` | `app/canvas_view.py` |
| `hide_roi_overlays` | `app/station_view.py` |
| `_highlight_station` | `app/station_view.py` |
| `_history` | `app/archives.py` |
| `history_quality_text` | `app/reception_plan.py` |
| `_history_window` | `app/archives.py` |
| `_housekeeping` | `app/station_core.py` |
| `_image_to_canvas_coords` | `app/canvas_view.py` |
| `_init_audio_recording` | `app/audio_recording.py` |
| `_init_cockpit_and_help` | `app/main_window.py` |
| `_init_engine_state` | `app/station_core.py` |
| `_init_geometry_tools` | `app/main_window.py` |
| `_init_journal_and_tables` | `app/main_window.py` |
| `_init_main_window` | `app/main_window.py` |
| `_init_operator_workspace_on_startup` | `app/operator_profile.py` |
| `_init_options` | `app/station_core.py` |
| `_init_portable_and_bulletins` | `app/main_window.py` |
| `_init_preferences_and_schedules` | `app/main_window.py` |
| `_init_reception_banner` | `app/main_window.py` |
| `_init_recording` | `app/recording.py` |
| `_init_responsive_layout` | `app/responsive.py` |
| `_init_schedules_and_preferences` | `app/station_core.py` |
| `_init_session_files` | `app/station_core.py` |
| `_init_state_geometry` | `app/station_core.py` |
| `_init_state_help_and_workspace` | `app/station_core.py` |
| `_init_state_reception` | `app/station_core.py` |
| `_init_state_supervision` | `app/station_core.py` |
| `_init_station_services` | `app/station_core.py` |
| `_install_help` | `app/help_system.py` |
| `_install_readability_guard25` | `app/styling.py` |
| `is_adrasec` | `app/chart_stamp.py` |
| `_is_chart_fragment` | `app/reception.py` |
| `_is_weather_or_settings_dialog_open` | `app/canvas_view.py` |
| `_layout_dashboard25` | `app/layout.py` |
| `_layout_dashboard_columns` | `app/responsive.py` |
| `_layout_station_status_complete` | `app/layout.py` |
| `_layout_steps` | `app/responsive.py` |
| `_listening_clock` | `app/reception.py` |
| `_live_chart_in_progress` | `app/canvas_view.py` |
| `_live_recenter_chart` | `app/reception.py` |
| `_live_restore` | `app/reception.py` |
| `_load_clock_calibration` | `app/reception.py` |
| `_load_preferences` | `app/operator_profile.py` |
| `_load_wefax_file` | `app/archives.py` |
| `_lock_phase_from_image` | `app/reception.py` |
| `log_event` | `app/station_core.py` |
| `_log_new_navtex_messages` | `app/reception.py` |
| `_log_scan_order` | `app/scanner.py` |
| `_logo_path` | `app/operator_profile.py` |
| `_luminance25` | `app/styling.py` |
| `_make_flow` | `app/responsive.py` |
| `_make_station_tree` | `app/reception_plan.py` |
| `_mark_banner_step` | `app/reception.py` |
| `_measure_from_tree` | `app/reception_plan.py` |
| `_menu` | `app/menus.py` |
| `_move_qth_and_roi_to` | `app/canvas_view.py` |
| `_note_recording_qsy` | `app/audio_recording.py` |
| `notify_error` | `app/lifecycle.py` |
| `notify_info` | `app/lifecycle.py` |
| `notify_warning` | `app/lifecycle.py` |
| `_nudge_qth_position` | `app/canvas_view.py` |
| `_on_audio_device_selected` | `app/radio_link.py` |
| `_on_canvas_configure` | `app/responsive.py` |
| `_on_canvas_motion` | `app/canvas_view.py` |
| `_on_display_mode_changed` | `app/canvas_view.py` |
| `_on_double_click_zoom` | `app/canvas_view.py` |
| `_on_if_filter_changed` | `app/radio_link.py` |
| `_on_left_down` | `app/canvas_view.py` |
| `_on_left_down_base` | `app/canvas_view.py` |
| `_on_left_up` | `app/canvas_view.py` |
| `_on_manual_hold_changed` | `app/reception_plan.py` |
| `_on_manual_slant_slider` | `app/image_tools.py` |
| `_on_middle_down` | `app/canvas_view.py` |
| `_on_middle_drag` | `app/canvas_view.py` |
| `_on_middle_up` | `app/canvas_view.py` |
| `_on_mouse_wheel` | `app/canvas_view.py` |
| `_on_operator_name_changed25` | `app/operator_profile.py` |
| `_on_right_down` | `app/canvas_view.py` |
| `_on_right_up` | `app/canvas_view.py` |
| `_on_roi_size_slider_changed` | `app/canvas_view.py` |
| `_on_root_configure` | `app/responsive.py` |
| `_on_split_slider_changed` | `app/canvas_view.py` |
| `_on_station_row_clicked` | `app/station_view.py` |
| `_on_vfo_option` | `app/station_core.py` |
| `_one_click` | `app/radio_link.py` |
| `_open_archive` | `app/archives.py` |
| `_open_bulletin_desk` | `app/bulletin_desk.py` |
| `_open_csv` | `app/archives.py` |
| `_open_history_quality` | `app/reception_plan.py` |
| `_open_illustrated_guide` | `app/menus.py` |
| `_open_local` | `app/archives.py` |
| `_open_recordings_dir` | `app/recording.py` |
| `_open_scan_results` | `app/reception_plan.py` |
| `_open_winlink_desk` | `app/winlink_desk.py` |
| `operator_observation_form` | `app/station_view.py` |
| `_opt` | `app/station_core.py` |
| `periodic_view_refresh` | `app/station_view.py` |
| `_periodic_watchdog_tick` | `app/station_core.py` |
| `_polish_all_containers25` | `app/styling.py` |
| `_polish_new_toplevels25` | `app/styling.py` |
| `_poll_live_restore` | `app/reception.py` |
| `_populate_freq_table` | `app/station_view.py` |
| `_prepare_rf` | `app/scanner.py` |
| `_pump_events` | `app/station_core.py` |
| `_radio_hotplug_check` | `app/radio_link.py` |
| `_radio_hotplug_watch` | `app/radio_link.py` |
| `_reactivate_text_station` | `app/reception_plan.py` |
| `_readable_tree25` | `app/styling.py` |
| `_realtime_rx_and_spectrum_loop` | `app/reception.py` |
| `_rebuild_menubar` | `app/menus.py` |
| `_recompute_roi_from_qth` | `app/station_core.py` |
| `recording_chart_ended` | `app/audio_recording.py` |
| `recording_chart_started` | `app/audio_recording.py` |
| `_recordings_dir` | `app/audio_recording.py` |
| `refresh_bulletins_view` | `app/station_view.py` |
| `_refresh_canvas` | `app/canvas_view.py` |
| `_refresh_com_ports_list` | `app/radio_link.py` |
| `refresh_image_view` | `app/station_view.py` |
| `_refresh_logo_preview` | `app/archives.py` |
| `_refresh_plan_next` | `app/reception_plan.py` |
| `_refresh_portaudio` | `app/radio_link.py` |
| `refresh_programme_view` | `app/station_view.py` |
| `refresh_propagation_views` | `app/lifecycle.py` |
| `_refresh_propagation_views` | `app/reception_plan.py` |
| `refresh_roi` | `app/station_core.py` |
| `refresh_sector_outlook` | `app/station_core.py` |
| `refresh_signal_views` | `app/station_view.py` |
| `refresh_sources_window` | `app/station_view.py` |
| `refresh_station_table` | `app/station_view.py` |
| `_refresh_text_station_labels` | `app/reception_plan.py` |
| `_refresh_vfo_now` | `app/station_view.py` |
| `register_report_button` | `app/menus.py` |
| `_register_tip25` | `app/help_system.py` |
| `_relayout` | `app/responsive.py` |
| `_release_manual_hold` | `app/reception_plan.py` |
| `_reload_schedules` | `app/station_core.py` |
| `_remove_logo` | `app/archives.py` |
| `_remove_toolbar_dropdowns` | `app/menus.py` |
| `_render_help25` | `app/help_system.py` |
| `_render_signed_chart` | `app/chart_stamp.py` |
| `_replay_tick` | `app/audio_recording.py` |
| `_replay_wav_dialog` | `app/recording.py` |
| `report_label` | `app/chart_stamp.py` |
| `report_loop_error` | `app/station_core.py` |
| `_report_loop_error` | `app/station_core.py` |
| `_reset_blank_rx_sheet` | `app/reception.py` |
| `_reset_sheet_blank_image` | `app/reception.py` |
| `_reset_sheet_counters` | `app/reception.py` |
| `_reset_sheet_keep_pending_audio` | `app/reception.py` |
| `_reset_sheet_with_banner` | `app/reception.py` |
| `_reset_zoom_pan` | `app/canvas_view.py` |
| `_responsive_toolbar` | `app/layout.py` |
| `restore_displayed_chart` | `app/station_view.py` |
| `_restore_operator_rf_gain` | `app/radio_link.py` |
| `_resume_midchart` | `app/reception.py` |
| `_return_to_live_rx_view` | `app/canvas_view.py` |
| `return_to_live_view` | `app/station_view.py` |
| `_rf_begin_measure` | `app/scanner.py` |
| `_rf_final_complete` | `app/scanner.py` |
| `_rf_final_resume` | `app/scanner.py` |
| `_rf_prepared` | `app/scanner.py` |
| `_roll_confidence` | `app/reception.py` |
| `_rotate` | `app/image_tools.py` |
| `_run_auto_detect_cat_and_audio` | `app/radio_link.py` |
| `_run_auto_margin_and_slant` | `app/image_tools.py` |
| `_run_expert_weather_analysis` | `app/weather_desk.py` |
| `run_on_ui_thread` | `app/station_core.py` |
| `_rx_decode_step` | `app/reception.py` |
| `_rx_loop_with_banner` | `app/reception.py` |
| `_safety_checkpoint` | `app/station_core.py` |
| `_sanitize_operator_folder25` | `app/operator_profile.py` |
| `save_bulletin_draft` | `app/station_view.py` |
| `_save_completed_chart` | `app/reception.py` |
| `_save_draft` | `app/weather_desk.py` |
| `_save_plan_from_ui` | `app/reception_plan.py` |
| `save_preferences` | `app/operator_profile.py` |
| `_save_preferences` | `app/operator_profile.py` |
| `_save_stamped_wefax` | `app/archives.py` |
| `_save_weather_bulletin_manual` | `app/weather_desk.py` |
| `_scan_measure` | `app/scanner.py` |
| `_scan_measure_window` | `app/scanner.py` |
| `_scan_next` | `app/scanner.py` |
| `_scan_next_station` | `app/scanner.py` |
| `_scan_wefax_signature` | `app/scanner.py` |
| `_schedule_relayout` | `app/responsive.py` |
| `_scroll_left` | `app/layout.py` |
| `_sector_outlook_done` | `app/station_core.py` |
| `_sector_outlook_tick` | `app/station_core.py` |
| `select_audio_device` | `app/station_view.py` |
| `_select_help25` | `app/help_system.py` |
| `_select_navigation_tab` | `app/layout.py` |
| `select_wefax_station` | `app/scanner.py` |
| `_set_bulletin` | `app/weather_desk.py` |
| `set_busy_state` | `app/lifecycle.py` |
| `_set_power` | `app/radio_link.py` |
| `_set_rf_preamp` | `app/radio_link.py` |
| `set_slant_value` | `app/station_view.py` |
| `_set_wefax_protocol_stage` | `app/reception.py` |
| `_setup_styles` | `app/styling.py` |
| `_sharpness_mode` | `app/station_core.py` |
| `_sheet_alias` | `app/reception.py` |
| `_sheet_has_wefax_content` | `app/reception.py` |
| `_sheet_obj` | `app/reception.py` |
| `_sheet_token` | `app/reception.py` |
| `_show_about` | `app/teleprinter_panel.py` |
| `show_adrasec_mode` | `app/station_view.py` |
| `show_archive_state` | `app/station_view.py` |
| `show_audio_devices` | `app/station_view.py` |
| `show_audio_source` | `app/station_view.py` |
| `show_auto_button` | `app/station_view.py` |
| `show_bulletin_draft` | `app/station_view.py` |
| `show_busy_badge` | `app/station_view.py` |
| `show_cat_port` | `app/station_view.py` |
| `show_cat_settings` | `app/station_view.py` |
| `show_com_ports` | `app/station_view.py` |
| `_show_completed` | `app/canvas_view.py` |
| `show_day_night` | `app/station_view.py` |
| `show_decoding_state` | `app/station_view.py` |
| `_show_diagnostics` | `app/layout.py` |
| `show_display_mode` | `app/station_view.py` |
| `_show_help25` | `app/help_system.py` |
| `show_image_settings` | `app/station_view.py` |
| `_show_live` | `app/canvas_view.py` |
| `show_live_view` | `app/station_view.py` |
| `show_log_line` | `app/lifecycle.py` |
| `show_logo` | `app/station_view.py` |
| `show_option_states` | `app/station_view.py` |
| `show_protocol_stage` | `app/station_view.py` |
| `show_radio_controls` | `app/station_view.py` |
| `show_radio_state` | `app/station_view.py` |
| `show_reception_counter` | `app/station_view.py` |
| `show_recording_state` | `app/recording.py` |
| `show_sector_outlook` | `app/lifecycle.py` |
| `_show_settings` | `app/layout.py` |
| `show_sources_window` | `app/station_view.py` |
| `show_status` | `app/station_view.py` |
| `show_teleprinter` | `app/teleprinter_panel.py` |
| `show_weather_report` | `app/station_view.py` |
| `show_web_chart` | `app/weather_desk.py` |
| `_signed` | `app/chart_stamp.py` |
| `signed_chart` | `app/chart_stamp.py` |
| `_slant_label` | `app/image_tools.py` |
| `slant_value` | `app/station_view.py` |
| `_slicer` | `app/reception.py` |
| `spectral_best` | `app/spectral_watch.py` |
| `_spectral_can_run` | `app/spectral_watch.py` |
| `spectral_cell` | `app/spectral_watch.py` |
| `_spectral_done` | `app/spectral_watch.py` |
| `spectral_enabled` | `app/spectral_watch.py` |
| `spectral_info` | `app/spectral_watch.py` |
| `_spectral_stations` | `app/spectral_watch.py` |
| `_spectral_tick` | `app/spectral_watch.py` |
| `_spectral_watch_start` | `app/spectral_watch.py` |
| `_spectral_worker` | `app/spectral_watch.py` |
| `_start_georef` | `app/georef_tool.py` |
| `_start_recording` | `app/audio_recording.py` |
| `_start_replay` | `app/audio_recording.py` |
| `_start_scan` | `app/scanner.py` |
| `start_station_loops` | `app/station_core.py` |
| `_startup_cat_autostart` | `app/radio_link.py` |
| `_startup_retry_later` | `app/radio_link.py` |
| `_startup_sources_sync` | `app/station_core.py` |
| `_station_buttons` | `app/reception_plan.py` |
| `_station_rows` | `app/reception_plan.py` |
| `_step_tip` | `app/responsive.py` |
| `_stop_recording` | `app/audio_recording.py` |
| `_stop_replay` | `app/audio_recording.py` |
| `_style_widget_tree25` | `app/styling.py` |
| `_supervisor` | `app/station_core.py` |
| `_switch_operator_workspace25` | `app/operator_profile.py` |
| `_switch_operator_workspace_legacy` | `app/operator_profile.py` |
| `sync_radio_view` | `app/radio_link.py` |
| `_sync_ui_from_hardware` | `app/radio_link.py` |
| `_tick_listening_clock` | `app/reception.py` |
| `_toggle_apt_auto` | `app/reception.py` |
| `_toggle_auto_daynight` | `app/station_view.py` |
| `_toggle_auto_margin_once` | `app/reception.py` |
| `_toggle_auto_rf_gain` | `app/radio_link.py` |
| `_toggle_auto_rf_loop` | `app/radio_link.py` |
| `_toggle_auto_save_png` | `app/reception.py` |
| `_toggle_bin_filter` | `app/image_tools.py` |
| `_toggle_dashboard` | `app/responsive.py` |
| `_toggle_dept_overlay` | `app/canvas_view.py` |
| `_toggle_fft_filter` | `app/image_tools.py` |
| `_toggle_fullscreen` | `app/responsive.py` |
| `_toggle_manual_cat` | `app/radio_link.py` |
| `_toggle_manual_cat_base` | `app/radio_link.py` |
| `_toggle_margin_tool_mode` | `app/image_tools.py` |
| `_toggle_move_qth_mode` | `app/canvas_view.py` |
| `_toggle_qrn_blanker` | `app/reception.py` |
| `_toggle_recording` | `app/audio_recording.py` |
| `_toggle_rf_att` | `app/radio_link.py` |
| `_toggle_roi_mode` | `app/canvas_view.py` |
| `_toggle_rx_decoding` | `app/reception.py` |
| `_toggle_rx_decoding_base` | `app/reception.py` |
| `_toggle_tensor_filter` | `app/image_tools.py` |
| `_toggle_upstream_hf_cond` | `app/reception.py` |
| `_toggle_wefax_bandpass` | `app/station_core.py` |
| `_topic_for25` | `app/help_system.py` |
| `_touch_consultation` | `app/canvas_view.py` |
| `_tp_back_to_charts` | `app/teleprinter_panel.py` |
| `_tp_build` | `app/teleprinter_panel.py` |
| `_track_clock_calibration` | `app/reception.py` |
| `_trigger_carrier_scan` | `app/scanner.py` |
| `_tune_from_tree` | `app/reception_plan.py` |
| `_update_consult_banner` | `app/canvas_view.py` |
| `_update_image_evidence` | `app/reception.py` |
| `_update_programme` | `app/telemetry.py` |
| `_update_programme_local` | `app/telemetry.py` |
| `_update_programme_slots` | `app/telemetry.py` |
| `_update_startup_readiness_banner25` | `app/layout.py` |
| `_update_vfo` | `app/responsive.py` |
| `_validate_margin_shift` | `app/canvas_view.py` |
| `_vfo_follow_tick` | `app/radio_link.py` |
| `_vfo_options` | `app/station_core.py` |
| `vfo_state` | `app/station_core.py` |
| `_view_archive` | `app/archives.py` |
| `view_idle_check` | `app/station_view.py` |
| `_wait_cat` | `app/radio_link.py` |
| `warn_operator` | `app/station_core.py` |
| `_warn_suboptimal_user_action` | `app/station_core.py` |
| `_watch_recording` | `app/audio_recording.py` |
| `_weather_dialog` | `app/weather_desk.py` |
| `_weather_window` | `app/weather_desk.py` |
| `winlink_grib_dir` | `app/winlink_desk.py` |
| `winlink_grib_rows` | `app/winlink_desk.py` |
| `winlink_grib_section` | `app/winlink_desk.py` |
| `winlink_info` | `app/winlink_desk.py` |
| `winlink_poll_gribs` | `app/winlink_desk.py` |
| `winlink_session_end` | `app/winlink_desk.py` |
| `winlink_session_start` | `app/winlink_desk.py` |
| `_wl_banner_finish` | `app/winlink_desk.py` |
| `_wl_card` | `app/winlink_desk.py` |
| `_wl_cfg` | `app/winlink_desk.py` |
| `_wl_cfg_path` | `app/winlink_desk.py` |
| `_wl_connect` | `app/winlink_desk.py` |
| `_wl_dialog` | `app/winlink_desk.py` |
| `_wl_express_running` | `app/winlink_desk.py` |
| `_wl_fill` | `app/winlink_desk.py` |
| `_wl_finish` | `app/winlink_desk.py` |
| `_wl_hide_banner` | `app/winlink_desk.py` |
| `_wl_launch_express` | `app/winlink_desk.py` |
| `_wl_poll_loop` | `app/winlink_desk.py` |
| `_wl_refresh_gw` | `app/winlink_desk.py` |
| `_wl_refresh_identity` | `app/winlink_desk.py` |
| `_wl_save_cfg` | `app/winlink_desk.py` |
| `_wl_selected` | `app/winlink_desk.py` |
| `_wl_show_banner` | `app/winlink_desk.py` |
| `_wl_show_guide` | `app/winlink_desk.py` |
| `_wl_show_install` | `app/winlink_desk.py` |
| `_wl_show_received` | `app/winlink_desk.py` |
| `_wl_show_request` | `app/winlink_desk.py` |
| `_wl_text` | `app/winlink_desk.py` |
| `_wl_update_steps` | `app/winlink_desk.py` |
| `_wrap_main_labels` | `app/layout.py` |
| `_wrap_schedule25` | `app/styling.py` |
| `_zone_box_caption` | `app/georef_tool.py` |
| `_zoom_at_point` | `app/canvas_view.py` |
