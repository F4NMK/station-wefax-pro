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

## 2. Services que l'interface doit fournir à la logique

L'arbitre (`hybrid/arbiter.py`) n'importe plus Tkinter (2.15.8) et n'appelle plus aucune méthode interne
de réception (2.15.10, vérifié par l'autotest). Il appelle sur l'objet application :

| Méthode | Rôle | Tkinter (`app/lifecycle.py`) |
|---|---|---|
| `call_later(ms, fn)` / `cancel_call(h)` | minuterie sur le fil de l'interface | `root.after` |
| `notify_warning(titre, texte)` | avertissement à l'opérateur | `messagebox.showwarning` |
| `log_event(texte)` | journal (écran, CSV, journal tournant) | `lifecycle.log_event` |
| `set_busy_state(actif, texte)` | bandeau « occupé » (scan, QSY…) | `lifecycle` |
| `sync_radio_view()` | rafraîchir l'affichage du poste | `radio_link` |
| `refresh_propagation_views()` | rafraîchir la table de propagation | `reception_plan` |
| `finish_current_chart(raison)` | archiver la carte en cours | `reception` |
| `clear_sheet()` | feuille de réception vierge | `reception` |
| `continue_scan()` | fréquence suivante du scan en cours | `scanner` |
| `check_audio_passband(mode)` | mesure de la bande passante audio du poste | `radio_link` |
| `show_teleprinter()`, `append_teleprinter(texte)` | téléscripteur RTTY / NAVTEX | `teleprinter_panel` |

Une Qt `QTimer.singleShot(ms, fn)` remplace `call_later` ; `QMessageBox.warning` remplace
`notify_warning`.

## 3. Ce qui reste dans l'interface Tkinter (à reprendre tel quel ou à porter)

Toutes les **règles** de réception sont dans le noyau. La boucle `app/reception.py::_rx_decode_step` ne
fait plus qu'enchaîner : lire l'audio → `LineSlicer` → démodulateur → `ChartProtocol` / `end_by_*` →
exécuter les événements → ajouter la ligne à la `ChartSheet` → rafraîchir l'affichage. Pour une nouvelle
interface :

* **Boucle de réception** : environ 150 lignes d'enchaînement à reprendre (minuterie de 180 ms), plus
  l'exécuteur d'événements `_apply_protocol_event` (toutes les actions y sont décrites, section 1).
* **Calculs lourds** : depuis 2.15.12, l'aperçu restauré en direct (0,1 s toutes les 25 lignes) tourne
  dans un fil de travail (`core/background.LatestJob`) : `submit(calcul, appliquer)` prend des copies de
  tableaux, `poll()` (appelé au début de chaque pas de la boucle, sur le fil de l'interface) recopie le
  résultat dans l'aperçu si la feuille n'a pas changé entre-temps (`_sheet_token()`), et relance ici toute
  erreur du calcul (journalisée par `_report_loop_error`). Sous Qt, `poll()` se branche sur un `QTimer` ;
  rien d'autre à changer. Reste sur le fil de l'interface : la sauvegarde de fin de carte (restauration
  complète + fichiers, 1 à 2 s, une fois par carte ; `restore_chart`, `write_chart_files` n'utilisent que
  des tableaux).
* **Puces du bandeau** (2.15.12) : `_vfo_options()` rend `(libellé, actif, clé)` ; un clic appelle
  `_on_vfo_option(clé)` (`auto_rf`, `auto_gain`, `anti_qrm`, `sharpness`), qui bascule l'automatisme et
  enregistre les préférences. Une interface Qt n'a qu'à dessiner ces puces et rappeler cette méthode.
* **Automatismes radio** : décisions pures (`radio/auto_preamp`, `auto_rf_gain`) ; l'envoi des crans au
  poste (CAT) passe par `radio/` et ne dépend pas de l'interface.
* **Fenêtres** : réglages, historique, bulletins, téléscripteur, aide — affichage uniquement.

## 4. Règles de chaque étape

Comportement identique, autotest complet au vert, rien de visible ne change ; les anciens noms
(`raw_wefax_img`, `rx_current_line`, `rx_sample_accumulator`…) restent valables comme raccourcis.
