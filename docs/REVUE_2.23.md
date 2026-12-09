# Revue de Station WEFAX Pro — décembre 2026 (version 2.23.0)

Objet : revoir le code (optimisation, performances), durcir la réception des cartes WEFAX et des bulletins
RTTY / NAVTEX, recenser les autres sources radio de cartes, d'images et de données météo, et moderniser
l'interface. Toutes les mesures ci-dessous ont été faites sur signaux simulés (`outils/banc_hf.py`, canal HF
avec bruit, fading de Watterson, QRN, erreurs d'accord et d'horloge), sans poste réel : elles sont à
confirmer sur l'air.

---

## 1. Ce qui a été corrigé dans la 2.23.0

### 1.1 WEFAX : strie verticale en début de ligne (défaut réel, corrigé)

L'oscillateur local qui ramène le signal en bande de base calculait sa phase à partir d'un compteur
d'échantillons absolu : `exp(-2jπ·f0·k/fs)`. Quand l'AFC modifie `f0` (à chaque ligne de phasage ou de marge
blanche), la phase sautait de plusieurs tours (0,3 Hz × 30 min de réception). Le saut se produisait aussi une
fois par heure, quand le compteur repartait à zéro. Au début de chaque ligne, le filtre de bande de base
mélangeait alors deux phases, ce qui produisait une strie verticale d'une vingtaine de pixels, toujours à la
même colonne de la carte.

* Mesure sur une teinte unie : écart-type des 20 premiers pixels **24 niveaux de gris → 0,15**.
* Phase désormais cumulée (`lo_phase`), indépendante de `f0`.
* Banc WEFAX (corrélation carte reçue / carte émise, 3 tirages) :

| condition | avant | après |
|---|---|---|
| propre | 0,962 | 0,965 |
| SNR 10 dB | 0,865 | **0,885** |
| QRN 15 dB | 0,891 | **0,907** |
| accord +40 Hz | 0,919 | **0,935** |
| autres cas (SNR 3 dB, fadings, flutter, horloge, brouilleur) | identiques | identiques |

### 1.2 RTTY / NAVTEX : accord retrouvé automatiquement (gain le plus important)

Les filtres adaptés ne font que ±1 débit de large (±50 Hz en RTTY DWD, ±100 Hz en NAVTEX), et l'AFC de
suivi n'agissait qu'une fois le squelch ouvert. Une erreur d'accord de 45 Hz suffisait donc à perdre tout le
texte. Ce cas est courant sur l'air : fréquence de liste arrondie, étalonnage du poste, décalage USB mal
compté, station qui dérive.

* Nouvelle **acquisition** quand le squelch est fermé : la paire de tonalités mark / space est cherchée sur
  ±250 Hz du centre nominal, avec un score égal à la plus faible des deux tonalités. Un repos sur mark ou
  une porteuse isolée ne déplace donc rien. L'accord n'est déplacé que si deux évaluations successives
  trouvent la même paire.
* Taux d'erreur caractère (CER), SNR 5 dB :

| cas | avant | après |
|---|---|---|
| RTTY, accord +45 Hz | 84,4 % | **3,6 %** |
| RTTY, accord +60 Hz | 97,1 % | **1,0 %** |
| RTTY, accord −90 Hz | 100 % | **3,6 %** |
| RTTY, accord +60 Hz + horloge 300 ppm | 88,9 % | **2,5 %** |
| NAVTEX, accord −90 Hz | 33,3 % | **0,4 %** |
| RTTY DDH47 (shift 85 Hz), accord −70 Hz | — | 0,0 % |
| bruit seul (aucun signal) | 0 caractère | 0 caractère, accord immobile |

* Aucun autre cas du banc n'a bougé (16 conditions RTTY et 16 NAVTEX comparées avant / après).

### 1.3 Banc NAVTEX faussé (corrigé)

Le signal NAVTEX simulé est centré sur 1 700 Hz, mais le banc le décodait réglé sur 1 900 Hz. Tous les
résultats NAVTEX publiés jusqu'ici mesuraient donc, sans le dire, un désaccord de 200 Hz : le décodeur
s'en sortait en ne lisant qu'une seule des deux tonalités. Le banc est corrigé, et il contient maintenant
les cas « accord +60 Hz », « accord −90 Hz » et « flutter 12 dB ».

### 1.4 Performances

