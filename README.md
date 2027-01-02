# Station WEFAX PRO

**📖 [Guide illustré](docs/GUIDE.md)** · **[Illustrated guide (English)](docs/GUIDE_EN.md)** ·
[Dernière version](https://github.com/F4NMK/station-wefax-pro/releases/latest) · [Historique des versions](CHANGEMENTS.md)

![Fenêtre principale](docs/img/main.jpg)

Réception automatique des cartes météo **WEFAX** (DWD, Northwood, Athènes…), des bulletins **RTTY** du DWD et des
messages **NAVTEX**, avec un poste HF Icom (CI-V : IC-705, IC-7300, IC-7610, IC-9700…) ou Yaesu (CAT). La station :

* choisit seule la meilleure fréquence de chaque carte (mesures, spectre du poste, historique de vos cartes,
  prévision de propagation étalonnée sur vos réceptions) et ne coupe jamais une carte en cours ;
* archive cartes et bulletins, les traduit en français et rédige un **bulletin de situation** pour votre secteur,
  avec une prévision à court terme et un indice de fiabilité ;
* pour un membre **ADRASEC** : secteur délimité (départements, zone tracée), vigilance officielle recopiée,
  synthèse par échéance (0-6 h, 6-24 h, 1-3 jours), mesures à terre (station météo, APRS, GRIB) et **message
  Winlink prêt** (texte + carte réduite pour la HF ou la VHF).

Tout fonctionne **sans Internet**. Il ne sert qu'aux mises à jour et à la vérification des programmes officiels.

| Depuis | Ce qui améliore les cartes et les bulletins |
| --- | --- |
| 2.55.0 | Cartes désalignées par de petites pertes de son remises en place, horloge de chaque émetteur, mise à jour immédiate, bulletins lus deux fois |
| 2.54.1 | Compilation en .exe et lancement avec un Python portable, installé ou Conda, essayés sur un vrai Windows |
| 2.54.0 | Traits plus sûrs à signal faible, deux cartes collées séparées, trous de son de 3 s évités, bulletin des glaces traduit |
| 2.53.1 | Bulletins mieux traduits, avis en phrases entières avec leur jour, force 7 qui n'est plus lue force 8 |
| 2.53.0 | VFO déplacé par mégarde : bonne fréquence affichée, bouton « Remettre » sans couper la carte |
| 2.52.1 | VFO tourné pendant une carte : chaque partie remise à son accord ; jamais de version redécodée moins nette que la première |
| 2.52 | cartes en noir et blanc redécodées une à quelques minutes après leur fin (phase de l'onde et lignes voisines) ; rediffusions additionnées même au niveau du bruit ; bulletins RTTY moins abîmés par les parasites |
| 2.51 | bulletin météo : l'essentiel en dix lignes, le détail à la demande |
| 2.48 | une carte déjà bien reçue laisse son créneau à une autre ; accordeur mis en BYPASS à la connexion |
| 2.46 | recherche d'un parasite du secteur en direct, un appareil débranché à la fois |

**Essayé en réel** : IC-705 (station F4NMK). Les autres Icom et les Yaesu sont programmés d'après les manuels et vérifiés
au simulateur : un essai de 40 secondes (Réglages › Diagnostics et fichiers › Essai du poste) écrit un rapport à envoyer.

**Le logiciel n'émet jamais** : les commandes d'émission (CI-V 1C et 17, sauf la lecture et l'arrêt de l'accordeur d'antenne, qui n'émettent pas ; et leurs équivalents Yaesu) sont
bloquées par un garde-fou. Winlink transmet par votre propre logiciel (Winlink Express, Pat), quand vous vous
connectez.

Le guide est aussi dans le menu Aide du logiciel (`docs/Guide_Station_WEFAX_PRO.html`, sans Internet). Aide intégrée :
touche F1. *In English: automatic reception of HF weather charts (WEFAX), RTTY and NAVTEX bulletins with an Icom or Yaesu
radio, receive only; the interface is in French, see the [English guide](docs/GUIDE_EN.md).*

## 1. Installation

**Version compilée** : si une archive `station_wefax_pro_X.Y.Z_windows.zip` est jointe à la
[dernière version](https://github.com/F4NMK/station-wefax-pro/releases/latest), la décompresser et lancer
`StationWEFAXPro.exe`. Sinon, la fabriquer (section 7) ou partir des sources.

**Depuis les sources (permet la mise à jour intégrée)** :

1. Python 3.12 ou plus récent, 64 bits (celui de python.org, un Python portable comme WinPython, ou Conda), et Git : dans une invite de commandes
   `winget install --id Git.Git -e --source winget`, ou « Git for Windows » sur https://git-scm.com/download/win
   (GitHub Desktop convient aussi).
2. `git clone https://github.com/F4NMK/station-wefax-pro.git`
3. Dans le dossier : `py -3.13 -m pip install -r requirements.txt -r requirements-qt.txt`. Avec un autre Python, le
   lanceur (section 2) affiche la commande exacte à taper.

## 2. Lancement et mise à jour

* Double-clic sur **`Lancer_Station_WEFAX_PRO.bat`** : il trouve le bon Python et ouvre l'interface (Qt). Un Python
  portable se range dans un dossier voisin ; ailleurs, l'indiquer dans la variable `STATION_WEFAX_PYTHON`.
  Autres possibilités : `py -3.13 station_wefax_pro_qt.py` ou `python -m wefax_station`.
* Au premier lancement, renseigner l'indicatif et la position (locator ou latitude / longitude) : l'accueil le
  demande.
* **Mise à jour** : menu Aide › « Mettre à jour le logiciel », maintenant ou entre deux cartes, à la main ou automatique. La
  station attend que rien ne soit en cours (carte, bulletin, Winlink, veille APRS), fait `git pull`, puis redémarre seule.
  Sans cela : `git pull origin main` entre deux cartes, puis relancer.
* Relance automatique après un plantage (3 fois par heure au plus) ; désactivable par `--sans-relance`.
* L'interface Qt est la seule maintenue. `--tk` ouvre encore l'interface Tkinter historique (secours, outils de
  pointage à la souris sur la carte) ; elle sert aussi de banc d'essai à l'autotest.

## 3. Ce qu'il faut régler une fois

| Où | Quoi |
| --- | --- |
| Réglages › Radio | liaison CAT (auto), entrée audio du poste ; option **second récepteur SDR** |
| Réglages › Opérateur | indicatif, profil ADRASEC, logo, observations, **vigilance officielle**, **station météo** |
| Réglages › Plan de réception | position, **secteur à couvrir** (départements, zone tracée, GeoJSON), bulletins à recevoir, **veille APRS** |
| Bulletins › Assistant Winlink | passerelle, connexion VARA HF (réglée par vous), demande GRIB Saildocs (case « terre ») |

## 4. Options

* **Essais de l'installation** (Réception › Essais) : mesurer le bruit et le signal à réglages fixes, comparer deux
  montages (choke, câble, antenne), repérer une coupure ; suivi continu du signal en CSV. Réception seule.
* **Le temps chez vous (IA)**, onglet du bulletin météo : prévision à terre de 0 à 12 h par un petit modèle embarqué
  (156 Ko, sans Internet), d'après les bulletins reçus et vos réponses à des questions simples. Partout
  entre 60° N et 60° S (plus sûr en France) ; prévision non officielle. Méthode et scores : `outils/ia_meteo/LISEZ-MOI.md`. Données
  d'apprentissage : observations SYNOP de Météo-France 2012-2022, Licence Ouverte (Etalab).
* **Veille APRS en VHF** (144,800 MHz) : stations météo à terre, pendant les silences du programme WEFAX.
  Seulement si le poste reçoit HF et VHF (IC-705, IC-7100, FT-991A, FT-817/818…) et qu'une antenne VHF y est
  déclarée ; essai de réception de 10 min dans le menu Réception. Les messages APRS entendus sont affichés
  (Bulletins › « Messages APRS reçus… ») ; en envoyer demande un autre logiciel : aide F1 › « Messages APRS ».
* **Second récepteur SDR** (SDR++, SDR#, GQRX, sortie vers un câble audio virtuel, commande rigctl facultative) :
  deuxième copie de chaque carte sur une fréquence sœur, fusionnée avec celle du poste, ou veille APRS continue.
* **Essai du réducteur de bruit** du poste (A/B, 2 min, entre deux cartes) et conseils pour la réception de nuit
  sur 80 m : aide F1 › « Réception de nuit ».

## 5. Données

Dossier `StationWEFAXPro` à côté du programme (ou celui indiqué par `portable_root_path.txt`) ; rien n'est écrit
ailleurs. Chaque jour : `cartes` (avec `partielles` et `details`), `bulletins`, `mes_bulletins` (dont `winlink`),
`journaux`, `audio`. Conservation : images et audio 7 jours, fiches des cartes et bulletins reçus 60 jours,
journaux 30 jours, vos bulletins 1 an, quota 1 500 Mo (`configuration/politique_retention.json`).

## 6. Pour les développeurs

```
python outils/test_rapide.py      tests rapides (≈ 1 min, sans fenêtre)
python outils/essai_qt.py         essai hors écran de l'interface Qt
python outils/autotest.py         autotest complet (≈ 25 min ; données de test dans un dossier temporaire)
python outils/verifier_decoupage.py  la logique ne dépend d'aucune interface
python outils/analyse_wav.py FICHIER.wav   analyse hors ligne d'un enregistrement
python outils/banc_hf.py          chaîne de décodage face à des canaux HF simulés
python outils/decoder_aprs.py FICHIER.wav  stations météo APRS d'un enregistrement
python outils/captures.py DOSSIER [JOURNÉE]  captures des fenêtres pour le guide, sans poste
python outils/construire_guide.py reconstruit le guide : HTML, GUIDE.md et GUIDE_EN.md (source : docs/guide_source.html)
```

Chaque envoi sur GitHub est contrôlé (`.github/workflows/controle.yml`) : pyflakes, découpage, tests rapides,
essai Qt, autotest complet. Le rôle de chaque module est décrit dans `MODULES.md`, le contrat entre la logique et
l'interface dans `INTERFACE.md`. Numéro de version : `wefax_station/version.py` uniquement.

```
station_wefax_pro_qt.py   lanceur (station_wefax_pro.py : ancien nom, même effet)
wefax_station/
  app/        logique de la station, par domaine (réception, scan, radio, bulletins, APRS, SDR…)
  qt/         interface Qt          ui/, app/*_view, layout… : interface Tkinter historique
  core/       fréquences, programmes, archives, lisibilité, mise à jour, erreurs comptées
  radio/      CAT Icom / Yaesu, garde-fou d'émission, second récepteur (rigctl)
  dsp/        démodulation WEFAX, seconde passe, fusion de copies
  rtty/       RTTY ITA2, NAVTEX SITOR-B     aprs/  AFSK 1 200 Bd, AX.25, relevés météo
  weather/    lecture des bulletins, secteurs, nowcast, station météo, GRIB, bulletin ADRASEC
  hybrid/     arbitre WEFAX / RTTY, choix de fréquence, programme observé, planificateur
  propagation/ modèle ionosphérique, météo de l'espace, étalonnage sur vos cartes
  storage/    écritures atomiques, espace portable, rétention, enregistreur WAV
  sim/        signaux et canaux HF simulés (essais seulement)
```

## 7. Compilation en .exe (Windows)

Double-cliquer **`Compiler_Station_WEFAX_PRO_exe.bat`** (Python 3.12 ou plus récent, 64 bits, installé ou
portable ; Internet la première fois).
Environnement de compilation séparé (`.venv_compilation`) ; résultat : `dist\station_wefax_pro_X.Y.Z\` et
l'archive `dist\station_wefax_pro_X.Y.Z_windows.zip` à distribuer (guide illustré et logo inclus). Options :
`--sans-zip`, `--propre`.

## 8. Licence, sources et données

**Station WEFAX PRO — © 2026 F4NMK. Sous licence publique de l'Union européenne, EUPL-1.2.**
Le fichier [LICENSE](LICENSE) contient le texte en anglais ; le [texte officiel français](https://interoperable-europe.ec.europa.eu/sites/default/files/custom-page/attachment/eupl_v1.2_fr.pdf) a la même valeur.

En bref (seul le texte de la licence fait foi) : chacun peut utiliser, copier, modifier et distribuer le logiciel. Qui en
distribue une version, modifiée ou non, garde les mentions d'auteur et de licence, signale ses modifications et donne accès
au code source, sous la même licence ou une licence compatible. Le logiciel est fourni en l'état, sans garantie. Il ne
remplace pas les avis officiels (Météo-France, CROSS).

**Ne sont pas couverts par cette licence** : le logo et l'indicatif F4NMK ; les cartes et bulletins reçus, montrés dans le
guide, qui restent à leurs services météo (cartes © Deutscher Wetterdienst) ; les données et bibliothèques ci-dessous.

Bibliothèques, installées à part et sous leurs propres licences : PySide6 (LGPL), NumPy, SciPy et pyserial (BSD), OpenCV
(Apache 2.0), Pillow (MIT-CMU), sounddevice (MIT).

Programmes d'émission : DWD et NOAA (téléchargés et comparés au programme intégré, sur accord de l'opérateur).
Contours des départements : IGN Admin Express COG 2018, via github.com/gregoiredavid/france-geojson, Licence
ouverte Etalab. Prévisions GRIB : Saildocs (modèle GFS), par Winlink. Cartes © Deutscher Wetterdienst.
