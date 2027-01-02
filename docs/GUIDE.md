<!-- Fichier produit par outils/construire_guide.py : modifier docs/guide_source.html -->
[English version](GUIDE_EN.md)

# Guide illustré

Réception des cartes météo WEFAX, des bulletins RTTY du DWD et des messages NAVTEX avec un transceiver Icom ou Yaesu, rédaction d'un bulletin pour le secteur de l'opérateur et prévision à 3-6 heures avec indice de fiabilité. Version 2.55.0, décembre 2026.

- [1. Ce que fait le logiciel](#fr-presentation)
- [2. Avertissements et limites](#fr-avertissements)
- [3. Installation et premier démarrage](#fr-installation)
- [4. Raccorder un Icom (IC-705, IC-7300)](#fr-icom)
- [5. Raccorder un Yaesu](#fr-yaesu)
- [6. Les fonctions, par ordre d'importance](#fr-usage)
- [7. Bulletin, prévision 3-6 h et indice de fiabilité](#fr-bulletin)
- [8. ADRASEC : secteur, terre, Winlink](#fr-adrasec)
- [9. Options : APRS en VHF, second récepteur SDR](#fr-options)
- [10. Dépannage](#fr-depannage)

<a id="fr-presentation"></a>

## 1. Ce que fait le logiciel

Station WEFAX PRO écoute des émetteurs météo en ondes courtes et transforme ce qu'il entend en documents datés et archivés :

- **cartes WEFAX** (fac-similé radio) du DWD (Pinneberg, Allemagne), de Northwood (Royaume-Uni) et d'Athènes : analyses de surface, prévisions, vagues ;
- **bulletins RTTY du DWD** : avis de coup de vent, bulletins Méditerranée et Atlantique, observations codées SYNOP / SHIP ;
- **messages NAVTEX** (518 et 490 kHz) de La Maddalena, Cabo la Nao et La Garde ;
- en option, un **GRIB** (modèle GFS) reçu par Winlink.

Un automatisme suit les programmes officiels des émetteurs : il se place sur la bonne fréquence avant chaque carte, part vers un bulletin texte entre deux cartes et revient, sans jamais couper une carte en cours. Tout fonctionne sans Internet ; Internet ne sert qu'à mettre à jour les programmes et à afficher les cartes du site du DWD.

![Fenêtre principale](img/main.jpg)

*Fenêtre principale : bandeau du poste, carte, panneau de droite, journal et téléscripteur. Ici, consultation d'une carte du DWD reçue à la station F4NMK le 30/12/2026 (capture sans poste branché).*

![Schéma](img/schema_chain_fr.svg)

*Chaîne de réception, de l'antenne au bulletin.*

<a id="fr-avertissements"></a>

## 2. Avertissements et limites

> **⚠ Le logiciel n'émet jamais**
>
> Il ne commande que la réception. Les commandes CI-V d'émission (`1C` et `17`) et les commandes d'émission Yaesu sont bloquées par un garde-fou qui ne peut pas être désactivé. Seule exception depuis la 2.48.0 : `1C 01` pour lire l'état de l'accordeur et `1C 01 00` pour l'arrêter, qui n'émettent pas. Pour Winlink, c'est Winlink Express et VARA qui émettent, sous la responsabilité de l'opérateur titulaire d'une licence ; Station WEFAX PRO se contente de libérer le port et la carte son pendant la session.

> **⚠ Ce n'est pas un service météo officiel**
>
> Le bulletin et la prévision à 3-6 h sont établis à partir de ce qui a été reçu, avec ses lacunes de réception. Les avis officiels (Météo-France, CROSS, NAVTEX) font toujours foi. L'**indice de fiabilité** dit ce que l'on sait (fraîcheur, nombre et accord des sources, lisibilité de la réception) ; il ne garantit pas la météo.

| Limite | Ce qu'il faut savoir |
| --- | --- |
| Programmes des émetteurs | Intégrés au logiciel d'après les documents officiels (DWD, NOAA). Ils peuvent changer : comparez-les avec *Bulletins › Programmes : sources officielles*. Le logiciel note aussi le *programme observé* (cartes attendues et jamais vues). |
| Propagation | Les fréquences de jour (13 882,5 kHz DWD, 11 086,5 kHz Northwood) ne passent pas la nuit ; la nuit : 3 855 et 7 880 kHz (DWD), 2 618,5, 4 610 et 8 040 kHz (Northwood). Sans propagation, rien n'est reçu, même avec un bon S-mètre. |
| NAVTEX | 518 et 490 kHz demandent une antenne adaptée aux ondes moyennes ; une antenne HF courte peut ne rien recevoir. Les stations texte muettes sont mises en sommeil automatiquement. |
| Postes | *(testé en réel)* IC-705 (station F4NMK). *(testé sur simulateur seulement)* autres Icom (IC-7300, IC-7610, IC-9700…) et Yaesu : programmés d'après les manuels, à vérifier sur votre poste. |
| Système | Windows 10/11, Python 3.13 64 bits. Les essais ont été faits avec Python 3.13 ; d'autres versions peuvent ne pas avoir toutes les bibliothèques. |
| Archives | Images et audio 7 jours, fiches des cartes et bulletins reçus 60 jours, journaux 30 jours, vos bulletins 1 an ; quota 1 500 Mo (exportez avant si besoin). |

<a id="fr-installation"></a>

## 3. Installation et premier démarrage

1. **Python 3.13 ou 3.12 (64 bits)**, avec « Add Python to PATH » coché, et **Git** (`winget install --id Git.Git -e --source winget`, ou GitHub Desktop).
2. **Copier le logiciel** : `git clone https://github.com/F4NMK/station-wefax-pro.git`, puis dans le dossier créé : `py -3.13 -m pip install -r requirements.txt -r requirements-qt.txt`.
3. **Lancer** : double-clic sur `Lancer_Station_WEFAX_PRO.bat`, qui trouve seul le bon Python, installé, portable (dans un dossier voisin) ou Conda ; s'il manque quelque chose, il dit quoi. Sans Python sur le PC : la version compilée se décompresse et `StationWEFAXPro.exe` se lance directement, mais elle n'a pas la mise à jour intégrée.
4. **Poste allumé et relié**, choisissez **Réception › Démarrer en auto** (<kbd>Ctrl+K</kbd>) : connexion CAT, entrée audio, réglages de réception, recherche de la meilleure fréquence.
5. **Réglages › Opérateur & observations** : indicatif, profil ADRASEC éventuel. **Réglages › Plan de réception** : votre position.

> **Vos données suivent les mises à jour**
>
> Vos données sont dans un dossier séparé, `StationWEFAXPro`, à côté du programme : une mise à jour n'y touche pas. **Mettre à jour** : menu *Aide › Mettre à jour le logiciel*, à la main ou automatiquement ; la station attend la fin de la carte ou du bulletin, puis redémarre seule.
>
> Depuis la 2.11.0, chaque jour compte cinq dossiers : `cartes` (la carte et sa fiche ; `partielles` et `details` pour les cartes incomplètes et les images techniques), `bulletins` (texte original et traduction côte à côte), `mes_bulletins`, `journaux`, `audio`.
>
> **Bouton « Stations »** (écran principal) : si le scan automatique se trompe, choisissez vous-même la station ; le choix est gardé jusqu'à la fin de la carte suivante (bouton orange), « Rendre la main à l'automatique » reprend le fonctionnement normal.
>
> **VFO déplacé par mégarde** : un message donne la bonne fréquence. **↩ Remettre** la rend au poste sans couper la carte en cours ; **Garder** si vous l'avez changée exprès.

> **L'écran : panneaux, zoom, commandes rapides**
>
> - **Bandeau du poste** : fréquence, station, réglages lus sur le poste, programme en cours (▶) et à venir, heure UTC, S-mètre, fiabilité ; au-dessus de l'heure, votre indicatif et votre locator s'ils sont saisis (2.21.1).
> - **Carte** : molette = zoom autour du pointeur, glisser = déplacer, double-clic = carte entière (aussi Ctrl + / Ctrl − / Ctrl 0, et 🔍− 🔍+ ⤢ à droite de la barre de boutons).
> - **Contraste** (panneau IMAGE) : une carte bien reçue garde un rendu doux et fidèle ; les traits ne sont renforcés que si le signal est bruité (2.20.0).
> - **Panneau de droite** (F8) : spectre, télémétrie, quatre puces d'automatismes (AUTO P.AMP/ATT, AUTO GAIN RF, ANTI-QRM, NETTETÉ) et commandes rapides POSTE / IMAGE / STATION. La copie du mode inactif est grisée.
> - **Journal et téléscripteur** : côte à côte dans le bandeau du bas, en deux colonnes (2.21.1, dans les deux présentations ; une ligne RTTY de 69 caractères tient en entier). La séparation se déplace à la souris, et un autre panneau du menu *Affichage* peut s'y ajouter en onglet par glisser-déposer. Téléscripteur : voyant d'état, émetteur, caractères reçus, fiabilité ; ZCZC / NNNN en ambre, avis de tempête en rouge, RYRY et CQ en grisé. Fermés par leur croix, ils se rouvrent par le menu *Affichage*.
> - **Bulletin météo** (bouton 🌦 de la barre, 2.21.0) : premier onglet *L’essentiel* (2.51.0), dix lignes au plus : un seul niveau pour les 24 heures à venir, à terre, en mer, le moment le plus fort, les jours suivants, les avis, une seule confiance. *Tout le détail* ajoute les fiches par zone, les cartes et la qualité de réception. Onglet *Texte à envoyer* (enregistrer, copier, envoyer par Winlink), réceptions à cocher, statistiques.
> - **Les 12 prochaines heures** (2.22.0, deuxième onglet du Bulletin météo) : vent, rafales, mer et phénomènes chez vous à maintenant, +3, +6, +9 et +12 h, lus dans les prévisions par points du DWD reçues en RTTY (interpolation entre échéances et entre points voisins), corrigés par votre observation et la tendance du baromètre. Fiabilité **estimée** puis **mesurée** : chaque prévision est gardée et comparée ensuite à votre observation, à un SYNOP ou navire proche, à défaut à un bulletin plus récent. **Message de secours** de six lignes, à lire en phonie ou à envoyer par Winlink. Valeurs en mer, pas un avis officiel.
> - **⏺ WAV auto** (commandes STATION / SHACK) : enregistre le son de chaque carte en WAV (environ 60 Mo par carte) pour la rejouer ou la re-décoder plus tard. Il n'améliore pas l'image ; désactivé par défaut pour ménager le disque.
> - **Ancienne interface** : `--tk` ouvre encore l'interface Tkinter historique, en secours. Elle n'évolue plus. Ne lancez pas les deux en même temps : elles se disputeraient le poste.
> - **Raccourcis et thème** (2.23.0) : <kbd>Ctrl+K</kbd> connexion et meilleure fréquence, <kbd>Ctrl+R</kbd> réception des cartes marche / arrêt, <kbd>Ctrl+B</kbd> bulletin météo, <kbd>Ctrl+L</kbd> dernière carte. Le bouton *Réception* est l'action principale (bleu, vert quand la réception tourne). Tant que la position n'est pas saisie, la pastille ambre « 📍 Position non renseignée » de la barre d'état ouvre directement le bon onglet des réglages ; ensuite, un clic sur la ligne du vent prévu ouvre le bulletin météo.
> - **RTTY et NAVTEX : accord retrouvé seul** (2.23.0) : une erreur d'accord jusqu'à ±250 Hz (fréquence de liste approximative, poste mal étalonné) est corrigée automatiquement avant le début du texte ; auparavant, 45 Hz d'écart suffisaient à perdre tout un bulletin RTTY.
> - **Seconde lecture** (2.52.0) : quand on ouvre un bulletin archivé, une seconde lecture suit l'original. Minuscule : lettre retrouvée par le contexte ; ¤ : signe illisible. Elle sert à lire, la synthèse météo ne l'utilise pas. Un tableau rediffusé comble les trous de la réception précédente ; l'origine est écrite dans les sources du bulletin.
> - **RTTY sous fading rapide, mots décalés** (2.23.1) : sous flutter, le décodeur RTTY passe seul sur une décision insensible au niveau (environ un tiers de caractères perdus en moins) ; un mot tombé dans la rangée des chiffres (`)92` au lieu de `LOW`) est relu en lettres pour la lecture et la traduction, le texte brut n'est jamais modifié. APRS météo (VHF) : `outils/decoder_aprs.py` lit les stations météo entendues dans un enregistrement WAV.
> - **Mode MANUEL et pause** (2.21.3) : annoncés en tête du bandeau avec l'heure du retour ; sans action de l'opérateur pendant 60 min, retour automatique au mode HYBRIDE. Les listes déroulantes ne réagissent plus à la molette (elle fait défiler le panneau) : on choisit d'un clic.
> - **Petits écrans** : aucune fenêtre ne dépasse l'écran, la barre de boutons s'abrège (bulle = libellé complet), les boutons des fenêtres passent à la ligne, les longs messages défilent.

> **Affichage condensé (Affichage › Affichage condensé, F7)**
>
> Écran allégé, dans les deux présentations ; tout reste dans les menus. Barre d’outils réduite à Réception, « Cartes » (historique, dernière carte, dossier) et Bulletin météo. Journal sans les lignes techniques, qui restent dans le CSV. Téléscripteur affiché seulement pendant un bulletin texte (et 5 min après). Une seule ligne de qualité, celle du mode en cours ; P.AMP et ATT grisés quand l’automatisme les règle. En présentation radioamateur sur grand écran : spectre, chute d’eau et mesures dans l’afficheur du haut ; puces P.AMP, FIL et ATT cliquables.

> **Présentation « Radioamateur » (Affichage › Présentation)**
>
> La fenêtre prend l'aspect de la façade d'un transceiver : afficheur ambré à segments avec la QRG en MHz (`3.855.00`), annonciateurs du poste (mode, filtre, AGC, P.AMP, ATT, CAT), voyants RX / TX — **TX reste toujours éteint**, le logiciel n'émet jamais —, S-mètre à barreaux S1…S9 +20 +40 +60, bande, QTH (locator), heure en Z, indicatif (« SWL » s'il n'est pas renseigné), logo de l'opérateur ou de son ADRASEC (fichier chargé dans Réglages › Opérateur), et une chute d'eau (waterfall) du spectre audio, dans l'afficheur sur un grand écran. Le vocabulaire suit le trafic : QRG, QRV, copie, TRX, SHACK. La présentation Standard reste celle par défaut ; le fonctionnement est identique.

![Présentation radioamateur](img/qt_radioamateur.jpg)

*Présentation « Radioamateur » : façade de transceiver, même carte (capture sans poste branché).*

<a id="fr-icom"></a>

## 4. Raccorder un Icom (IC-705, IC-7300, IC-7610, IC-9700…)

![Schéma](img/schema_icom_fr.svg)

*Un seul câble USB transporte la commande CI-V et l'audio de réception.*

### IC-705  *(testé en réel)*

1. Installez le pilote USB Icom ; Windows crée « IC-705 Serial Port A (CI-V) » (port COM) et une carte son « USB Audio CODEC ».
2. Sur le poste : `SET › Connectors › USB AF/IF Output` : **Output Select = AF**, **AF Output Level ≈ 50 %** (valeur d'usine), **AF SQL = OFF (Open)**.
3. `SET › Connectors › CI-V` : **CI-V Address = A4** (valeur d'usine), **CI-V USB Echo Back = OFF**.
4. Le logiciel trouve seul le port et la vitesse (19 200 bauds par exemple) et applique le profil de réception : **USB-D, FIL1, AGC MID pour les cartes et FAST pour les bulletins, NR et notch coupés**, fréquence de cadran décalée de −1,9 kHz.
5. Entrée audio dans le logiciel : « Microphone (USB Audio CODEC) », 44 100 Hz.

### IC-7300  *(simulateur seulement)*

- `SET › Connectors` : **ACC/USB Output Select = AF**, **ACC/USB AF Output Level ≈ 50 %**, **CI-V USB Port = Unlink from [REMOTE]**, **CI-V USB Baud Rate = 19200** (ou Auto), **CI-V Address = 94** (valeur d'usine).
- Rien à saisir : depuis la 2.21.2, la détection automatique essaie aussi les adresses d'usine des Icom récents (IC-7300 94, IC-7610 98, IC-9700 A2, IC-905 AC, IC-7100 88, IC-7851 8E, IC-7600 7A). Une adresse modifiée sur le poste se saisit dans le champ CI-V de *Réglages › Radio*.

### Autres Icom  *(simulateur seulement)*

IC-7610, IC-9700, IC-905, IC-7100, IC-7851, IC-7600 et autres postes CI-V : mêmes commandes de réception. Réglages du poste : sortie audio USB (ou ACC) = AF, niveau ≈ 50 %, **CI-V USB Port = Unlink from [REMOTE]**. Le modèle reconnu (d'après l'adresse CI-V) s'affiche dans le journal. Les postes les plus anciens n'ont pas de mode DATA en CI-V : ils restent en USB, ce qui suffit en réception si l'audio arrive par l'USB ou la prise arrière. Veille spectrale par l'écran du poste : modèles qui transmettent leur spectre en CI-V seulement (IC-705, IC-7300, IC-7610, IC-9700, IC-905).

![Réglages radio](img/radio.jpg)

*Réglages › Radio : connexion, préampli, filtre, choix des émetteurs.*

<a id="fr-yaesu"></a>

## 5. Raccorder un Yaesu  *(simulateur seulement)*

![Schéma](img/schema_yaesu_fr.svg)

*Postes récents : un câble USB (CAT + audio). FT-817/818/857/897 : câble CAT et interface audio séparée.*

| Modèles | Liaison | Réglages à faire une fois sur le poste |
| --- | --- | --- |
| FT-991 / 991A, FT-891, FT-710, FTDX10, FTDX101D/MP | USB : port COM CAT (sur ces postes, le port « Enhanced » du pilote Silicon Labs ; le port « Standard », réservé au PTT, n'est jamais ouvert) et carte son USB | Mode DATA (DATA-USB) avec audio vers l'USB, niveau de sortie USB vers le PC ≈ 50 %. Le logiciel ouvre le filtre à 3 000 Hz (500 Hz par défaut en DATA). Vitesse CAT : 38 400 bauds de préférence (le logiciel essaie aussi 4 800, 9 600, 19 200). |
| FT-450D, FT-950, FT-2000, FTDX3000, FTDX5000 | Câble CAT série + interface audio | Idem ; le nom exact du menu DATA dépend du modèle. **CAT RTS = DISABLE** si le poste ne répond pas. FT-450 : WIDTH à régler à la main au plus large. |
| FT-817 / 818, FT-857, FT-897 | Câble CAT (protocole à trames de 5 octets) + interface audio externe (le poste n'a pas de carte son) | DIG MODE = USER-U. |

Le logiciel envoie seulement : fréquence, mode DATA-USB, AGC, réducteur de bruit et notch coupés, préampli / atténuateur, lecture du S-mètre et de l'identifiant du poste. Depuis la 2.21.2, c'est une **liste blanche** : toute autre commande (émission, VOX, break-in, accord d'antenne, écriture de menu, écriture d'EEPROM sur FT-817) est refusée avant d'atteindre le poste.

**Accordeur d'antenne (2.48.0, Icom)** : à chaque connexion, un accordeur en marche est mis à l'arrêt (BYPASS) pour la réception. **Remettez-le en service avant d'émettre** : appui bref sur TUNER. *Réglages › Radio* pour couper cette option. Un accordeur éteint ou non commandé par le poste se met en BYPASS à la main.

**Carte déjà bien reçue (2.48.0)** : sa rediffusion laisse la place à un bulletin ou à une carte de Northwood, si elle a été reçue complète avec une lisibilité d'au moins 85 sur 100. Une carte abîmée ou incomplète est toujours reprise, puis fusionnée.

**Carte redécodée après coup (2.52.0)** : une à quelques minutes après la fin d'une carte en noir et blanc, une version plus nette remplace celle de l'écran (fichier *_2e_passe* ; l'originale reste dans l'historique). Le calcul suit la phase de l'onde et s'aide des lignes voisines. Le gain est surtout visible sur les cartes faibles. Un chiffre qui reste douteux sur l'image se vérifie sur l'original. Si la même carte est rediffusée, les deux réceptions sont additionnées, même au niveau du bruit.

**« Station muette » (2.49.1)** : certains émetteurs, comme Northwood, coupent leur porteuse entre deux cartes. Il n'y a alors rien à noter : ni bruit, ni qualité, ni stabilité. Le S-mètre montre le bruit de fond de votre antenne. « Rien entendu » veut dire qu'une carte devrait être en cours et que rien n'arrive.

**Temps morts (2.49.0)** : quand le DWD n'a rien à émettre et qu'aucun bulletin choisi n'est proche, le poste va écouter la carte de Northwood qui commence, puis revient avant la carte suivante du DWD.

**Antenne, câble, choke : mesurer et comparer (2.39.0)** : *Réception › Essais › Bruit et antenne*, onglet 1. Cette fenêtre réunit tous les essais de bruit (2.48.0). Nommez le montage en place, mesurez (environ 1 min 30, entre deux cartes), changez une seule chose, mesurez de nouveau. La mesure garde toujours les mêmes réglages et relève le bruit sur 21 fréquences libres, puis le signal de cinq émetteurs du DWD. Le logiciel dit si le gain est réel (le bruit baisse, les stations tiennent), si c'est une simple perte, un parasite nouveau, l'effet du fading ou une coupure. Les cartes déjà reçues et un suivi continu du signal sont rangés par montage. dB indicatifs : l'échelle d'un S-mètre n'est pas étalonnée.

**Parasite du secteur en direct (2.46.0)** : même fenêtre, onglet 2. Il montre la hauteur du parasite toutes les 4,5 secondes. Débranchez un appareil, attendez, rebranchez : le logiciel ne désigne un coupable que si le parasite tombe puis revient. Réception seule, sans Internet.

**Premier contact avec votre poste (2.35.0)** : *Réglages › Diagnostics et fichiers › Essai du poste*. En 40 secondes, réception seule, il vérifie fréquences, mode, filtre, préampli, atténuateur, S-mètre, bruit de chaque fréquence et audio, puis écrit un rapport à envoyer à F4NMK si votre poste n'est pas un IC-705. Vos réglages de départ (fréquence, préampli, atténuateur) sont remis à la fin.

**Sans liaison CAT** (autre marque, récepteur SDR) : la réception reste possible en accordant le poste à la main en USB, 1,9 kHz sous la fréquence affichée ; les changements de fréquence automatiques sont alors impossibles.

<a id="fr-usage"></a>

## 6. Les fonctions, par ordre d'importance

### 1. Démarrer en auto

Menu *Réception › Démarrer en auto* (<kbd>Ctrl+K</kbd>). Cette commande connecte le poste et l'audio, applique le profil de réception, cherche la meilleure fréquence des cartes puis laisse l'automatisme suivre le programme. **C'est le seul geste indispensable.** Mode *Hybride* recommandé (cartes + bulletins planifiés) ; *Réception › Mode de réception* propose aussi « cartes seulement », « bulletins seulement » ou « manuel ».

### 2. Lire l'écran principal

![Afficheur du poste](img/vfo.jpg)

*Afficheur du poste : service et cadence, fréquence publiée de la station, indicatif, réglages du poste, horloge UTC (bleu pâle), S-mètre, fiabilité du signal. Les programmes des émetteurs sont tous en UTC.*

Dans le panneau de droite, les **puces d'automatismes** (contour cyan = actif, gris = coupé) **se cliquent** pour activer ou couper l'option : **AUTO P.AMP/ATT** (préampli et atténuateur choisis par la mesure, essais vérifiés pour que le fading ne passe pas pour un gain), **AUTO GAIN RF** (Icom, jamais au-dessus de votre réglage), **ANTI-QRM** (automatique : le filtre ne s'engage que si une station voisine forte déborde sur la carte ; il ne peut rien contre un bruit), **NETTETÉ** (AUTO → DÉTAIL → ROBUSTE à chaque clic). Sur un écran étroit, les libellés s'abrègent (P.AMP/ATT, GAIN RF, QRM, NET.). Les autres réglages restent dans les menus.

![Télémétrie](img/telemetry.jpg)

*Panneau de droite : spectre audio, télémétrie (niveau RF, bande, pic, qualité, stabilité), automatismes et commandes rapides. L'étape de la carte en cours (attente, START, phasage, tracé, STOP) se lit dans la barre d'état.*

### 3. Météo & bulletin

La barre d'état porte en permanence l'aperçu du secteur à 3-6 h : niveau d'attention (vert, jaune, orange, rouge) et indice de fiabilité, recalculés toutes les 10 minutes et après chaque bulletin reçu. Cliquez dessus, ou sur le bouton **Météo**, pour ouvrir le bulletin (section 7).

### 4. Les cartes reçues

*Cartes › Dernière carte reçue* et *Historique…*. Une carte consultée s'affiche sous un bandeau orange **« Consultation »** avec le bouton **Retour au direct** ; si une carte arrive pendant ce temps, l'affichage revient seul au direct après 90 s sans action. Une carte incomplète (prise en cours de route, ou signal perdu avant la moitié) est rangée dans `cartes/partielles`. Chaque carte est archivée avec son cartouche signé et une fiche JSON (station, heure, carte du programme, qualité) ; l'image décodée et la carte de confiance vont dans `cartes/details`, une copie compacte pour Winlink dans `cartes/winlink`.

![Carte DWD reçue](img/carte_dwd.jpg)

*Carte de pression prévue reçue du DWD (DDK3, 7 880 kHz) le 30/12/2026, avec le cartouche du logiciel.*

### 5. Téléscripteur RTTY / NAVTEX

![Téléscripteur](img/teleprinter.jpg)

*Texte reçu tel quel à gauche, traduction et résumé en français à droite ; liste des bulletins archivés sur 24 h.*

### 6. Opérateur et observations locales

![Observations](img/operateur.jpg)

*Réglages › Opérateur & observations : indicatif, secteur, profil ADRASEC, et observation datée (pression, tendance sur 3 h, vent, mer, ciel). L'observation entre dans la prévision à 3-6 h et dans son indice.*

### 7. Plan de réception

**Position de la station** (à faire une fois) : votre locator (JN33AN) ou latitude / longitude, ou le centre de la zone que vous devez couvrir, et le rayon. Le temps « chez vous », la frise des 12 prochaines heures et le message de secours sont calculés pour ce point ; sans lui, rien n'est calculé et l'écran affiche « 📍 Position non renseignée » — l'application n'a aucune position par défaut.

*Réglages › Plan de réception* : catégories de bulletins à recevoir, programmes DWD (anglais / allemand), stations NAVTEX ; une station texte muette plusieurs fois de suite est mise en sommeil et réessayée plus tard.

![Plan de réception](img/plan.jpg)

*Plan de réception et stations texte.*

### 8. Fréquences et scan

![Fréquences](img/scan.jpg)

*Dernière mesure de chaque fréquence ; « Accorder sur la sélection » place le poste sur une station sans nouveau scan.*

Les scans visitent les fréquences **une bande après l'autre** (la bande du poste d'abord), WEFAX et RTTY ensemble, pour ménager les commutateurs du poste. Le choix d'une fréquence s'appuie sur **l'historique de vos propres cartes** (qualité par fréquence et par heure : *Réception › Qualité des cartes par fréquence et par heure*) : il s'adapte à votre lieu, votre antenne et la saison.

### 9. Programmes : sources officielles

*Bulletins › Programmes : sources officielles* : télécharge les documents du DWD et de la NOAA, les compare au programme intégré et vous laisse accepter ou refuser un changement. Sans Internet, le programme intégré reste utilisé.

### 10. Winlink (GRIB)

![Winlink](img/winlink.jpg)

*Assistant Winlink en trois étapes : choisir une passerelle, se connecter (Winlink Express et VARA, que vous réglez vous-même), revenir à la météo. Un GRIB reçu de moins de 36 h entre dans le bulletin.*

### 11. Enregistrement audio et rejeu

*Réception › Enregistrement audio* : enregistrer chaque carte (START → fin) et rejouer un WAV dans le décodeur, pour réessayer un autre réglage d'image. Depuis la 2.52.0, aucun son n'est gardé d'office : cochez *Garder le son des cartes archivées* dans ce menu si vous en avez besoin (les 12 dernières cartes, environ 13 Mo pour 10 min).

### 12. Diagnostics, journal, aide

<kbd>F1</kbd> : aide intégrée avec recherche. *Réglages › Diagnostics et fichiers* et *Ouvrir le journal (CSV)* : tout ce que fait l'automatisme est daté et expliqué. <kbd>F9</kbd> replie le tableau de bord, <kbd>F11</kbd> plein écran.

![Aide](img/aide.jpg)

*Aide intégrée (F1).*

<a id="fr-bulletin"></a>

## 7. Bulletin, prévision 3-6 h et indice de fiabilité

![Bulletin](img/bulletin.jpg)

*Bulletin météo, onglet « L'essentiel », pour une position prise en exemple en Manche : bulletins réellement reçus le 30/12/2026.*

La fenêtre a six onglets : **L'essentiel**, **Les 12 prochaines heures**, **Chez vous (IA)**, **Texte à envoyer** (modifiable, à copier, enregistrer ou envoyer par Winlink), **Réceptions (24 h)** (à inclure ou exclure) et **Statistiques**. Le bloc **« Situation actuelle et prévision à 3-6 h »** sépare toujours :

- **les faits** : observations SYNOP / SHIP reçues près du secteur (avec leur âge), votre observation, la prévision officielle en vigueur, la dernière carte d'analyse ;
- **la prévision reçue** pour la période (bulletin texte, modèle GRIB) et les avis de coup de vent ;
- **l'estimation** déduite : évolution du vent, ce qu'annonce la tendance barométrique.

| Tendance sur 3 h | Ce qu'elle annonce en général |
| --- | --- |
| stationnaire (&lt; 0,1 hPa), lente (0,1 à 1,5) | pas d'évolution marquée |
| baisse 1,6 à 3,5 hPa | dégradation possible, vent en hausse |
| baisse rapide 3,6 à 6 hPa | renforcement du vent probable dans les 3 à 6 h |
| baisse très rapide &gt; 6 hPa | risque de coup de vent ou de tempête |
| hausse rapide après une dépression | vent fort et grains possibles sur l'arrière |

### Le temps chez vous : questions et prévision locale par IA (2.38.0)

![Chez vous (IA)](img/chez_vous.jpg)

*Onglet « Chez vous (IA) » : questions à gauche, prévision et chances de succès à droite.*

Onglet **« Chez vous (IA) »** du bulletin météo. Une petite intelligence artificielle contenue dans le logiciel prévoit le temps **à terre** autour de votre position, de maintenant à +12 h : pluie, vent, température, ciel, et risques de rafales (60 km/h), d'orage, de brouillard et de fortes pluies. Elle fonctionne sans Internet, en quelques millisecondes.

- **Données reçues** : observations SYNOP / SHIP des bulletins RTTY (pression et pente du champ de pression), GRIB Winlink, station météo reliée. La prévision officielle du DWD la plus proche est rappelée à côté du calcul ; en mer, c'est elle qui compte.
- **Questions à l'opérateur** : pluie, ciel, vent (ce qu'on voit), distance de vue, tonnerre, thermomètre, baromètre ou téléphone. Les plus utiles à cet instant sont en haut ; aucune n'est obligatoire. Deux questions se lisent sur les cartes reçues, que le logiciel n'interprète pas lui-même.
- **Fiabilité** : les pourcentages affichés ont été contrôlés sur 2023-2024, années non apprises, dans 39 villes. Avec toutes les réponses : pluie ou temps sec juste à 89, 86 et 80 % (0-3, 3-6, 6-12 h) contre 84, 84 et 77 % pour le climat seul ; vent à une force près 93, 90 et 87 % ; température à 2 °C près 82, 72 et 64 % à +3, +6 et +12 h.
- **Votre lieu** : la station compare ses prévisions à vos réponses suivantes, affiche son score chez vous et corrige le vent, la température et le brouillard. Ce qui est appris pour un secteur est gardé quand vous en suivez un autre.
- **Hors de France** (2.47.0) : un second modèle, partout entre 60° nord et 60° sud. Il ne connaît pas le climat du lieu et l'apprend de vos réponses : premiers jours nettement moins sûrs, l'essentiel de la précision est retrouvé après une quarantaine de comparaisons. En pays sec, il annonce la pluie trop souvent.

**Limites** : en dessous de 500 m ; fiabilité réduite de 120 à 300 km d'une station de référence française. Ce n'est pas une prévision officielle : la vigilance et les bulletins de Météo-France priment. Apprentissage : observations SYNOP de Météo-France 2012-2022 (Licence Ouverte).

### Comment se calcule l'indice de fiabilité

Chaque élément ajoute ou retire des points, affichés ligne par ligne sous l'indice : prévision officielle reçue et récente, distance du point de prévision, modèle GRIB, observations, accord entre prévision et modèle, accord entre observation et prévision, lisibilité des textes reçus, carte d'analyse récente. Une situation qui évolue vite retire des points ; une seule source plafonne l'indice. **A** ≥ 80 %, **B** ≥ 62 %, **C** ≥ 42 %, **D** en dessous. Sans aucune donnée : 0 % [D] et rien n'est inventé.

<a id="fr-adrasec"></a>

## 8. ADRASEC : secteur, mesures à terre, message Winlink

**Secteur à couvrir** (*Réglages › Plan de réception*) : un ou plusieurs départements (« 06, 83 »), une zone tracée (sommets « lat, lon ; … ») ou un fichier GeoJSON dessiné sur geojson.io ou uMap. Les distances se comptent jusqu'au bord du secteur et la **marge** (50 km par défaut) remplace le rayon. Sans secteur, la zone reste le cercle autour de la position. Contours des départements : IGN Admin Express, Licence ouverte.

Le **rapport ADRASEC en un clic** donne, dans l'ordre :

- la **vigilance ou l'alerte officielle**, recopiée par l'opérateur (*Réglages › Opérateur*) avec sa **fin de validité** : reprise seulement tant qu'elle est valable ; le logiciel ne la calcule pas et ne la lit pas, elle seule fait foi ;
- une **synthèse par échéance** : 0-6 h (prévision 3-6 h et son indice de fiabilité), 6-24 h et 1 à 3 jours (prévisions par points reçues) ;
- **À terre** : relevé de votre station météo (Cumulus, Weather Display ou JSON, lue sur le réseau local), vos observations, stations météo APRS entendues, champs « terre » du dernier GRIB Winlink (rafales, pluie, orages) ;
- une ligne par secteur quand plusieurs secteurs sont délimités, puis la mer (bulletins marins radio) et la qualité de réception.

**Message Winlink prêt** : texte du bulletin sans la technique, et dernière carte en noir et blanc sous 12 ko (HF, VARA, la liaison la plus lente) et sous 30 ko (VHF, paquet 1 200 bauds), dans `mes_bulletins/winlink`. Menu *Bulletins › Message Winlink du bulletin* : objet et texte à copier, dossier des pièces jointes. Créez le message dans Winlink Express ou Pat, puis connectez-vous : **Station WEFAX PRO n'émet jamais**.

**Demande GRIB « terre »** : case *terre* de la demande Saildocs (rafales GUST, pluie RAIN, température AIRTMP, instabilité CAPE) ; fichier environ deux fois plus lourd.

<a id="fr-options"></a>

## 9. Options : veille APRS en VHF, second récepteur SDR

### Veille APRS (stations météo à terre, 144,800 MHz)

Seulement si le **poste reçoit la HF et la VHF** (IC-705, IC-7100, IC-9100, FT-991A, FT-817/818…) **et** si vous déclarez une **antenne VHF** sur ce poste (duplexeur, antenne bibande). Un IC-7300 (HF seule) ou un IC-9700 (VHF seule) ne peut pas faire cette veille. Faites d'abord l'**essai de réception de 10 min** (menu *Réception*). Le poste passe en FM quand aucune carte ni aucun bulletin n'est attendu avant 35 min, puis revient sur sa fréquence HF ; une carte en cours n'est jamais interrompue.

### Messages APRS : recevoir et envoyer

**Recevoir** : pendant une veille ou un essai APRS, les messages et bulletins sont gardés dans *Bulletins › Messages APRS reçus* ; ceux adressés à votre indicatif sont signalés. La station n'envoie **aucun accusé** : elle n'émet jamais.

**Envoyer** demande un modem logiciel (Dire Wolf) et un logiciel de messages (APRSIS32, YAAC, PinPoint APRS), **cette station fermée** : même port CAT, même carte son.

| Réglage | IC-705 | FT-991A |
| --- | --- | --- |
| Fréquence et mode | 144,800 MHz, FM-D | 144,800 MHz, DATA-FM |
| Entrée de modulation | MOD Input › DATA MOD = USB | 077 FM PKT PORT SELECT = USB |
| Commande d'émission | USB SEND/Keying › USB SEND = USB (B) RTS | 076 FM PKT PTT SELECT = RTS, port COM « Standard » |
| Débit | réglé par Dire Wolf (1 200 bauds) | 079 FM PKT MODE = 1200 |
| Après usage | USB SEND = OFF | ne laisser aucun logiciel sur le port « Standard » |

Dire Wolf (`direwolf.conf`) : `ADEVICE USB`, `CHANNEL 0`, `MYCALL F4XYZ`, `MODEM 1200`, `PTT COM6 RTS` (port B du poste). Le logiciel de messages s'y relie en KISS sur TCP, 127.0.0.1 port 8001. Message : indicatif avec son SSID, 67 caractères au plus. Marche complète : aide F1 › « Messages APRS ». L'envoi n'a pas été essayé avec cette station.

### Second récepteur SDR

Un SDR (RTL-SDR v3 en échantillonnage direct, Airspy HF+, SDRplay…) et son logiciel (SDR++, SDR#, GQRX) envoient leur audio vers un câble virtuel (VB-CABLE). *Réglages › Radio › Second récepteur* : entrée audio du câble, commande rigctl (SDR++ « Rigctl Server », port 4532 ; GQRX « Remote control », port 7356) ou fréquence réglée à la main. Rôle **sœur** : une autre fréquence de la même station pendant chaque carte, copie fusionnée avec celle du poste. Rôle **APRS** : veille VHF continue sans déplacer le poste.

### Mise à jour, contrôle, lisibilité

*Aide › Mettre à jour le logiciel* : installation par `git clone`, Git installé. « Entre deux cartes » : la station attend, met à jour puis redémarre seule. « Maintenant » : la carte en cours est enregistrée telle quelle, puis la station redémarre. Chaque publication est testée sur GitHub. *Historique des cartes* : colonnes **Fiables** et **Lisibilité**, et votre avis (👍 / ≈ / 👎) qui étalonne l'indice. *Réception › Essai du réducteur de bruit* : comparaison A/B de 2 min entre deux cartes, utile la nuit sur 80 m.

<a id="fr-depannage"></a>

## 10. Dépannage

| Symptôme | À vérifier |
| --- | --- |
| « CAT non connecté » | Pilote USB du poste installé, câble de données (pas seulement de charge), aucun autre logiciel (Winlink Express, fldigi…) n'occupe le port COM, adresse CI-V (A4 IC-705, 94 IC-7300). |
| Pas de spectre audio | Entrée « USB Audio CODEC » choisie, sortie AF USB du poste réglée sur AF et ≈ 50 %. |
| Aucune carte, alors que le S-mètre bouge | Heure UTC du PC, propagation (jour / nuit), programme de l'émetteur (programme observé), fréquence choisie (Fréquences › dernières mesures). |
| Carte inclinée ou décalée | Normalement corrigée seule à la sauvegarde ; sinon *Cartes › Corriger à la main*. |
| Stries diagonales régulières | Raie parasite locale (alimentation, USB, écran) : comparer avec l'antenne débranchée. |
| NAVTEX toujours muet | Antenne ondes moyennes ; sinon laisser la mise en sommeil faire. |
| Bandeau rouge « AUCUNE RÉCEPTION » | Le port du poste est tenu par un autre programme (logiciel FT8, CAT, terminal) : le fermer ; la station reprend seule. |
| Veille APRS refusée | Poste HF seul, ou antenne VHF non déclarée (Réglages › Plan de réception) : le motif est affiché. |
| Mise à jour refusée | Un fichier du programme a été modifié à la main (Git le protège) ou Git n'est pas installé. |

### Licence

Station WEFAX PRO, © 2026 F4NMK, sous **licence publique de l'Union européenne, EUPL-1.2** (fichier `LICENSE`, [texte officiel français](https://interoperable-europe.ec.europa.eu/sites/default/files/custom-page/attachment/eupl_v1.2_fr.pdf)) : libre d'utilisation, de copie, de modification et de distribution. Qui en distribue une version garde les mentions d'auteur et de licence et donne accès au code source. Fourni en l'état, sans garantie. Le logo et l'indicatif F4NMK ainsi que les cartes montrées ici (© Deutscher Wetterdienst) ne sont pas couverts.
