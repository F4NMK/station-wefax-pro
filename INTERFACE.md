# Contrat entre la logique et l'interface (préparation Qt ou autre)

Objectif : remplacer Tkinter par Qt (ou toute autre interface) sans toucher à la logique. L'interface
**affiche** et **transmet les actions de l'opérateur** ; tout le reste vit dans des objets sans écran,
couverts par l'autotest. Ce document liste ce qui est déjà séparé, ce que l'interface doit fournir, et ce
qui reste à séparer. Mis à jour en 2.15.8.

## 1. Noyau sans interface (réutilisable tel quel)

| Module | Rôle | Entrées → sorties |
|---|---|---|
| `core/wefax_receiver.py` | `LineSlicer` : audio → lignes de durée exacte | `push(audio)`, `next_line(spl)` |
| | `ChartProtocol` : ligne démodulée → **événements** APT | `step(tone, ligne, attente, décodage, position_phasage, …)`, `traced_line(row, ligne)`, `waiting_line(row)` → `[(événement, données)]` |
| | `ListeningClock`, `chart_is_fragment`, `signal_lost_limit` | règles de carte partielle / fin de carte |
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

## 2. Services que l'interface doit fournir à la logique

L'arbitre (`hybrid/arbiter.py`) n'importe plus Tkinter depuis la 2.15.8. Il appelle sur l'objet
application :

| Méthode | Rôle | Tkinter (`app/lifecycle.py`) |
|---|---|---|
| `call_later(ms, fn)` / `cancel_call(h)` | minuterie sur le fil de l'interface | `root.after` |
| `notify_warning(titre, texte)` | avertissement à l'opérateur | `messagebox.showwarning` |
| `log_event(texte)` | journal (écran, CSV, journal tournant) | `lifecycle.log_event` |
| `set_busy_state(actif, texte)` | bandeau « occupé » (scan, QSY…) | `lifecycle` |
| `_sync_ui_from_hardware()` | rafraîchir l'affichage du poste | `radio_link` |
| `_refresh_propagation_views()` | rafraîchir la table de propagation | `reception_plan` |
| `show_teleprinter()`, `append_teleprinter(texte)` | téléscripteur RTTY / NAVTEX | `teleprinter_panel` |

Une Qt `QTimer.singleShot(ms, fn)` remplace `call_later` ; `QMessageBox.warning` remplace
`notify_warning`.

## 3. Ce qui reste à séparer (feuille de route, voir MODULES.md)

* Boucle de réception (`app/reception.py::_rx_decode_step`) : la séquence APT et la découpe sont dans le
  noyau ; restent dans l'interface les fins de carte « sans STOP » (porteuse non modulée, signal perdu,
  structure perdue), l'état d'attente et l'appel du démodulateur. Étape suivante : un `WefaxReceiver` qui
  possède feuille, protocole et démodulateur et émet aussi « ligne tracée », « carte terminée ».
* Restauration en direct et sauvegarde de fin de carte dans un fil de calcul (aujourd'hui sur le fil de
  l'interface : 0,1 s par 25 lignes, 1 à 2 s en fin de carte).
* Automatismes radio : les décisions sont pures, l'application des crans (CAT) passe encore par l'interface.
* L'arbitre appelle encore quelques méthodes internes de l'application (`_finalize_completed_wefax_chart`,
  `_scan_next`, `_reset_blank_rx_sheet`, `_check_audio_passband`…) : à remplacer par le futur `WefaxReceiver`.

## 4. Règles de chaque étape

Comportement identique, autotest complet au vert, rien de visible ne change ; les anciens noms
(`raw_wefax_img`, `rx_current_line`, `rx_sample_accumulator`…) restent valables comme raccourcis.