| traitement | mesure | commentaire |
|---|---|---|
| démodulateur WEFAX | 8,8 ms par ligne de 0,5 s à 48 kHz, soit 1,8 % d'un cœur | aucune optimisation nécessaire |
| décodeur RTTY 50 Bd | **5,8 % → 3,5 %** d'un cœur | acquisition comprise |
| décodeur NAVTEX 100 Bd | **5,2 % → 3,7 %** d'un cœur | acquisition comprise |

Deux causes, corrigées :
1. La moyenne glissante sur un bit (filtre adapté) était un filtre RIF de 960 coefficients à 48 kHz. Elle
   est remplacée par une somme cumulée, qui donne le même résultat à 1e-15 près en temps linéaire.
2. Le spectre de 2 s était calculé deux fois par évaluation (suivi et qualité). L'acquisition l'aurait
   calculé une troisième fois : il n'est plus calculé qu'une fois.

### 1.5 Interface Qt

* **Thème complet** : jusqu'ici, seuls les boutons et quelques zones étaient stylés. Les menus, listes
  déroulantes, tableaux, onglets, champs, cases à cocher, barres de défilement, curseurs et barres de
  progression gardaient l'aspect Qt par défaut, surtout dans les fenêtres de réglages. Tout est désormais
  couvert : coins arrondis, contrôles plus hauts (souris ou écran tactile), un seul accent cyan, vraie
  coche dans les cases, barres de défilement fines. Les couleurs sont regroupées dans une palette unique
  (`PALETTE`, `qt/widgets.py`).
* **Rôles de bouton** au lieu de couleurs écrites bouton par bouton : `primary` (bouton *Réception*, vert
  quand la réception tourne ; *Retour au direct*), `warn` (*⟳ Auto*), `success` (fin de session Winlink).
  La présentation « radioamateur » a ses propres équivalents.
* **Position non renseignée** : la pastille ambre de la barre d'état ouvre directement *Réglages › Plan de
  réception*. Une fois la position saisie, un clic sur la ligne du vent prévu ouvre le bulletin météo.
* **Raccourcis** : `Ctrl+K` connexion et meilleure fréquence, `Ctrl+R` réception marche / arrêt, `Ctrl+B`
  bulletin météo, `Ctrl+L` dernière carte. Ils s'ajoutent à F1, F8, F9, F11 et Ctrl + / − / 0.

---

## 2. Points relevés, non traités dans cette version (par priorité)

### Robustesse de la réception

1. **RTTY sous flutter (fading rapide, ~10 Hz)** : CER de 39 à 46 % à 12–20 dB, alors que le NAVTEX reste
   sous 1 %. Essais faits : décision par rapport `(m−s)/(m+s)` (flutter 46 → 24 %, mais fading sélectif
   0,4 → 44 %, écartée) ; mélange 50/50 avec l'ATC (flutter → 17 %, fading moyen 0,4 → 15 %, écartée) ;
   oubli des crêtes en 1,5 bit au lieu de 5 (flutter → 28 %, les autres cas se dégradent un peu).
   Piste : rendre la constante de l'ATC adaptative, en mesurant la vitesse de variation de l'enveloppe.
   Le flutter est surtout fréquent sur les trajets auroraux et de nuit.
2. **WEFAX sous fading moyen (12 dB)** : START reconnu sur 7,3 lignes sur 10, STOP sur 5 sur 10. La règle
   « 2 STOP sur 4 lignes » et la détection sur l'image (2.15.1) rattrapent la plupart des cas. Piste :
   additionner l'amplitude de la raie sur 2 à 3 lignes avant de décider.
3. **Inversion lettres / chiffres ITA2** : un caractère LTRS ou FIGS perdu fausse tout le mot suivant
   (« SEEWETTERBERICHT » devient « 33235934?348:# »). `weather/rtty_repair.py` répare les tableaux de
   prévisions du DWD, mais pas le texte libre. Piste : choisir le décalage le plus probable par mot, avec un
   dictionnaire météo.

### Code et maintenance

4. **Deux interfaces complètes** (`app/` ≈ 14 000 lignes, Tkinter et logique commune mêlées ; `qt/` ≈ 6 000 lignes) : chaque
   évolution est faite deux fois. Recommandation : figer Tkinter (corrections seulement) et faire de Qt la
   référence.
5. **Gros modules** : `hybrid/arbiter.py` (2 375 lignes) et `app/reception.py` (1 571 lignes) mêlent
   plusieurs responsabilités. À découper sur le modèle du chantier « séparation logique / interface »
   (MODULES.md).
6. **Autotest de 7 min 45 s, tout dans un seul fichier** (5 400 lignes). Un jeu rapide (tests DSP et
   analyse de texte, < 30 s) lancé à chaque modification, l'autotest complet avant chaque version, ferait
   gagner beaucoup de temps.
7. **Couleurs écrites en dur** dans les fenêtres Qt (69 appels `setStyleSheet` dans `qt/`, dont 23 dans
   `qt/bulletins.py`). À faire passer progressivement par la palette.
8. **Analyse statique** (ruff, erreurs réelles seulement) : 23 remarques, toutes bénignes (12 imports
   inutilisés, 10 variables inutilisées, 1 f-string sans paramètre). Aucune erreur de syntaxe ni nom
   indéfini.

### Environnement de test (cloud, pas de Windows)

Deux vérifications de l'autotest échouent ici avant comme après les changements : la relecture de la
liste des cartes son (pas de carte son dans le conteneur) et l'essai Qt lancé depuis l'autotest Tkinter
(`IndexError`, propre au conteneur sans écran). Lancé seul, l'essai Qt (`outils/essai_qt.py`) passe. Ces
deux points sont à revérifier sur le PC de la station.

---

## 3. Autres sources radio de données météo

Contexte retenu : une station ADRASEC qui doit fonctionner **sans Internet ni réseau mobile**, avec un
transceiver HF / VHF (IC-705 de référence) et, éventuellement, une clé SDR à 30 €. Pour chaque source :
ce qu'elle apporte, le matériel, l'effort d'intégration dans l'application.

**À vérifier avant tout développement** : fréquences, horaires et identifiants auprès des sources
officielles (programmes NOAA « Worldwide Marine Radiofacsimile Broadcast Schedules », liste NAVTEX de l'OMI
/ GISIS, ALRS volume 3, sites de l'EUMETSAT et de l'OMM). Ce recensement vient de connaissances générales,
pas d'une consultation des programmes à jour.

### 3.1 Avec le matériel actuel (HF / VHF, entrée audio USB)

| Source | Ce qu'elle apporte | Effort | Intérêt |
|---|---|---|---|
| **NAVTEX choisi selon la position** : Corsen (518 kHz anglais, 490 kHz français), Niton, Oostende, Tarifa, Valencia, Cagliari, Roma… | Avis de coup de vent et bulletins côtiers officiels sur **toutes** les côtes françaises. Aujourd'hui l'application ne connaît que la Méditerranée ouest (La Garde, La Maddalena, Cabo la Nao). | **Faible** : le décodeur existe. Il suffit d'une table des stations (position, identifiants, créneaux) et d'un tri par distance au locator (portée ~250–400 milles). | ★★★ |
| **APRS météo** (144,800 MHz FM, AFSK 1 200 Bd) | Observations au sol **en temps réel** des stations météo amateurs voisines : vent, rafales, pression, température, pluie. Passe par les digipeaters radio même sans Internet. Sert à vérifier la frise 0–12 h et le « maintenant » du bulletin. | **Moyen** : démodulateur AFSK, trames AX.25 et analyse du format météo APRS. L'IC-705 reçoit 144,8 MHz en FM, avec le même câble USB. | ★★★ |
| **WEFAX Boston NMF** (4 235 / 6 340,5 / 9 110 / 12 750 kHz) | Cartes de l'Atlantique Nord de l'Ocean Prediction Center (analyses, prévisions 24 à 96 h, vent et vagues). Reçue en Europe surtout la nuit. Utile pour la façade atlantique. | **Faible** : ajouter la station et son programme (même format IOC 576 / 120 lignes par minute). | ★★ |
| **WEFAX Pinneberg 134,2 kHz** (DCF37, onde longue) | Cartes DWD en onde longue, moins sensibles à la propagation ionosphérique. | Faible, si l'émission est toujours en service (à vérifier). | ★ |
| **NAVTEX HF 4 209,5 kHz** | NAVTEX à plus longue portée, quand le 518 kHz n'est pas reçu. | Faible (même décodeur, autre fréquence). | ★ |
| **VOLMET HF** (Shannon 3 413 / 5 505 / 8 957 / 13 264 kHz ; RAF VOLMET) | METAR et TAF des grands aéroports européens, lus en phonie 24 h / 24 : de vraies observations. | **Élevé** : reconnaissance vocale hors ligne (Vosk / Whisper), puis analyse des METAR. Fiabilité à démontrer. | ★★ |
| **Balises NCDXF / IBP** (14,100, 18,110, 21,150, 24,930, 28,200 MHz) | État de la propagation mesuré en direct, pour choisir la meilleure bande WEFAX au lieu de la table de propagation. | Moyen (CW, programme fixe de 3 min). | ★ |

### 3.2 Avec une clé SDR (RTL-SDR ou équivalent) et une antenne adaptée

| Source | Ce qu'elle apporte | Matériel | Intérêt |
|---|---|---|---|
| **Inmarsat-C EGC / SafetyNET** (~1 537–1 545 MHz, satellite géostationnaire) | Bulletins **officiels** du SMDSM pour la METAREA II (Atlantique, Météo-France) et la METAREA III (Méditerranée) : avis de grand frais et de tempête, prévisions du large. Ne dépend d'aucun réseau terrestre. | SDR + antenne patch bande L avec LNA (pas de parabole). Décodeurs existants (Scytale-C…). L'application importerait le texte comme un bulletin NAVTEX. | ★★★ |
| **Meteor-M N2-3 / N2-4, LRPT** (137,1 / 137,9 MHz) | Images satellite visibles et infrarouges de la région, plusieurs passages par jour. | SDR + antenne QFH ou en V. Décodage par SatDump, puis import des images dans les archives (comme une carte). | ★★ |
| **Radiosondes RS41** (400–406 MHz) | Profils verticaux (température, humidité, vent en altitude) des lâchers de Météo-France, deux fois par jour depuis plusieurs stations. Une sonde se reçoit à 200–300 km. | SDR + antenne 400 MHz. radiosonde_auto_rx, puis import des profils. | ★★ |
| **AIS, messages météo** (161,975 / 162,025 MHz, message 8, DAC 001 FI 31) | Vent, pression et état de la mer de certaines bouées et stations côtières. Couverture variable selon les ports. | SDR + antenne VHF marine ; AIS-catcher. | ★ |
| **EUMETCast** (DVB-S2, Ku) | Produits Meteosat complets (images toutes les 15 min, produits dérivés). Satellite, indépendant d'Internet. | Parabole ~80 cm, récepteur DVB-S2, licence EUMETSAT (gratuite pour une partie des données). Investissement et installation fixes. | ★★ (poste fixe) |

### 3.3 Sources à écarter ou en fin de vie

* **NOAA APT (137 MHz)** : les satellites NOAA-15, 18 et 19 ont cessé leurs émissions en 2025. Il n'y a
  plus d'images APT à recevoir.
* **GK-2A LRIT, GOES HRIT** : satellites non visibles de France (GK-2A) ou très bas sur l'horizon
  (GOES-Est) ; parabole nécessaire.
* **DCF77 Meteotime** : données météo chiffrées, sous licence commerciale.
* **France Inter grandes ondes (162 kHz)** : arrêtée ; le bulletin marin n'y est plus diffusé.

### 3.4 Ordre conseillé

1. **NAVTEX selon la position** : peu de code, gain immédiat pour toutes les ADRASEC côtières.
2. **APRS météo** : observations locales en temps réel avec le poste actuel. C'est ce qui manque le plus
   au bulletin « chez vous » (aujourd'hui fondé sur des prévisions et l'observation de l'opérateur).
3. **WEFAX Boston NMF** : couverture atlantique.
4. **Import Inmarsat-C EGC et images Meteor-M** produites par des logiciels SDR existants : l'application
   n'aurait pas à décoder le signal, seulement à ranger et exploiter les fichiers.

---

## 4. Vérifications de la 2.23.0

* `outils/banc_hf.py` (WEFAX, RTTY, NAVTEX) et banc étendu (SNR −5 dB, fading fort 8 dB, flutter,
  QRN 3 dB, accords +45 / +60 / −90 Hz, horloge 300 ppm) : tableaux ci-dessus, avant / après sur le même
  banc corrigé.
* Autotest : nouveau test 2230 (strie WEFAX, RTTY +60 Hz, NAVTEX −90 Hz, bruit seul sans dérive d'accord).
* `outils/essai_qt.py` : interface Qt complète, relecture d'une carte, aucune erreur de boucle.
* Captures des fenêtres (principale, réglages, stations, bulletin) avec le nouveau thème.
* Non vérifié : réception réelle sur l'air, PC Windows, présentation « radioamateur » sur grand écran.
