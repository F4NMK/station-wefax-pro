# Version 2.55.0 (02/01/2027) — cartes désalignées remises en place, horloge de chaque émetteur, mise à jour immédiate

- **Retour de F4NMK** : des parties de cartes décalées, non corrigées en direct ; mise à jour restée en attente toute une nuit.
- **Petits sauts de ligne** (`dsp/line_jump.py`, refait) : une prise USB audio perd parfois quelques trames d'une milliseconde, sans que rien ne le signale ; la suite de la carte saute de quelques colonnes. Le saut est cherché avec les 1, 2, 3 et 6 lignes de part et d'autre, et l'avantage doit venir de plusieurs endroits de la largeur. Corrigé en direct une douzaine de secondes plus tard ; toute la carte est relue à la fin. Mesures : 190 cartes reçues depuis le 25/12, 14 avaient encore un ou plusieurs sauts ; sauts artificiels retrouvés : 69 %, 86 % où le dessin est net. Limite : un saut en plein blanc, dans le bruit ou pile entre deux cartouches n'est pas vu.
- **Son de la seconde passe** : il gardait les sauts corrigés en direct. Il est maintenant recalé avec l'image.
- **Fausse perte de son** (`dsp/audio_gap.py`) : DDH3, 01/01 à 19:15. Programme figé 4,2 s, rien de perdu grâce au tampon de 6 s, mais 11 ms de silence insérées : la station décalait elle-même la carte de 38 colonnes. Une perte doit maintenant dépasser la dispersion habituelle, et 40 ms si la carte son n'a rien signalé.
- **Horloge de chaque émetteur** (`core/station_clock.py`) : les cartes de Northwood penchent toujours de −0,07 colonne par ligne, 91 colonnes du haut au bas. Cet écart est appris des cartes bien mesurées, retenu et appliqué dès la première ligne. Une carte trop bruitée pour être mesurée restait penchée.
- **Horloge de la carte son** : chaque phasage la remplaçait par une mesure à 4 ppm près (−4,8 à +6,7 en neuf jours). Les mesures sont moyennées.
- **Porteuse blanche prise pour une carte** : DDK6, 02/01 de 09:16 à 09:39, 2 800 lignes vides archivées « 100 % fiables ». Sans encre, pas de carte.
- **Mise à jour** : bouton et menu proposent « maintenant » ou « entre deux cartes ». Maintenant : la carte en cours est enregistrée telle quelle, puis la station redémarre. Le motif d'attente est écrit au journal. Au lancement, GitHub est interrogé tout de suite : avec l'option automatique, la mise à jour se fait avant la première carte.
- **Bulletins RTTY lus deux fois** (`weather/two_readings.py`) : la traduction et la synthèse réunissent le décodage direct et la seconde lecture. Sur 75 bulletins, 631 échéances communes sur 632 sont identiques. Lignes de prévision lisibles dans la traduction : 1 552 → 1 705 ; lignes illisibles : 1 229 → 798. Deux valeurs contradictoires : aucune n'est gardée. Un champ abîmé est noté « ? » au lieu de condamner toute la ligne. Une fausse direction (« FS ») n'est plus acceptée.
- **Traduction** : la force du vent dite une seule fois, tournures anglaises des 01 et 02/01.

test_v2550.

# Version 2.54.1 (02/01/2027) — compilation et lancement avec n'importe quel Python

- **Retour de F4NMK** : « Python 3.13 ou 3.12 introuvable » à la compilation, avec un Python portable. Seuls le lanceur « py » et le PATH étaient regardés.
- **Une seule recherche de Python** (`outils/chercher_python.bat`) pour le lanceur et la compilation : Python indiqué par l'opérateur (`STATION_WEFAX_PYTHON`), portable dans un dossier voisin (WinPython), dans le PATH, connu de « py », installé sans PATH, ou Miniconda, Anaconda, Miniforge. Chacun est essayé : trop ancien, 32 bits ou incomplet, il est passé. 3.12 ou plus récent.
- **Si rien n'est trouvé** : la compilation propose de glisser `python.exe` dans sa fenêtre ; le lanceur dit s'il manque Python ou seulement les bibliothèques, et donne la commande à taper.
- **Conda** : le .exe fabriqué se fermait aussitôt lancé (bibliothèques système oubliées). Corrigé.
- **Plus robuste** : dossier avec espace, accent, parenthèses ou « & » ; environnement d'une ancienne compilation refait si son Python a bougé ; réglages Python d'autres logiciels ignorés ; archive faite sans PowerShell.
- **Bouton « Compiler .exe »** : le Python qui fait tourner l'application sert aussi à la compiler.
- **Essai sur un vrai Windows** à chaque changement de ces fichiers (`.github/workflows/compilation_windows.yml`) : dix-sept configurations pour la recherche ; compilation complète et démarrage du programme obtenu avec WinPython 3.13, Python 3.12, Python 3.14 et Miniconda. Sans radio ni carte son.

test_v2541.

# Version 2.54.0 (01/01/2027) — traits plus sûrs à signal faible, cartes collées séparées, trous de son évités

- **D'après la nuit du 31/12 au 01/01 de F4NMK** (39 cartes, 25 bulletins), en ne gardant que ce qui vaut pour toute station.
- **Décodage des cartes au trait** (`dsp/neighbour_prior.py`, `dsp/sequence2d.py`) : l'aide des lignes voisines était réglée à la main ; ses poids sont maintenant mesurés sur des cartes nettes réémises avec bruit, fading et trajets multiples. La ligne décodée n'y entre jamais, et le voisinage est plus petit qu'un chiffre : rien n'est inventé. Ressemblance (sur 100) avec la même carte reçue nette ailleurs, vrais enregistrements : DDH3 avec bruit ajouté 87,6 → 88,6 à 3 dB, 84,7 → 86,3 à 0 dB, 78,4 → 81,3 à −3 dB ; GYA3 22,3 → 22,9 ; GYA1 57,9 → 57,7. Une seconde de calcul par tour.
- **Deux cartes collées** (`core/apt_protocol.py`, `core/wefax_receiver.py`) : GYA2, 31/12 à 23:23, fin de carte, début de la suivante et phasage aperçus mais non confirmés. Dans cet ordre et à ces délais, ils suffisent maintenant à clore la carte et à ouvrir la suivante. Dans huit journées de journaux, cette suite n'apparaît qu'une fois, à bon escient.
- **Trous de 3 s dans le son** (`app/radio_link.py`) : quand Windows éteint l'écran ou approfondit la veille, le programme s'arrête environ 3 s et le tampon de 1 s débordait. Réserve portée à 6 s, 1 s si la carte son refuse. Non vérifiable ici : à confirmer sur un vrai PC.
- **Bulletin des glaces finlandais** traduit (STFI41, diffusé chaque matin d'hiver), et numéros de téléphone en fin de phrase gardés.

test_v2540.

# Version 2.53.1 (31/12/2026) — bulletins mieux traduits, avis en phrases entières

- **Retour de F4NMK** : l'essentiel affichait « La Méditerranée, dans SOME zones des vents de force 8 (coup de vent) (BFT 8, ».
- **Avis lus par phrases** (`weather/rtty_parse.py`) : une seule ligne du bulletin était prise, sans son début, sa fin ni son jour. L'avis commence maintenant par son jour (« Demain, surtout dans le golfe du Lion et la mer Ligure… »). Les avis des jours passés ne sont plus repris, et ceux d'au-delà de demain ne font plus monter le niveau du moment.
- **Force 7 annoncée force 8** : « NEAR-GALE FORCE », écrit avec un trait d'union puis un espace, devenait « NEAR-de force 8 (coup de vent) ». Corrigé.
- **Anglais du DWD** (`weather/marine_wording.py`) : échelle des vents, rafales et leur direction, listes de mers, tournures courantes, relus sur les bulletins anglais reçus en décembre. Un mot connu avec une lettre fausse est reconnu, jamais une direction ni un nombre.
- **Allemand** : « SUEDWESTDREHEND », levées d'avis.
- **Texte abîmé par la réception** : « […] » dans l'essentiel au lieu de mots illisibles ; le texte d'origine reste dans l'onglet Réceptions.
- **Lignes bien reçues déclarées illisibles** : une phrase avec des chiffres et des parenthèses était barrée « [illisible] ». Corrigé.
- Le bulletin du 31/12 à 16:01 UTC, celui de la capture, est entièrement en français. L'avis affiché parlait de samedi et passait pour actuel.
- De simples orages isolés ne comptent plus comme un avis de coup de vent.

test_v2531.

# Version 2.53.0 (31/12/2026) — VFO déplacé par mégarde : bouton « Remettre »

- **Retour de F4NMK** : le 30/12, le VFO a été heurté pendant deux cartes. Le bouton avançait par pas de 1 kHz et la bonne fréquence (3853,10 kHz) était impossible à retrouver.
- **Message sous la barre de boutons**, dès 30 Hz d'écart avec la fréquence demandée par l'application : « VFO déplacé : 3 853,00 kHz au lieu de 3 853,10 ».
- **↩ Remettre** : la fréquence exacte est renvoyée puis relue sur le poste. Mode, filtre, AGC et gains ne sont pas touchés ; la carte en cours n'est ni archivée ni coupée. Rien n'est réglé sans ce clic.
- **Garder** : fréquence changée exprès, le message disparaît.
- Tous postes Icom et Yaesu reconnus. Rien pendant un scan, une relecture ou une session Winlink. Vérifié sur postes simulés, pas encore sur un vrai poste.
- **Cartes très bruitées** : le bruit pouvait être pris pour un écho proche du plus long retard essayé (1,93 ms), et la carte redécodée en tenait compte à tort. Corrigé.

test_v2530, test_v2530_echo.

# Version 2.52.1 (31/12/2026) — VFO tourné pendant une carte, licence EUPL, guide sur GitHub

- **Vu sur les données du 30/12 de F4NMK**, premières réceptions directes avec la 2.52.0 : 9 cartes sur 11 redécodées avec plus de points fiables (en médiane 78 → 88 %), et 2 dégradées, à 21:06 et 22:11. Pendant ces deux cartes, le VFO avait été tourné.
- **Accord suivi ligne par ligne** (`dsp/sequence2d.py`) : le décodeur à deux dimensions supposait un seul accord pour toute la carte. Il retrouve maintenant chaque changement et remet le son en place. Essai sur un vrai son du 30/12 auquel les mêmes coups de VFO ont été ajoutés : la partie restée 100 Hz à côté passe de 0,45 à 1,00 de ressemblance avec la carte normale, et 25 s reçues 900 Hz à côté sont récupérées. Aucun changement d'accord trouvé à tort sur les 12 sons du 30/12.
- **Jamais moins bien** : une carte redécodée moins sûre que la première version n'est plus montrée ni archivée.

test_v2521.

# Version 2.52.0 (30/12/2026) — cartes redécodées plus nettes, rediffusions faibles additionnées, son gardé à la demande

- **Demande de F4NMK** : rejouer les sons de la nuit, vérifier les algorithmes, viser les images les plus nettes possibles, et ne plus générer de fichiers audio d'office.
- **Décodeur à deux dimensions** (`dsp/sequence2d.py`), en seconde passe des cartes en noir et blanc : la phase de l'onde est suivie d'un point à l'autre et les deux lignes voisines aident à trancher ; chaque instant pèse selon son bruit. Banc d'essai (dessin connu, note sur 100, première passe → nouveau) : 20 dB 97 → 99 ; 8 dB 96 → 99 ; 3 dB 94 → 99 ; 0 dB avec parasite du secteur 81 → 93 ; −3 dB avec parasite 65 → 84. Vrai son du 27/12 (DDH3, 19:15), jugé contre la même carte reçue nette : 78 → 82.
- **Échos** : séparés avant ce décodage, comme en 2.43.0, seulement quand la mesure les confirme (deux critères de plus) : les séparer sans raison faisait perdre jusqu'à 6 points.
- **Rediffusions au niveau du bruit** (`dsp/chart_repeat.py`) : les cartes de Northwood de 03:11 et 05:11 étaient la même, mais trop bruitées pour être reconnues. Elles le sont maintenant, et leurs preuves s'additionnent point par point. 333 paires de cartes essayées : aucune carte différente acceptée.
- **Phasage noyé dans le bruit** : la bande est retirée et le début de ligne retrouvé sur l'impulsion.
- **À l'écran** : la version plus nette remplace la carte terminée. L'originale reste dans l'historique. Les images en gris (satellite) gardent l'ancien décodage. Les fins tirets gris laissés par les instants brouillés sont effacés, les pointillés de la carte restent.
- **Son des cartes** : plus aucun fichier WAV d'office. Menu Réception › Enregistrement audio › « Garder le son des cartes archivées » pour les 12 dernières. Les fichiers déjà présents ne sont pas effacés.
- Images : mesuré au banc et sur les sons enregistrés de cette nuit ; pas encore vu en réception directe.

Bulletins RTTY :

- **Cadrage** (`rtty/sequence.py`) : sur signal fort, une suite d'espaces pouvait être lue « ------- » et détruire la valeur voisine (19 lignes touchées dans les bulletins du 27 au 30/12). Corrigé ; le rythme des caractères est mesuré et tenu pendant les creux.
- **Salves du secteur, clics, orages** (`rtty/burst_weight.py`) : ces instants pèsent moins, d'après le bruit mesuré hors des deux tonalités.
- **Tableaux** (`weather/rtty_repair.py`) : valeurs impossibles écartées (« force 8-2 », « mer 3,9 m »), échéances rangées au bon jour après une ligne perdue.
- **Éditions rediffusées** (`weather/edition_merge.py`) : reconnues à leur contenu même sans en-tête, elles comblent les trous ; l'origine est écrite dans les sources. Le 27/12 à 16:12 : 18 → 42 échéances.
- **Seconde lecture** (`rtty/second_reading.py`) : fichier « …_relu.txt » à côté de l'original, affiché sous lui. À lire seulement, la synthèse ne s'en sert pas : au banc elle rattache encore 5 échéances sur 434 au mauvais point.
- Banc (13 canaux simulés, 37 réceptions, 518 échéances) : erreurs de signe 8,6 → 4,6 % ; échéances justes 46 → 62 % ; fausses échéances acceptées 13 → 5. Simulation seulement : aucun vrai son RTTY n'était disponible.

Ajouté le 31/12/2026, après la release 2.52.00 (compris dans la 2.52.1) :

- **Guide** lisible directement sur GitHub : `docs/GUIDE.md` et `docs/GUIDE_EN.md`, tirés de la même source que le guide du logiciel. Toutes les captures refaites avec l'interface actuelle (elles dataient de la 2.10) ; installation, mise à jour et réglages AGC remis à jour.
- **Supprimés** : le contrôle des « modules validés » (`outils/module_guard.py`, `validation/`, `wefax_station/validation.py`), jamais employé. `outils/captures.py` réécrit pour l'interface Qt.
- **Licence** : le logiciel passe sous licence publique de l'Union européenne (EUPL-1.2), pour être partagé avec les équipes ADRASEC et tous les radioamateurs. Fichier `LICENSE`, détails dans `README.md`, section 8.
- **Version .exe** : le script de compilation cherchait encore le dossier `validation/` supprimé ; corrigé, et la licence est jointe.
- **Rafales de force 12** : « 118 km/h et plus » au lieu de « 118 à 999 km/h ».

test_v2520, test_v2520_rtty.

# Version 2.51.0 (29/12/2026) — l'essentiel du bulletin en dix lignes ; cartes que le logiciel décalait lui-même

- **Constat de F4NMK** : « bulletins météo générés : trop bavard, l'information essentielle n'est pas facile à lire ». Un rapport du 19/12 faisait 73 lignes, avec trois échelles de risque et deux indices de fiabilité.
- **L'essentiel d'abord** (`weather/essential.py`) : un seul niveau pour les 24 heures à venir, à terre, en mer, le moment le plus fort (en km/h aussi), le large, les jours suivants, les avis, une seule confiance avec sa raison. Premier onglet du Bulletin météo ; « Tout le détail » ajoute la suite. Aucune prévision nouvelle : un choix dans ce que la station sait déjà. Rien reçu en mer et aucune mesure sur place : aucun niveau affiché.
- **Rapport en un clic** : l'essentiel en tête, le détail dessous. **Message Winlink** : l'essentiel seul, donc plus court à transmettre. L'échelle « 🟡 JAUNE » de la prévision à 3-6 h, à confondre avec la vigilance, devient la jauge commune.
- **Faux sauts de ligne** (`dsp/line_jump.py`) : la carte de vœux du DWD de 21:15 UTC a été décalée huit fois par le logiciel, sans aucune perte de son. Du texte écrit dans le sens des lignes trompait la détection, qui ne regardait que 12 lignes. Un saut supposé demande maintenant un second avis sur 80 lignes, sauf si une perte de son vient d'être mesurée. Sur les cartes reçues : 13 fausses corrections sur 13 écartées, 73 % des vraies gardées.
- **Bande noire de phasage** : retirée aussi quand quelques lignes de bruit la précèdent (carte des vagues de 21:47).
- **Extinction de l'écran** : le 29/12, six des dix pertes d'environ 3 s de son sont tombées à la minute où Windows éteignait l'écran ; les quatre autres restent inexpliquées. L'écran reste allumé jusqu'à la fin de la carte ou du bulletin en cours, puis s'éteint comme d'habitude. Un écran déjà éteint n'est jamais rallumé et aucun réglage de Windows n'est changé. À vérifier en réception réelle.
- **Bulletin pris pendant un prêt** : à 17:23, un avis reçu à 95 % a été quitté après 15 s pour une carte de Northwood jamais entendue. Seule une carte utile de la famille de référence l'interrompt désormais, comme pour le départ.
- **Chasse au parasite** : « Parasite absent » se lisait « pas de bruit ». La fenêtre dit maintenant « Parasite du secteur absent » et rappelle le bruit de fond total, lu au S-mètre.

test_v2510.

# Version 2.50.1 (29/12/2026) — bulletin suivant reconnu à son titre, plus à l'horaire

- **Constat de F4NMK** : à 16:05:41 UTC, le poste a quitté DDK9 une vingtaine de secondes après le début du bulletin de Méditerranée orientale (FQMM79), puis s'est mis à jour.
- **Cause** : le DWD avait environ 10 min de retard. L'automatisme comptait les bulletins d'après l'horaire. La fin d'un bulletin de mer du Nord a été prise pour celle du bulletin de 15:50, puis la fin du bulletin général (FQMM80) pour celle du bulletin de 15:57. Croyant tout reçu, il est revenu aux cartes, alors que la suivante n'était prévue qu'à 16:36. La mise à jour, qui attendait la fin du bulletin, s'est faite 52 s plus tard : une conséquence, pas la cause. Même coupure le 27/12 à 16:02.
- **Correction** (`hybrid/bulletin_title.py`) : après chaque fin de bulletin, le poste lit l'en-tête du suivant (code de l'OMM et mots du titre, à une ou deux lettres près). S'il est dans les catégories choisies, il reste et le reçoit. Sinon il revient aux cartes, comme avant. Une carte qui commence garde la priorité.
- La règle ne dépend ni d'une fréquence ni d'une installation : elle vaut pour tout retard de l'émetteur.

test_v2501.

# Version 2.50.0 (29/12/2026) — anti-QRM automatique, parasite du secteur corrigé avec mesure

Constat de F4NMK : « je ne pense pas que l'option filtre anti QRM fonctionne ». Son idée : apprendre le bruit pendant le silence entre deux cartes, puis le soustraire.

- **ANTI-QRM** : il avait raison contre le bruit. La démodulation filtre déjà la même bande ; ce second filtre faisait perdre 1,3 point (60 essais avec le vrai bruit de sa station, aucun gagnant). Contre une station voisine forte, il sauve la carte : à 20 dB au-dessus du signal, 61 → 93 (porteuse à 1 000 Hz), 66 → 88 et 79 → 92 (RTTY). Il devient automatique et ne s'engage que si une station voisine déborde sur la carte. Sans elle, l'image est identique au point près. Un clic sur la puce l'interdit.
- **Parasite du secteur (2.44.0)** : la correction faisait gagner sur les cartes faibles mais perdre sur les bonnes. Elle est maintenant dosée selon le S/N de la carte. Bruit réel du 27/12, détails retrouvés : à 15 dB, 95,2 → 97,8 ; à 10 dB, 92,7 → 94,3 ; à −1 dB, 78,9 au lieu de 80,0 (71,2 sans correction).
- **Bruit appris pendant le silence, essayé et non retenu** (vrais sons : 21 min de porteuse DDH3 du 27/12, 4 min de silence de Northwood du 18/11) :
  - onde du bruit retranchée : 0,1 % du bruit enlevé, car il n'est jamais deux fois le même ;
  - spectre du bruit retranché : +1,3 point seul, mais pas de gain moyen de plus une fois le parasite du secteur corrigé ; et ce spectre est plat, le mesurer à côté de la carte donne le même résultat que l'apprendre. Une vraie carte de Northwood y gagne pourtant 2,7 points (52,9 → 55,6), une vraie carte du DWD y perd 0,3 : à revoir avec davantage de cartes ;
  - rythme du parasite : stable d'un moment à l'autre (ressemblance 0,97), donc utilisable, mais le mesurer pendant la carte, comme déjà fait, donne mieux.

test_v2500.

# Version 2.49.1 (29/12/2026) — le silence d'une station n'est plus noté comme du bruit

- **Constat de F4NMK** : à 12:31 UTC, Northwood au repos entre deux cartes s'affichait « trop de bruit », qualité 8 %, stabilité 2 %. Cette station coupe sa porteuse entre deux cartes, au contraire du DWD : il n'y avait rien à juger.
- **Règle générale**, sans réglage ni valeur propre à une installation : une absence de signal n'est notée que si l'émetteur est connu pour garder sa porteuse (DWD) ou si une carte est attendue. Une station ajoutée plus tard suit la même règle.
- **Affichage** : « station muette » quand aucune carte n'est attendue, « rien entendu » quand une carte devrait être en cours ; qualité, stabilité et S/N affichent « — ». Le S-mètre porte la mention « bruit de fond » : sans émission, c'est ce qu'il mesure.
- **Automatisme** : ce silence ne compte plus comme un creux de fading dans la stabilité, n'efface plus la dernière mesure de la fréquence, et ne lance plus d'essai de préampli après le STOP d'une carte. Si une carte est attendue et que rien n'arrive, tout reste mesuré comme avant.
- **Cartes à venir** : la fréquence annoncée vient de la prévision quand rien n'a été entendu (GYA1, 2 618,5 kHz, était annoncée en plein midi).
- **Suivi du signal** : nouvelle étape « silence », comptée à part de « porteuse ».

test_v2491.

# Version 2.49.0 (29/12/2026) — ce que la première nuit complète a montré

Dossier du 29/12, 00:00 à 11:06 UTC : 17 cartes, 4 fusions, 10 bulletins.

- **Relève : retour si la nouvelle fréquence s'éteint.** À 08:12:45, la carte H+84 a quitté DDK3 (28 à 33 dB, sans creux) pour DDK6, bon pendant une minute puis muet. Rien ne ramenait le poste : la carte a perdu ses 200 dernières lignes. Une fréquence muette 14 s après une relève est maintenant quittée pour la précédente, si celle-ci portait au moins 8 dB.
- **Temps morts du DWD donnés à Northwood.** De 04:26 à 11:06, le poste a passé 2 h 36 sur la porteuse du DWD sans carte à recevoir. Il va désormais écouter la carte de Northwood qui commence, si elle finit avant la prochaine carte utile du DWD et avant le prochain bulletin choisi. Les créneaux du DWD jamais entendus (08:30, 08:42, 08:54, 09:06…) ne le retiennent plus. Simulé sur 24 h avec les horaires : aucune carte utile du DWD manquée. Les cartes de Northwood entre 04:24 et 11:48 n'ont encore jamais été écoutées : on ne sait pas lesquelles sont émises, ni si elles passent.
- **Northwood : créneaux non émis appris.** Cette station coupe sa porteuse entre deux cartes ; son silence passait pour une absence de propagation, et 00:24, 00:36, 00:48, 01:12… n'étaient jamais appris. Une carte commencée sur la même fréquence depuis moins de 50 min suffit maintenant à juger le créneau.
- **Cartes fusionnées plus noires.** La moyenne de plusieurs réceptions laissait des traits gris pâle sur un fond voilé. L'encre est ramenée au noir et le voile blanchi. Le fichier décodé et l'indice de lisibilité ne changent pas. Banc, fusions de trois réceptions : détails retrouvés inchangés à 0,6 point près.
- **Journaux au bon jour.** À minuit UTC, ils passent dans le dossier du nouveau jour. Avant, ceux de la nuit restaient dans celui de la veille.
- **Bulletins** : un point au nom abîmé est retrouvé d'après ses coordonnées (« 8869-E » à 32N 12W = CANARIAS-E) ; la note d'une prévision suit la part de lignes lisibles (un bulletin lisible à 82 % était noté 18 %).
- **Accordeur** : trois essais de lecture avant de conclure, et la réponse du poste est écrite au journal. Le 29/12, l'IC-705 a répondu sans donner d'état.
- Essai automatique de l'accord (AFC) : il dépendait de l'heure écrite sur la carte d'essai ; tolérance portée de 8 à 10 Hz.

La relève, les temps morts et l'apprentissage de Northwood sont essayés sur simulation, pas encore en direct.

test_v2490.

# Version 2.48.1 (28/12/2026) — correctif : une seconde passe ne prouve pas qu'une carte est bien reçue

- **Défaut de la 2.48.0** : la note de la seconde passe d'une carte suffisait à la dire « déjà bien reçue ». Or cette image, lissée ou ramenée à deux tons, n'a presque plus ni point isolé ni gris : l'indice y monte à 97-100 même quand la carte est abîmée. Le 28/12, la prévision H+108 notée 54 et l'analyse de surface notée 69 auraient ainsi perdu leur rediffusion, donc leur fusion. Seules comptent maintenant la carte telle que reçue et la fusion de plusieurs réceptions.
- **Simulation du 28/12 refaite** : aucune rediffusion superflue ce jour-là, et non trois comme annoncé dans la 2.48.0. Aucun créneau n'aurait été donné à Northwood.

test_v2480.

# Version 2.48.0 (28/12/2026) — une carte bien reçue libère son créneau ; accordeur en direct

- **Rediffusion d'une carte déjà bien reçue** (accord de F4NMK du 28/12). Si la carte a été reçue du début au STOP avec une lisibilité d'au moins 85 sur 100, seule ou après fusion, son créneau sert à un bulletin dû, sinon à une carte de Northwood. Celle-ci n'est prise que si elle finit avant la prochaine carte utile du DWD ; le poste revient sinon avant qu'elle commence. Sans rien d'autre à prendre, la rediffusion est reçue comme avant. Une carte abîmée, incomplète, ou jugée moyenne ou illisible par l'opérateur garde toute sa priorité. Une carte en cours n'est jamais coupée. Simulé sur les fiches du 28/12, de 12:20 à 15:00 UTC, avec les horaires seuls : 3 rediffusions superflues (12:36, 13:44, 13:56), 4 cartes de Northwood prises à leur place, aucune carte utile du DWD perdue. Que Northwood soit bien reçue à ces heures n'est pas garanti.
- **Accordeur d'antenne (Icom)** : à chaque connexion, son état est lu et, s'il est en marche, il est mis à l'arrêt (BYPASS) puis relu. **À remettre en service avant d'émettre** : rappelé au journal, à la fermeture et dans l'assistant Winlink. Remis en marche à la main, il le reste jusqu'à la connexion suivante. Option dans *Réglages › Radio*.
- **Une seule ligne pour les essais de bruit** (demande de F4NMK) : *Réception › Essais › Bruit et antenne* ouvre une fenêtre à trois onglets, mesurer et comparer deux montages, trouver l'appareil qui parasite, réducteur de bruit du poste. Les mesures sont les mêmes. L'onglet 2 ne retient le poste sur sa fréquence que pendant qu'il est affiché.
- **Garde-fou d'émission** : la commande de l'accordeur est dans la famille 1C, celle de l'émission. Deux trames exactes sont admises, `1C 01` (lire) et `1C 01 00` (arrêter). Tout le reste de 1C, dont la mise en marche et l'accord, et tout 17 restent refusés ; onze trames essayées, onze refusées avant le poste. Codes pris dans le manuel CI-V de l'IC-705.
- Accordeur essayé sur poste simulé seulement.

test_v2480.

# Version 2.47.0 (28/12/2026) — des règles qui valent pour toute station ; prévision IA partout

Demande de F4NMK : ne plus travailler sur des seuils réglés sur sa seule station, comprendre les aléas du signal, et une IA météo valable pour tout secteur, sans rien casser. Quatre jours de journaux (25 au 28/12), 19 vrais sons et le banc HF ont servi de contrôle.

- **Le signal change tout seul** : à réglage constant, deux mesures de S/N à 20 s d'écart diffèrent de 6,8 dB en écart-type (3 989 paires), 72 % de plus de 1,5 dB. Un essai avant / après isolé ne prouve rien.
- **P.AMP automatique** : 77 essais de montée en quatre jours, 3 gardés ; de P.AMP 0 à 1 sous 10 MHz, S-mètre +8 à +11 dB, S/N −0,3 et 0,0 dB (40 passages). Désormais, aucun essai au-dessus du réglage de l'opérateur quand le niveau reçu, ramené à P.AMP 0, atteint S5 (−97 dBm) : l'antenne domine alors de 22 dB le bruit propre d'un récepteur HF (environ −119 dBm dans 3 kHz, facteur de bruit de 20 dB). Médiane de 90 s, 5 mesures au moins. Règle physique, valable pour tout poste ; en dessous de S5, l'essai reste permis. Le reste du module est inchangé.
- **S/N affiché et S/N des scans** : la pente du son du poste est mesurée des deux côtés du signal et compensée (`dsp/noise_shape.py`). Vrais sons passés dans un poste simulé à −6 dB par octave : erreur du S/N des scans −5,7 → +0,2 dB (17 sons sur 19 corrigés). Sur l'IC-705 de F4NMK : 0 dB sur les 19 sons, rien ne change. Un simple filtre étroit n'est pas pris pour une pente.
- **Essai A/B du réducteur de bruit** : il conseillait « à essayer » pour +2,1 dB. Il écoute une porteuse fixe, ce qu'un NR nettoie le mieux. Au banc, un réducteur de bruit simulé abîme une vraie carte à tous les niveaux (0,951 → 0,903 à 4 dB, 0,968 → 0,936 à 8 dB, 0,964 → 0,944 à 12 dB). L'essai montre maintenant l'écart de chaque période et ne conseille plus jamais d'allumer le NR. Le NR de l'IC-705 lui-même n'a pas été essayé sur une carte.
- **Choix de la fréquence** : une mesure sert 15 min au lieu de 30. Lien entre 3 min d'écoute et la carte qui suit : corrélation 0,52, 0,46 et 0,62 à 0, 5 et 15 min, puis 0,15 à 30 min. Ensuite, l'historique et la prévision de propagation décident.
- **IA météo hors de France** : second réseau (`WorldModel`, 84 Ko), de 60° nord à 60° sud, appris sur 58 stations dont 19 d'outre-mer, sans connaître le climat du lieu ; hémisphère sud traité en miroir. En France, le réseau d'origine est inchangé. Contrôlé sur des lieux écartés de l'apprentissage (`outils/ia_meteo/LISEZ-MOI.md`) : départ nettement moins sûr, puis correction par les réponses de l'opérateur. Aucune station apprise entre 22° et 38° ni au-dessus de 51°.
- **Plusieurs secteurs** : ce que l'IA apprend dans un lieu est gardé quand on en suit un autre (8 lieux), au lieu d'être effacé.
- **Essayé et écarté** : un décodeur par suite la plus probable à un seul trajet (bruit seul 8 dB : 0,968 → 0,996 ; fading moyen : 0,788 → 0,683) ; six autres pondérations de la fusion (0,3 point de mieux au plus).

test_v2470.

# Version 2.46.0 (28/12/2026) — bulletins pris à l'heure ; parasite du secteur en direct

Bilan des journaux de F4NMK du 25 au 28/12 : 157 cartes DWD au programme, 77 perdues station arrêtée ou sourde, 26 jamais vues ces jours-là, 54 recevables dont 46 reçues complètes.

- **Bulletins retardés par une carte jamais émise.** Chaque matin, la carte d'altitude de 09:30 UTC était attendue, puis abandonnée 71 à 92 s après l'heure pour le bulletin de 09:30, déjà commencé. Le poste partait trop tôt pour que le créneau soit jugé muet : il ne l'apprenait jamais. Une écoute sans START qui couvre l'heure et la minute suivante compte maintenant. Après deux jours différents, le créneau ne retient plus un bulletin. Il reste écouté quand aucun bulletin n'est dû, il est attendu de nouveau après 7 jours sans nouvelle preuve, et un seul START l'innocente. Effet attendu après deux jours d'écoute.
- **Parasite du secteur en direct** : *Réception › Essais › Parasite du secteur en direct : trouver l'appareil*. Hauteur des bouffées toutes les 4,5 s, courbe de 5 min, un appareil débranché puis rebranché à la fois. Le coupable n'est désigné que si le parasite tombe puis revient, car il varie aussi tout seul. Éprouvé sur les 19 enregistrements des 27 et 28/12, en simulant le branchement : 1,4 % de fausses accusations, 90 % de coupables trouvés au premier essai (70 % s'il ne pèse que 3 dB). Le poste reste sur sa fréquence, 30 min au plus. Aucune connexion Internet.

test_v2460.

# Version 2.45.0 (28/12/2026) — cartes décalées par les pertes de son ; mises à jour en présence de l'opérateur

Journée du 28/12 de F4NMK (journaux, 8 cartes, sons).

- **Station sourde de 12:02 à 17:18 UTC, encore après une mise à jour.** Installée à 11:01, opérateur parti ; relancée à 12:02, session Windows verrouillée : 18 951 s de silence total, malgré un essai toutes les 5 min. Le matin, écran éteint, la station **déjà ouverte** avait reçu quatre cartes de suite. C'est donc la relance session verrouillée qui rend sourd.
  - Une mise à jour, automatique ou demandée au menu, attend maintenant que l'opérateur soit devant le PC (session ouverte, clavier ou souris depuis moins de 10 min).
  - Station sourde : plus de scans, de mesures ni de bulletins à vide ; le poste reste sur sa fréquence. Un essai sur deux ouvre l'entrée directement au pilote (WDM-KS). Non vérifié sur un vrai poste.
  - Ligne « 💤 » corrigée : elle disait « aucune réception possible », ce qui est faux quand la station tourne déjà.
- **Suite des cartes décalée après une perte de son.** Environ toutes les 1 à 4 h, le son s'interrompt 3 s. Le silence inséré à la place était trop court de 26 à 54 ms, toujours dans le même sens : la suite sautait de 95 à 195 colonnes. Cinq cartes sur la soixantaine des 25 au 28/12, dont la prévision H+108 de 08:28 recadrée à la main.
  - La durée perdue est lue après stabilisation, puis revérifiée 8, 16 et 24 s plus tard (vérifié sur simulateur seulement).
  - À la fin de la carte, le décalage restant est mesuré sur le dessin ou la marge blanche, et la suite remise en place, son compris (`dsp/gap_realign.py`). Vérifié sur les vraies cartes : les cinq sont réparées, les autres inchangées.
  - Le journal dit si le programme était figé au moment de la perte : la cause des coupures de 3 s reste à trouver.
- **Fiabilité des cartes corrigées du parasite du secteur** : elle affichait toujours 100 %. Elle reprend celle de la première passe, et la fusion des rediffusions ne reçoit plus cette fausse confiance.

test_v2450.

# Version 2.44.1 (28/12/2026) — la nuit sans cartes du 27 au 28/12

Journaux envoyés par F4NMK. Dernière carte à 00:24 UTC (GYA1), puis deux pannes à la suite, sans rapport avec la propagation ni avec la fréquence choisie.

- **De 00:50 à 05:10 UTC, station arrêtée.** Le dernier signe de vie tombe au moment où la 2.44.0, publiée à 00:48, s'installait. En se fermant, la station levait sa protection contre la veille du PC, puis fermait le son, étape déjà vue bloquée le 27/12. Plus rien ne gardait alors le PC éveillé. Que le PC se soit endormi est l'explication la plus probable, pas une certitude : les veilles ne figuraient pas toutes au journal.
  - La protection reste active pendant une fermeture pour mise à jour, et le lanceur la tient à son tour jusqu'à 5 min après la relance.
  - Le lanceur relit son propre code après chaque mise à jour. Avant, ses corrections (dont celle de la 2.42.0 contre les fermetures gelées) n'agissaient qu'après une fermeture et une relance à la main. **À faire une dernière fois pour cette version.**
  - Les veilles du PC de plus de 10 min des dernières 24 h sont écrites au journal au démarrage (« 💤 »), veille moderne comprise.
- **De 05:10 à 08:03 UTC, station sourde.** Le poste répondait, le S-mètre montrait S9+10 dB et le spectre voyait DDH3, mais Windows ne livrait que du silence : zéro exact pendant 10 379 s. La station a rouvert l'entrée trois fois en 37 s, puis n'a plus rien tenté ni signalé. Le son est revenu à 08:03:52, 8 s avant le premier clic de l'opérateur et 83 s avant le changement de fréquence : c'est le retour devant le PC qui l'a rétabli.
  - Bandeau rouge « Station sourde », avec la cause si la session Windows est verrouillée.
  - Nouvel essai toutes les 5 min, sans fin : écran réveillé un instant, liste des cartes son relue, entrée rouverte. Non vérifié sur un vrai silence de Windows.
- **Porteuse sans carte prise pour une carte** : trouvé en cherchant la cause, sur le son DDH3 de 22:49 UTC. Le parasite du secteur fait exactement 50 bouffées par ligne : deux lignes de bruit se ressemblent comme deux lignes de carte. Une « carte en cours » de 21 min bloquait alors tout changement de fréquence. La ressemblance est maintenant refusée quand elle ne vient que de ce peigne. Part des lignes prises pour une carte : ce son, 18 % → 0 ; les dix vraies réceptions du 27/12 gardent leur reconnaissance (écart nul sur sept, 1 à 4 points sur les trois autres). test_v2441.

# Version 2.44.0 (28/12/2026) — recherche de QRM, parasite du secteur corrigé, recadrage

Idée de F4NMK : « une recherche de QRM embarquée dans le logiciel qui servirait à corriger les données reçues ».

- **Le QRM de la station** : un son de 21 min de porteuse sans carte (DDH3, 27/12 à 22:49 UTC) le montre seul. 100 bouffées de bruit par seconde, d'environ 2 ms, 11 à 14 dB au-dessus du bruit calme, soit 60 à 78 % de la puissance du bruit. Le rythme suit la fréquence du réseau électrique (99,92 à 100,04 Hz) : d'où les hachures obliques qui changent de pente. C'est la signature d'un redresseur d'alimentation à découpage. Le même rythme est présent dans les onze sons du 27/12, faible sur 11 MHz, fort sur 3,8 et 8 MHz.
- **Recherche de QRM** (`dsp/mains_noise.py`) après chaque carte : parasite du secteur (50 ou 60 Hz), autres rythmes, porteuses fixes à côté du signal. Une phrase au journal (« 🔌 QRM reconnu… ») et une ligne dans `qrm_station.csv` (configuration/demarrage) : évolution par heure et par fréquence.
- **Correction** : la forme du bruit change à chaque bouffée (cohérence 0,02), on ne peut pas la retrancher ; mais on sait quand elle vient. Le démodulateur croit peu ces instants, et les points douteux sont remplis par leurs voisins sûrs en gardant les contours. Détails retrouvés : vraies cartes dans le vrai bruit de la station, avec fading, 0,74 → 0,80 (6 essais, tous meilleurs) ; vraie carte DDH3 de 19:15 contre son modèle net, 0,772 → 0,787. Supprimer le parasite à la source donnerait 0,85 au même banc.
- **Emploi** : comme pour les échos, la carte corrigée est rangée à côté de la première (« 2e passe ») et sert de base à la fusion. Seulement si la bouffée dépasse 3 dB (un bruit sans rythme donne 0,3 dB), sur les cartes au trait à 120 lignes/min.
- **Calcul séparé** (`core/chart_job.py`) : la recherche d'échos (2.43.0) et de QRM se fait dans un autre programme, à priorité basse. Dans un fil de la station, elle ralentissait l'interface : au contrôle automatique, l'essai de l'interface dépassait 100 s.
- **Recadrage** : une image du DWD qui va jusqu'au bord laissait ses 10 à 12 dernières colonnes à gauche de la feuille (vœux du DWD du 27/12, carte des glaces du 26/12). Le phasage étant reçu, rien n'était vérifié ensuite. La coupure nette de l'encre est maintenant cherchée à l'archivage. Sur 579 images disponibles : ces deux cas trouvés, et deux petites images d'essai artificielles. test_v2440.

# Version 2.43.0 (27/12/2026) — échos de propagation : les deux trajets sont séparés, puis additionnés

Demande de F4NMK : « il faut comprendre la physique derrière tout cela et ne pas faire seulement des ajustements à la louche ». Nouveau module `dsp/multipath.py`.

- **Modèle** : l'émetteur envoie une amplitude constante et deux fréquences. L'ionosphère en rend plusieurs copies décalées de 0,5 à 2 ms, dont la force et la phase varient lentement. À chaque trait, un démodulateur FM suit la copie la plus forte ; quand elles se relaient, le bord du trait saute de la valeur du retard (1 ms = 3,6 points). Aucune AGC et aucun filtre ne peut corriger cela.
- **Mesuré sur les vrais sons du 27/12** : excursion du DWD 421 Hz (425 annoncés) ; la voie de propagation fait flotter la fréquence de 0,3 Hz (DDK3) à 0,5 Hz (DDH3). Un écho d'environ 1,5 ms apparaît sur une partie de la carte DDH3 de 19:15, trop faible pour gagner à être séparé ; aucun écho net sur les autres sons du soir.
- **Méthode** : fréquence exacte retrouvée ; retard le plus vraisemblable cherché de 0,7 à 2 ms ; suite de points noirs et blancs la plus probable compte tenu des deux trajets (Viterbi, chaque hypothèse suit son propre canal) ; chaque trajet isolé en retranchant l'autre ; remise à l'heure et en phase ; addition en proportion des forces ; décodage habituel ensuite.
- **Banc** (vraies cartes, fréquence et retard inconnus du décodeur, deux trajets à fading indépendant), détails retrouvés, 1 = tous : 12 situations avec écho, moyenne 0,71 → 0,82 (0,93 sans aucun écho) ; 11 améliorées, 1 un peu moins bonne (0,69 → 0,67, S/N 12 dB). **Aucune vraie carte fortement brouillée par un écho n'a encore été essayée** : leur son n'était pas gardé.
- **Emploi** : en arrière-plan après chaque carte, seulement si le modèle n'explique le signal qu'à un retard précis (creux de vraisemblance d'au moins 5 % ; banc : 6 à 35 % avec écho, 1 à 2 % sans) et si le S/N dépasse environ 4 dB. Sur les vrais sons du 27/12 au soir : 1 à 4 %, donc rien n'est changé à ces cartes. La carte recombinée est rangée à côté de la première (« 2e passe » de l'historique) et sert de base à la fusion. Le journal donne le retard et la part de puissance. Cartes au trait à 120 lignes/min seulement, pas les images satellite.
- **Fusion** : les copies précédentes étaient encore prises dans leur ancienne seconde passe, moins bonne (oubli de la 2.42.0). Corrigé.
- Trois trajets : essayé au banc avec le même modèle à deux trajets, 0,68 → 0,75. test_v2430.

# Version 2.42.0 (27/12/2026) — cartes faibles bien plus propres, réglées sur de vrais sons

Analyse des sept sons de cartes envoyés par F4NMK le 27/12 au soir. **Première mesure sur un vrai signal** : la carte DDH3 de 19:15 (S/N 2 à 7 dB) est la rediffusion d'une carte reçue nette sur DDK6 à 13:43. Les deux ont été superposées, et la carte propre sert de modèle pour noter chaque réglage (1 = tous les détails retrouvés).

- **Décodeur** : la boucle à verrouillage de phase ne sert plus du tout à la carte affichée (elle servait encore sous 3 dB). Carte restaurée, boucle → discriminateur : 0,66 → 0,70 telle que reçue ; même son avec du bruit ajouté, 0,53 → 0,64, 0,42 → 0,56 et 0,28 → 0,40. Une seule carte réelle ; le bruit des trois derniers essais est ajouté par calcul.
- **Fusion des rediffusions** : part toujours de la première passe. La seconde passe est moins bonne à tous les niveaux essayés (0,58 contre 0,64 ; 0,48 contre 0,56 ; 0,34 contre 0,40). Elle reste archivée quand le signal est au seuil.
- **Filtre large** : essayé à ce niveau et écarté (0,70 → 0,66, puis 0,64 pour le plus large). Le réglage étroit en dessous de 13 dB est confirmé.
- **Message « échos de propagation » faux** : les deux cartes GYA3 de 17:11 et 17:23 étaient noyées dans le bruit (−0,2 et 1,8 dB), sans rapport avec des échos. Sous 4 dB, le journal dit maintenant « signal trop faible », et ces cartes ne comptent plus contre la fréquence.
- **Fermeture gelée** : après la mise à jour de 17:43 UTC, la station est restée arrêtée 4 min malgré la garde de la 2.41.1. Le programme entier était gelé, sa propre garde aussi. C'est maintenant le lanceur, un programme séparé, qui l'arrête après 30 s et le relance. Actif après avoir fermé et relancé une fois l'application à la main. La cause du gel n'est pas établie.
- **« Résultats du dernier scan »** (demande de F4NMK) : les dix colonnes tiennent dans la fenêtre, sans défilement horizontal. Textes raccourcis (la fréquence n'est plus répétée dans l'émetteur, l'absorption nulle n'est plus écrite), retour à la ligne si la fenêtre est étroite, fenêtre ouverte assez grande pour toutes les lignes quand l'écran le permet. Le texte complet de chaque case est dans son infobulle. Même tableau dans Réglages › plan de réception.

# Version 2.41.2 (27/12/2026) — un plantage possible du programme supprimé

- **Cause** : la surveillance de blocage (2.14.7) relevait l'état de tous les fils par `faulthandler.dump_traceback_later`, sans tenir le verrou de Python. Quand l'interface restait occupée plus de 30 s pendant que d'autres fils travaillaient, ce relevé pouvait faire planter tout le programme. Le contrôle GitHub de la 2.41.1 s'est arrêté ainsi. Reproduit isolément : 3 plantages sur 3 avec, 0 sur 2 sans.
- **Remplacée** par `core/freeze_watch.py`, qui lit les mêmes piles en tenant le verrou. Même fichier `blocages_interface.txt`.
- Autotest : pile de tous les fils écrite en cas de plantage, texte affiché ligne par ligne ; test_v2412.

# Version 2.41.1 (27/12/2026) — mise à jour : la station redémarre toujours

- **Redémarrage bloqué** : le 27/12, mise à jour appliquée à 14:07 UTC, station arrêtée jusqu'à 15:41. Trois redémarrages sur huit étaient dans ce cas depuis le 25/12 (écarts de 9, 18 et 94 min, au lieu de 4 s). Le journal s'arrête juste avant la fermeture de l'audio et du port série ; la cause exacte n'est pas établie. Si le programme n'est pas sorti après 20 s, il est maintenant arrêté et le gardien le relance. L'état du blocage est écrit dans `configuration/demarrage/fermeture_bloquee.txt`.
- **Audio gardé** : 12 dernières cartes au lieu de 6 (environ 160 Mo).
- **Décodeur de la 2.41.0 sur un son réel** (GYA4, 27/12 à 15:47) : traits et chiffres plus fins, papier plus propre après restauration. L'ancien réglage aurait employé la boucle sur 99 % des lignes de cette carte pourtant nette. Une seule carte, jugée à l'œil.
- **Essayé et écarté** : soustraction de l'écho estimé d'après la carte décodée. Au banc : 0,62 → 0,50 pour un écho de 1 ms. Le même calcul parti de la carte exacte donne 0,92 : l'écho est effaçable en principe, mais il manque un point de départ assez bon.
- Essai de l'interface : fermeture bloquée simulée dans un vrai programme.

# Version 2.41.0 (27/12/2026) — cartes : les échos sont mesurés, le décodeur est réglé sur les petits chiffres

Demande de F4NMK : « revois complètement les AGC et les mesures de correction, car le résultat n'est pas très bon. Quelque chose doit nous échapper. » Analyse de ses 54 cartes du 25 au 27/12 et essais au banc HF.

- **Ce qui échappait : les échos de propagation** (`dsp/echo.py`). Sur DDK3 en milieu de journée, l'onde arrive par plusieurs trajets décalés de 1 à 2 ms : les traits tremblent d'une ligne à l'autre et les chiffres se brouillent, alors que le signal est fort et le fond blanc. Le S/N, le S-mètre et l'AGC ne le voient pas. Le 27/12 à 11:11, sur une même carte, tremblement de 1,9 à 2,4 px sur DDK3, puis 0,7 à 0,9 après le passage sur DDK6. Au banc, un écho de 1 ms à 30 dB de S/N abîme bien plus la finesse (0,59) qu'un signal faible sans écho (0,92 à 12 dB).
- **Relève sur échos** : traits dédoublés pendant 2 min → essai de 24 s sur une fréquence plus haute du DWD, gardée si le tremblement baisse d'au moins 20 %. Le tracé continue. Le tremblement est aussi retenu 1 h 30 par fréquence et compte dans le choix avant chaque carte. Il est écrit au journal et dans la fiche (`tremblement_px`).
- **Décodeur** : la boucle à verrouillage de phase s'enclenchait sous 16 dB, donc sur presque toutes les cartes. Elle avait été jugée sur l'image brute ; or son bruit en tirets résiste à la restauration. Elle ne sert plus que sous 3 dB. Finesse de la carte restaurée, avant → après : 10 dB 0,90 → 0,96 ; 4 dB 0,83 → 0,91 ; fading moyen 14 dB 0,55 → 0,62 ; fading fort 0,40 → 0,52. Filtre plus large dès 13 dB (19 auparavant). Le gain porte sur les petits textes : sur une carte d'isobares sans texte à 6 dB, il est nul (0,956 → 0,958).
- **Seconde passe** : reste archivée, avec l'ancien décodage, pour comparer les deux sur la même carte. Elle ne sert de base à la fusion qu'au bord du bruit.
- **Retour de Northwood vers le DWD** : 4 min avant la carte au lieu de 2, pour que la comparaison des fréquences ait lieu. Le 27/12 à 12:34, une seule écoute de 5 s avait écarté DDK6.
- **Cartouche faux** : la seconde passe inscrivait la fréquence écoutée au moment où elle finissait. La carte de 11:01 reçue sur DDK6 portait « DDH3 · 3855.0 kHz ».
- **Audio des 6 dernières cartes gardé** (dossier « audio » du jour, 11 kHz, environ 13 Mo pour 10 min), pour redécoder de vraies réceptions.
- **Essayé et écarté** : égaliseur à module constant pour annuler les échos par calcul ; il fait pire (0,61 → 0,45 pour 1 ms).
- **Limites** : le tremblement est mesuré sur de vraies cartes ; les gains du décodeur et la relève sur échos ne sont vérifiés qu'au banc et sur poste simulé.
- Autotest : test_v2410.

# Version 2.40.1 (27/12/2026) — bulletin abîmé : la station cherche une meilleure fréquence

D'après le journal de F4NMK du 27/12, 08:45 à 11:24 UTC. À 10:18, bulletin Méditerranée pris sur DDH7 (7 646 kHz) après un seul relevé « net » du spectre (+16) : reçu à 43 %, texte haché pendant dix minutes. DDK9 (10 100,8 kHz), qui diffuse le même texte, était hors du spectre affiché ; mesurée à 100 % à 10:28.

- **Choix au départ** : une fréquence n'est prise sans mesure que si elle est forte (+20) et régulière (médiane du dernier quart d'heure d'au moins +15). Sinon les fréquences du programme sont comparées, une dizaine de secondes.
- **Pendant le bulletin** : si plus de 8 % des caractères de la dernière minute sont douteux, les autres fréquences du programme sont mesurées et la station passe sur l'une d'elles si elle est nettement meilleure. Le texte déjà reçu est gardé. Deux essais au plus par bulletin, une dizaine de secondes de texte perdue à chacun ; aucun si une carte arrive ou si l'opérateur a choisi la fréquence. Seuil de 8 % réglé au banc HF simulé.
- Jusqu'ici, seul un silence complet déclenchait cette recherche (2.34.0).
- **Limites** : vérifié sur simulateur et sur les relevés de ce journal, pas encore en réception réelle.
- Autotest : test_v2401.

# Version 2.40.0 (27/12/2026) — bulletins bien moins abîmés, AGC adaptée aux cartes

Demande de F4NMK : « obtenir les images et bulletins météo reçus en HF de la meilleure qualité possible », et sa question : « lorsqu'il y a du fading, peut-être configurer AGC à medium ? ».

- **Bulletins RTTY décodés par séquence complète** (`rtty/sequence.py`). L'ancien décodeur attendait chaque front de départ : un parasite coûtait le caractère et souvent les suivants. Le nouveau compare toutes les suites possibles sur la dernière seconde et garde la plus vraisemblable, avec un niveau de chaque tonalité estimé sur ce qui précède **et** ce qui suit. Erreurs au banc : signal faible (−6 dB) 12,3 → 0,3 %, fading fort 8,2 → 1,5 %, fading très rapide 26 → 18 %. Texte affiché 1 s plus tard ; calcul 1 → 3,5 % d'un cœur. NAVTEX inchangé.
- **AGC du poste : MID pendant les cartes, FAST pour les bulletins** (FAST partout jusqu'ici). Avec une AGC rapide, le bruit remonte au niveau du signal dans les creux de fading et passe pour bon ; avec MID, la station reconnaît ces pixels et les répare. Simulation, ressemblance à la carte émise : fading moyen 0,773 → 0,789, orage 0,921 → 0,954, orage et fading 0,774 → 0,813, signal stable inchangé. En RTTY c'est l'inverse, d'où FAST.
- **AGC vérifiée** : écrite puis relue sur le poste à chaque changement de fréquence, et relue à chaque interrogation ; l'affichage montre le réglage réel, même tourné à la main. Écart signalé au journal. La fiche de chaque carte garde l'AGC employée.
- Réglages › Radio : « AGC du poste pendant les cartes », MID ou FAST pour comparer sur l'air. Essais de l'installation : toujours en FAST, pour que les S-mètres restent comparables aux mesures précédentes.
- **Essais de l'installation** : rappel de mettre l'accordeur automatique en BYPASS avant de mesurer. Simple texte : la station ne commande pas l'accordeur (commande CI-V 1C, refusée par le garde-fou d'émission).
- **Nom du montage** : coupé à 60 caractères, il perdait la fin des descriptions longues (« … + choke s ») ; 120 désormais.
- **Essayé et écarté** : choix de la fréquence avant une carte. Rejouée sur 18 relevés réels des 25 et 26/12, une règle tenant mieux compte de la force du signal donne 0,729 contre 0,728 (maximum possible 0,754) : la règle actuelle est gardée.
- **Limites** : gains mesurés sur simulateur (canal HF et AGC simulés), pas encore sur de vraies réceptions. Dans le suivi du signal, le S-mètre peut lire un peu plus haut en MID : ne pas comparer ces niveaux à ceux d'avant la 2.40.0.
- Autotest : test_v2400.

# Version 2.39.3 (25/12/2026) — antenne coupée et son à zéro : dits clairement

D'après les journaux du 25/12 après-midi.

- **Antenne coupée** : S-mètre à zéro, bruit compris, alors que la même fréquence donnait au moins S4 dans le quart d'heure. Bandeau d'alerte, durée au journal, liste des coupures des 3 derniers jours dans « Essais de l'installation › Cartes et suivi ». Mis au point sur les coupures de 14:28 à 14:35 UTC (câbles manipulés par l'opérateur) : la station les avait prises pour du fading et essayé DDH3 puis DDK6 pour rien. Pendant une coupure, la relève et le préampli automatiques attendent.
- **Son du poste à zéro** : après le redémarrage de 14:17 UTC, l'audio est resté à zéro exact pendant 3 minutes alors que le poste répondait ; le scan entier a été fait sur du silence, sans un mot. La station le signale maintenant au bout de 12 s et rouvre l'entrée audio (trois essais). La cause de ce silence n'est pas connue, et la réouverture n'est vérifiée que sur poste simulé.
- Autotest : test_v2393.

# Version 2.39.2 (25/12/2026) — premières mesures réelles : verdict corrigé, recherche du VDSL

- **Verdict trompeur** sur les deux premières mesures de F4NMK (IC-705, 2 h 30 d'écart) : « Bruit inchangé » alors que le bruit baissait de 5 dB à 3,8 MHz et montait de 15 dB à 10,1 MHz. Des bandes en sens contraire, ou plus d'une heure entre les mesures, ne donnent plus de conclusion.
- **Recherche du VDSL** dans chaque mesure : bruit comparé de part et d'autre de 5,2, 8,5, 12 et 17,664 MHz, limites du plan de fréquences VDSL2 autorisé en France. Idée venue de ces mesures : bruit fort à 5,3, 7,9 et 13,9 MHz, plus faible à 10,1, presque nul à 18 MHz. Vérifié sur poste simulé ; à confirmer sur le terrain.
- Durée réelle constatée sur l'IC-705 : 54 s pour les deux tours ; environ 1 min 20 avec cette recherche.

# Version 2.39.1 (25/12/2026) — essais de l'installation : mesurer au bon moment

- La mesure était refusée moins de 4 minutes avant une carte : pendant les séries du DWD (une carte toutes les 12 minutes), aucun créneau. Marge ramenée à 3 minutes.
- Moment occupé : bouton **« Mesurer dès que possible »** (la fenêtre attend et lance la mesure), et **« Mesurer maintenant, quitte à manquer la prochaine carte »**, utile pour une rediffusion. Une carte déjà en cours n'est jamais coupée.

# Version 2.39.0 (25/12/2026) — essais de l'installation : antenne, câble, choke

Demande de F4NMK en posant ses chokes : « quelque chose pour tester l'installation et avoir disponible toutes les données du signal permettant d'en déduire quelque chose ». Des captures d'écran prises à des réglages différents ne se comparaient pas.

- **Réception › Essais › « Antenne, câble, choke : mesurer et comparer… »** (`radio/install_test.py`, `app/install_watch.py`, `qt/install_view.py`). On nomme le montage en place, on mesure (≈ 1 min 30), on change une chose, on mesure de nouveau.
- **Mesure toujours identique** : P.AMP 1, atténuateur et NR coupés, gain RF au maximum. S-mètre sur 21 fréquences libres de 3,8 à 24,6 MHz (le bruit) puis sur cinq émetteurs du DWD (le signal), deux fois. Réglages de départ remis ; réception seule.
- **Comparaison en clair** : gain réel, simple perte, bruit nouveau, fading probable, aucune différence mesurable, ou coupure / court-circuit. L'écart entre les deux tours fixe le plus petit écart retenu.
- **Cartes et suivi** : les cartes archivées sont rangées selon le montage en place à leur heure (une pose oubliée se déclare après coup) ; suivi continu du signal, une ligne toutes les 20 s (`journaux/signal_AAAA-MM-JJ.csv`, 30 jours gardés).
- **Toutes les données** : valeurs brutes du S-mètre à l'écran, et un zip unique à envoyer.
- **Limites** : dB indicatifs, l'échelle d'un S-mètre n'est pas étalonnée. Vérifié sur poste simulé (choke efficace, perte, parasite, coupure, douze paires identiques avec fading sans faux verdict) ; pas encore sur un vrai poste. Durée estimée, à confirmer. Les fréquences dites libres peuvent être occupées par moments : la médiane de trois l'atténue.
- Autotest : test_v2390 (12 vérifications).

# Version 2.38.0 (25/12/2026) — le temps chez vous, par une IA embarquée

Demande de F4NMK (« un moteur IA embarqué capable d'aider à la prévision météo à quelques heures du secteur de l'opérateur », qui pose des questions simples, fiable et peu gourmand).

- **Onglet « 🏠 Chez vous (IA) »** du bulletin météo (aussi dans le menu Bulletins) : prévision à terre de maintenant à +12 h, avec pluie, vent, température, ciel et risques de rafales, d'orage, de brouillard et de fortes pluies. Refaite à chaque réponse. Reprise dans le bulletin compilé et le rapport en un clic.
- **Le modèle** : réseau de neurones de 20 200 paramètres, fichier de 156 Ko, aucune dépendance de plus, aucun accès Internet ; quelques millisecondes par prévision. Appris sur les observations SYNOP de Météo-France 2012-2022 (39 villes, Licence Ouverte).
- **Ce qu'il utilise** : SYNOP / SHIP des bulletins RTTY (pression, pente du champ de pression), GRIB Winlink, station météo, réponses de l'opérateur. La prévision officielle du DWD est rappelée à côté, sans entrer dans le calcul. Les images des cartes ne sont pas lues automatiquement : deux questions demandent à l'opérateur ce qu'il y voit.
- **Les questions** : douze, sans matériel particulier, classées selon le doute qu'elles enlèvent à cet instant. Une réponse remplit aussi « Observations locales ».
- **Mémoire du lieu** : chaque prévision est comparée aux réponses suivantes ; score affiché, vent, température et brouillard corrigés, de façon bornée.
- **Contrôles** sur 2023-2024, années non apprises, 39 villes, toutes réponses données : pluie ou temps sec juste à 89 / 86 / 80 % (0-3, 3-6, 6-12 h), contre 84 / 84 / 77 % pour le climat seul ; vent à une force près 93 / 90 / 87 % ; température à 2 °C près 82 / 72 / 64 %. Les fiabilités annoncées sont tenues à 2 points près. Deux ans rejoués à travers le code de l'application, avec cinq réponses toutes les 3 h.
- **Corrigé avant publication** : la première version du modèle reconnaissait les villes à leur climat et se trompait entre deux stations (26 à 30 % de risque de rafales au Cannet sans aucune donnée, contre 5 % attendus). Réappris avec des climats volontairement variés.
- **Limites** : France métropolitaine sous 500 m, rien au-delà de 300 km ; rafales sans doute un peu sous-estimées (relevés toutes les 3 h). Vérifié sur des observations passées, pas encore en usage réel.
- GRIB : pente du champ de pression calculée autour de la position. Autotest : test_v2380 (12 vérifications), 515 au total. Un premier passage s'était arrêté sur un plantage natif du banc d'essai, non reproduit au second (déjà vu une fois le 22/12, avant cette version) ; la trace native est désormais gardée à chaque essai. Apprentissage reproductible : `outils/ia_meteo/`.

# Version 2.37.1 (23/12/2026) — « Offrir un café » dans À propos

- Aide › À propos : bouton « Offrir un café (PayPal) », demandé par F4NMK. Le lien s'ouvre dans le navigateur seulement au clic ; rien d'autre ne change.

# Version 2.37.0 (22/12/2026) — messages APRS reçus, aide pour en envoyer

Demande de F4NMK (« vérifier le fonctionnement de l'APRS » et compléter l'aide pour recevoir et envoyer des messages).

- **Messages APRS lus.** Ils étaient décodés puis perdus : seule la nature de la trame allait au journal. Messages et bulletins (BLN…) sont maintenant gardés dans Bulletins › « Messages APRS reçus… » et notés au journal ; ceux adressés à l'indicatif de l'opérateur sont signalés. Un message répété ou relayé n'apparaît qu'une fois par demi-heure ; un message remis sur l'air par une passerelle porte le nom de son vrai expéditeur. Valable aussi avec le second récepteur SDR.
- **Toujours aucune émission** : pas d'accusé de réception, l'expéditeur peut donc répéter son message. C'est dit dans la fenêtre et dans l'aide.
- **Aide F1 « Messages APRS »** et guide français / anglais : réglages de l'IC-705 (FM-D, DATA MOD, USB SEND sur le port B) et du FT-991A, Dire Wolf, logiciel de messages, règles d'usage.
- Accents des messages et commentaires APRS lus (UTF-8, sinon Latin-1).
- Autotest : test_v2370 ; règle jour / nuit RTTY vérifiée sans dépendre de la prévision du jour. Vérifié sur signaux simulés ; aucune réception APRS réelle n'est encore constatée.

# Version 2.36.0 (22/12/2026) — moins de lignes perdues, préampli automatique plus calme

Journaux de F4NMK relus du 12 au 22/12.

- **Relève en cours de carte.** 40 essais d'une autre fréquence : 10 réussis, 30 sans gain, dont 23 vers une fréquence muette ; 8 fois elle venait d'être mesurée muette. Chaque essai raté coûte une quarantaine de lignes. Désormais une fréquence mesurée muette depuis moins de 10 min n'est pas essayée, et un essai où rien n'arrive est abandonné après 6 s au lieu de 18 (10 s pour un effondrement). Une fréquence qui sort d'un creux est écoutée jusqu'au bout.
- **P.AMP automatique.** 410 changements de cran, environ 105 essais de montée, 10 gains confirmés (3 855 et 10 100 kHz). Les essais inutiles de suite sur une même fréquence s'espacent : 5, 15, 45 puis 60 min. Un gain confirmé, ou 3 h sans essai, remet le délai à 5 min ; chaque fréquence a son propre délai.
- **Le bruit gêne-t-il la réception ?** (question de F4NMK) La ligne S/N porte un verdict en clair : bruit faible (20 dB et plus), moyen (10 à 20), fort (5 à 10), trop de bruit (moins de 5) ; « signal faible » si le S-mètre est sous S7. Repères tirés de 86 cartes. L'essai du poste mesure aussi le bruit de chaque fréquence (S-mètre et S/N en P.AMP 1), pour comparer avant et après un choke.
- **Essai du poste** passé sur l'IC-705 de F4NMK (2.35.0, 16:57 UTC) : tout conforme, fréquence et préampli remis. Rapport corrigé : la carte son y est nommée (« périphérique non nommé ») et le temps de changement de fréquence donné en millisecondes (« 0.0 s »).
- Autotest : test_v2360 (4 vérifications). Vérifié sur simulateur seulement.

# Version 2.35.0 (22/12/2026) — postes Icom et Yaesu : compatibilité revue, essai du poste

Demande de F4NMK (« s'assurer qu'elle fonctionnera correctement avec du matériel ICOM et YAESU »). Code relu commande par commande face aux manuels CAT FT-991A et FTDX10 et aux tables de Hamlib ; simulateurs rendus stricts : chaque modèle refuse désormais ce que le vrai refuse. **Aucun de ces postes n'a été essayé en vrai**, sauf l'IC-705.

**Icom**
- **Bloquant, corrigé : tout Icom autre que l'IC-705 était refusé par le scan** (« Modele non IC-705 ») ; chaque fréquence était rejetée et le décodage coupé après le premier scan. Reproduit sur un IC-7300 simulé avec la 2.34.2. Profil de réception propre aux autres modèles : mode USB et fréquence exigés, tout réglage refusé par le poste est noté une fois et n'est plus demandé. Les menus de l'IC-705 (1A 05 …) ne sont jamais écrits sur un autre modèle.
- Atténuateur : valeur acceptée par le modèle (20 dB, sinon 18, 12 ou 10). Préampli : nombre de crans constaté.
- IC-7300MK2 et IC-7760 reconnus ; IC-9700 et IC-905 : l'opérateur est prévenu que le poste ne reçoit pas la HF.
- Profil de l'IC-705 inchangé.

**Yaesu**
- **Largeur du filtre FI** : 500 Hz par défaut en DATA, pour 900 Hz à recevoir ; ouverte à 3 000 Hz (2 400 Hz selon le modèle) puis relue. Commande inconnue sur FT-450 et FTX-1 : l'opérateur est prévenu.
- **Fréquence à 8 chiffres** sur FT-450, FT-950, FT-2000, FTDX1200, FTDX3000 et FTDX5000 : le logiciel en envoyait toujours 9, le poste refusait.
- **Menu CAT RTS = ENABLE (réglage d'usine)** : poste muet tant que la ligne RTS est basse ; elle est levée, sur le port CAT « Enhanced » seulement, si le poste ne répond pas.
- Réponse « ?; » d'une commande refusée : ne passe plus pour la réponse de la commande suivante. FT-817/857/897 : octet d'accusé lu après chaque réglage ; préampli et atténuateur annoncés absents. Deux bits d'arrêt, comme dans les manuels.

**Jamais d'émission : lignes série**
- DTR était levée à l'ouverture de chaque port. Sur un poste ou une interface réglés « émission par DTR », c'était une émission. DTR et RTS restent basses ; DTR n'est levée que sur la prise USB propre d'Icom (IC-705) si le poste ne répond pas autrement.
- Le port « Standard » des Yaesu (PTT) n'est plus jamais ouvert.

**Essai du poste** (Réglages › Diagnostics et fichiers) : 30 s, réception seule, entre deux cartes ; fréquences, mode, filtre, préampli, atténuateur, S-mètre, audio, bande passante ; réglages de départ remis ; rapport à transmettre.

Autotest : test_v2350 (7 vérifications : 8 Icom, 8 Yaesu, FT-817) et scan complet sur IC-7300 simulé. Essai Qt : 27 fonctions.

# Version 2.34.2 (22/12/2026) — fréquence muette à l'heure d'une carte : essai immédiat des sœurs

- **Carte de 11:35 chez F4NMK (2.34.0).** À 11:31, DDK6 (13 882 kHz) portait bien (67 % utile). Il est devenu muet vers 11:33, à la limite de la MUF. La carte de 11:35 a commencé sans être entendue ; le test de fading de 11:36:00 est passé seul sur DDK3 (60 % utile) et la carte a été reprise à 11:36:46 : 1 159 lignes sur ≈ 1 250, sans son haut, rangée dans « partielles ».
- Désormais, de 5 min avant à 3 min après l'heure d'une carte DWD, une fréquence muette depuis 45 s environ fait essayer les sœurs tout de suite (un passage de 5 s chacune), deux fois au plus par carte. Le même cas aurait été traité avant le START. Jamais contre un choix opérateur, jamais pendant un tracé.
- La règle de la 2.34.1 (rien dans les 3 min après l'heure d'une carte) reste valable tant que la fréquence écoutée porte.
- Autotest : nouvelle vérification dans test_v2340. Vérifié sur simulateur seulement.

# Version 2.34.1 (22/12/2026) — pas de test de fading juste après l'heure d'une carte

Première demi-heure de la 2.34.0 chez F4NMK (installée seule à 11:02 UTC, entre deux cartes).

- **Test de fading vu en service.** 11:23 : DDK6 (13 882 kHz) avait 37 % de creux depuis 5 min → DDK6 64 % utile, DDK3 53 %, DDH3 12 % : DDK6 gardé. 11:30, avant la carte de 11:35 : 67 %, 48 % et 12 %, DDK6 gardé.
- **Corrigé :** le test de 11:23 est parti à 11:23:14, 14 s après l'heure d'une carte DWD ; son START aurait pu tomber pendant les écoutes. Le test attend désormais que 3 min soient passées depuis l'heure de la carte.
- Autotest : test_v2340 complété.

# Version 2.34.0 (22/12/2026) — test de fading, bulletins RTTY relevés par une fréquence sœur, écrans et réglages allégés

Audit complet demandé par F4NMK le 22/12 (« vois si possibilité de simplifier… », « peut-être rajouter un test de fading pour déterminer la meilleure fréquence »), sur ses journaux du 19 au 22/12.

**Choix de la fréquence : test de fading**
- Constat du 22/12 : à 06:26 et 06:42, contrôle évité parce que DDH3 (3 855 kHz) était bon à l'instant même (79 %), entre deux creux ; à 06:46, deux écoutes de 12 s ont gardé DDH3 contre DDK3 ; à 06:52, F4NMK est passé à la main sur DDK3 (7 880 kHz), à +31 dB trois minutes plus tard.
- Mesuré sur 86 cartes : deux mesures à 30 s d'écart sont déjà indépendantes ; une seule écoute, même de 12 s, se trompe de ± 31 points sur la qualité de la carte entière, trois mesures espacées de ± 20.
- Nouvelle mesure, la « part utile » (SNR / 20 dB, borné entre 0 et 1, en moyenne) : elle suit les pixels fiables des cartes (corrélation de rang 0,88 ; pixels fiables ≈ 45 + 0,43 × part utile, ± 5 points). Module `hybrid/stability.py`.
- Avant chaque carte DWD : trois passages alternés de 5 s par fréquence au lieu d'une écoute de 12 s, plus la mémoire des dernières minutes. Sur des séries simulées à partir des SNR réels, bonne fréquence choisie 88 % du temps au lieu de 81 %.
- En attente de carte : part utile sous 60 % depuis 5 min → même test sans attendre (au plus toutes les 8 min, jamais à moins de 5 min d'une carte ni contre un choix opérateur). « Qualité déjà optimale — scan évité » exige désormais 5 min stables.
- Pendant une carte : la relève sur fading compare les parts utiles (le 21/12 à 11:44, DDK3 à +17,9 dB et 22 % de creux avait été refusé au profit de DDK6 à +10,6 dB et 35 %) ; deux essais par carte au lieu d'un, à 5 min d'écart.
- Porteuse blanche du DWD entre deux cartes reconnue comme preuve que la fréquence passe (DDK3 à +30 dB était classé « 30 %, inactif »).

**Bulletins RTTY**
- Nuit du 21 au 22/12 : dix bulletins sur dix abandonnés après 1 à 2 min de silence sur une seule fréquence, sans carte à venir. Désormais les fréquences du même programme (DDK2, DDH7, DDK9) sont mesurées et le bulletin continue sur celle qui porte ; trois essais au plus, jamais si une carte commence dans les 2 min 30. Le texte déjà reçu est gardé.
- Mesures toutes au niveau du bruit (moins de 15 %) : la prévision ou l'heure choisit la fréquence, plus le hasard (DDK9, 10 100 kHz, retenu la nuit avec 5 ou 6 %).

**Solidité**
- Une erreur pendant une mesure (veille, test de fading) laissait l'automatisme arrêté pour de bon : il est libéré au bout de 2 min.
- Relève abandonnée faute de réponse du poste en 30 s : c'est désormais écrit dans le journal (le retour se faisait sans un mot).
- Journal : une seule ligne quand seule la durée change dans la décision (« Aucune carte depuis 57 min », 58, 59…).

**Écrans et réglages allégés (rien n'est supprimé)**
- Menus : 6 au lieu de 7 (Winlink rejoint Bulletins), entrées en double retirées, essais et fichiers de diagnostic regroupés.
- Réglages : sections facultatives ou automatiques repliées (second récepteur, APRS, stations texte, secteur, vigilance, station météo, décodage) ; l'onglet Plan de réception passe de 2 100 à 1 000 pixels de haut.
- Mesures : une seule ligne de qualité (mode en cours) et une ligne « Stabilité » (part utile et creux des 5 dernières minutes).
- Panneau de droite resserré : tout tient sans défiler à 1920 × 1080.
- Corrigé : cases à cocher presque invisibles en présentation radioamateur ; journal resté sur d'anciennes lignes après un défilement (il revient aux dernières au bout de 5 min).
- Corrigé : tableaux aux colonnes trop courtes sur un écran à 125 % (« compl… », « 1388… », « Carte … ») dans l'historique, les stations, les réceptions et Winlink ; colonne « Contenu » des réceptions vide pour les cartes, elle donne maintenant le titre du programme.

Constaté sans être une anomalie : le 22/12, les cartes de vagues DWD de 08:30, 08:42 et 08:54 n'ont eu aucun START alors que DDK3 portait à +26 / +38 dB ; le 21/12, celles de 08:42, 08:54 et 09:06 étaient déjà muettes.

Autotest : test_v2340 (8 vérifications). Essai Qt : 26 fonctions. Test de fading et relève RTTY vérifiés sur simulateur seulement : à juger sur les prochaines réceptions. Autotest complet : 485 vérifications, dont une corrigée ensuite (horloge du test de relève). Un premier passage s'était arrêté sur un plantage natif de Python, non expliqué et non reproduit ensuite ; l'autotest en garde désormais la trace.

# Version 2.33.6 (20/12/2026, audit de jour n°3) — veille juste avant une carte : pas de retour sur une fréquence muette

Audit des journaux de F4NMK, de 13:00 à 16:00 UTC (2.33.4 installée à 13:09, 2.33.5 à 13:59, entre deux cartes).

- **Carte de 13:56 manquée.** DDK6 est devenu muet pendant la carte de 13:44 : signal perdu à 13:51, fin de carte à 13:54:47. La veille de propagation de 13:55 a trouvé DDK3 actif (62 %) puis, comme toujours, est revenue sur la fréquence de départ DDK6, 50 s avant la rediffusion de l'analyse de 13:56. Cette carte n'a été rattrapée qu'en cours de route, sur DDK3, après le redémarrage de la mise à jour (rangée dans « partielles »). La comparaison avant la carte (2.33.1) n'avait pas pu se faire : la carte précédente traçait encore quand elle aurait dû commencer.
- Désormais, quand une carte de la famille commence dans moins de 4 min 30, la veille mesure les fréquences sœurs et aussi la fréquence de départ. Si celle-ci ne porte rien alors qu'une sœur ouverte est active (au moins 50 %, et 20 points de mieux), le poste attend la carte sur la sœur. Le journal l'indique : « carte de HH:MM UTC attendue : DDK6 muet, DDK3 retenu ». Jamais en choix manuel de station ni en mode MANUEL.
- Constaté sans être une anomalie du logiciel :
  - comparaison avant la carte : DDK6 retenu à 13:16 (carte de 13:20 prise depuis son START), DDK3 gardé à 15:05 ;
  - relève sur fading essayée 4 fois, sans gain : retour aussitôt, carte jamais coupée ;
  - cartes de 13:31, 13:43, 13:54, 14:44, 15:04, 15:19, 15:40 et 15:55 archivées ; bulletins DDK9 de 14:13 (interrompu à 14:24 pour la carte de 14:25, gardé) et DDH7 de 15:57 archivés ;
  - ni gel ni perte audio ; mémoire privée de 984 Mo à 1059 Mo en 2 h, à surveiller.
- Autotest : nouvelle vérification dans test_v2330 ; veille, programme et propagation : 41 vérifications conformes.

# Version 2.33.5 (20/12/2026, suite de l'audit n°2) — pas de bulletin devant une carte dont le phasage vient d'être reconnu

- Le 20/12 à 10:30:23, juste après le redémarrage de la mise à jour, le scan avait reconnu le phasage de la carte de 10:29 sur DDK3. La station est pourtant partie vers le bulletin DWD de 10:15, déjà entamé : l'heure de la carte était passée de 83 s, et la règle « cartes prioritaires » ne regardait que la minute qui suit l'heure d'une carte. La carte n'a été reprise qu'à 10:32:57, sans son haut.
- Désormais, quand un scan vient de reconnaître une carte (structure WEFAX) sur la fréquence retenue, aucun bulletin ne passe devant pendant les 3 min qui suivent l'heure de la carte. Sans signal reconnu, la règle reste d'une minute : un START reçu sans aucune ligne tracée 2 min après laisse le bulletin se faire (2.9.8).
- Autotest : 136 vérifications (programme, Athènes, scans, bulletins) conformes.

# Version 2.33.4 (20/12/2026, audit de jour n°2) — pas de mise à jour juste après l'heure d'une carte

Audit des journaux de F4NMK, de 09:38 à 13:00 UTC (2.33.1 → 2.33.3, installées seules).

- **Mises à jour à contretemps.** La 2.33.2 s'est installée à 10:29:01 et la 2.33.3 à 11:35:01, chaque fois une seconde après l'heure d'une carte DWD (10:29 et 11:35). Le START et le phasage arrivent dans la première minute, avant toute ligne tracée : la station redémarrée les a manqués, et les deux cartes ont été rangées dans « partielles » (haut de carte manquant). Désormais, en plus des 4 min avant chaque carte, rien n'est installé pendant les 3 min qui suivent son heure ; ensuite, une carte qui trace bloque déjà la mise à jour.
- Constaté sans être une anomalie du logiciel :
  - relève sur fading (2.33.0) déclenchée 7 fois : 2 réussies (10:37 et 10:53 vers DDK6, SNR médian ≈ +21 dB contre ≈ +7 dB), 5 sans gain avec retour aussitôt ; relève sur effondrement : réussie à 10:41, sans gain à 12:40 ;
  - comparaison avant la carte (2.33.1) faite 5 fois, la fréquence écoutée gardée chaque fois (écarts trop faibles) ;
  - 12:34 : fermeture de la session Windows (arrêt ou redémarrage du PC), station fermée proprement puis relancée à 12:37 ; la carte de 12:36 n'a été prise qu'en cours de route ;
  - bulletin DDK9 de 12:00 archivé (fiabilité 100 % [A]) ; ni gel ni perte audio ; mémoire privée ≈ 0,9-1 Go et stable dans chaque session.
- Autotest : test_v2312 (nouvelle vérification) et test_v2330 conformes.

# Version 2.33.3 (20/12/2026) — textes coupés : fiabilité de la frise des 12 heures, bandeau, téléscripteur

- **Fenêtre Bulletin météo, « Les 12 prochaines heures »** (signalé par F4NMK le 20/12) : sous chaque colonne, « fiabilité D · mesurée 33 % (12) » était plus large que la colonne et coupé des deux côtés (« abilité D · mesurée 33 % (12 »). Les textes dessinés de la frise tiennent désormais dans leur case : police un peu réduite (d'un quart au plus), puis formulation plus courte (« fiabilité D · 33 % (12) », puis « D · 33 % (12) »), et en dernier recours « … ». Même traitement pour l'échéance, la direction et la force.
- **Effets de bord recherchés ailleurs**, avec des captures à 1366 × 768 et à 1920 × 1036, dans les deux présentations :
  - Vue propagation : l'étiquette « maintenant … » (2.33.1) pouvait dépasser du graphique dans une fenêtre étroite. Elle prend une forme courte si besoin ; la légende du bas est traitée de la même façon.
  - Bandeau principal (lignes « ▶ en cours » et « Ensuite / Puis ») et état du téléscripteur : sur un écran étroit, le texte était coupé net au milieu d'un mot. Il se termine maintenant par « … », et le texte complet reste en infobulle.
  - Rien d'autre de coupé : la façade radioamateur abrégeait déjà ses textes.
- La classe `ElidedLabel` passe dans `qt/textfit.py` (avec `fit_text`) ; `qt/widgets.py` la réexporte.
- Essai Qt : 24 fonctions sur 24 (nouvelle : « texte dans sa case »).

# Version 2.33.2 (20/12/2026, audit de jour n°1) — Athènes inaudible : retour au DWD

Audit des journaux de F4NMK, de 08:35 à 10:00 UTC (2.33.0, puis 2.33.1 installée seule à 09:38).

- **Athènes jamais déclarée « non identifiée ».** Le 20/12, le poste est resté sur SVJ4 (8105 kHz) de 09:08 à 09:40 sans rien entendre. Les contrôles de 09:16 et 09:34 n'avaient reconnu aucune émission (rang 0 sur SVJ4 et SVJ4B), alors que DDK3 portait : cartes DWD perdues. La règle de la 2.9.3 (Athènes non identifiée : retour aux cartes DWD pendant 30 min) ne s'appliquait plus quand rien n'était reconnu du tout, depuis que ces mesures valent −∞ (2.27.11). Elle s'applique de nouveau.
- Constaté sans être une anomalie du logiciel :
  - deux mises à jour automatiques (09:07 et 09:38), chacune entre deux cartes, suivies d'un scan complet (≈ 70 s) ;
  - première comparaison avant la carte, à 09:40 : DDK3 +14,3 dB sans creux, DDK6 +2,5 dB avec 71 % de creux, DDH3 fermé → DDK3 gardé, carte de 09:45 reçue sur DDK3 ;
  - bulletin DDK9 de 09:30 archivé ; ni gel ni perte audio ; mémoire privée ≈ 0,9-1 Go, remise à zéro à chaque redémarrage ; fenêtre sans débordement.
- Autotest : une vérification de test_2280 dépendait de l'heure réelle (de jour, la fréquence « adaptée à l'heure » est DDK6 elle-même). Elle ne s'en sert plus ; nouvelle vérification d'Athènes inaudible. test_2280, test_290, test_293, test_v2330 : 40 vérifications conformes.

# Version 2.33.1 (20/12/2026) — comparaison des fréquences sœurs avant chaque carte DWD, repère « maintenant » dans la vue propagation

- **Comparaison avant la carte**, demandée par F4NMK le 20/12 (« à 8h49 UTC le signal est bien plus stable à 13882,5 qu'en 8000 kHz ») : 2 à 4 min 30 avant chaque carte DWD, quand aucune carte n'est en cours, le poste écoute 12 s chacune des fréquences sœurs (DDH3, DDK3, DDK6) et compare leur stabilité : SNR médian, moins 20 points × la part des mesures sous 5 dB. Un signal fort mais haché perd donc face à un signal un peu plus faible mais régulier. Le poste ne part sur une sœur que si elle gagne au moins 3 points ; une seule comparaison par carte ; jamais en choix manuel de station, en mode MANUEL ou pendant une veille APRS ou une session Winlink. Le journal l'indique (🎯 Avant la carte de HH:MM UTC…). Coût : environ 40 s d'écoute entre deux cartes.
- **Vue propagation** (demande du 20/12) : les courbes commencent 3 h avant l'heure actuelle ; un trait cyan marque « maintenant », avec la MUF et la FOT du moment, la fréquence conseillée et la fréquence écoutée (cerclée). La partie passée est grisée ; la vue se rafraîchit chaque minute.
- **Créneau d'Athènes** : le 20/12 à 08:43:07, la station est partie vers Athènes 67 s après l'heure de la carte DWD de 08:42, alors que DDK3 portait fort (+54) et que le START n'était pas encore vu. Après l'heure d'une carte de la famille de référence, le départ attend désormais 5 min (comme le contrôle des fréquences) au lieu de 1.
- **Journal** : l'étalonnage de l'indice de lisibilité n'est plus noté qu'à un changement de coefficient (24 lignes identiques en 4 min pendant la notation des cartes, le 20/12).
- Testé sur simulateur seulement : à juger sur les prochaines cartes DWD.
- Autotest : test_v2330 (4 vérifications), Athènes et priorités (120 vérifications) conformes ; aide F1 « Relève par une fréquence sœur » et « Prévision de propagation » complétées.

# Version 2.33.0 (20/12/2026) — relève sur fading profond (à l'essai)

- Le 20/12 à 08:04, la carte DDK3 (prévision H+108) était rayée par un fading rapide et profond : le SNR passait de 0 à 29 dB plusieurs fois par minute, et un bon tiers des mesures se trouvait sous 5 dB. La relève par une fréquence sœur ne se déclenchait pas, parce que le niveau moyen restait correct : elle n'agissait que sur un effondrement de 60 s.
- Nouveau déclencheur : quand plus d'un tiers des mesures des 2 dernières minutes tombent sous 5 dB, la sœur la plus prometteuse (DDH3 / DDK3 / DDK6) est essayée pendant 16 s sans couper la carte. Elle est gardée si ses creux sont au moins deux fois moins fréquents et son SNR médian au moins égal ; sinon, retour sur la fréquence de départ. Au plus un essai par carte et toutes les 10 min, et toujours dans la limite de 2 relèves par carte. Le journal l'indique (🛟 Fading profond…).
- Essai demandé par F4NMK (« on peut tester ») : à juger sur les prochaines cartes. Un essai sans gain coûte environ 18 s de carte reçue sur la sœur.
- Autotest : test_v2330 (3 vérifications) et relève par effondrement (test_2172) conformes ; aide F1 « Relève par une fréquence sœur » complétée.
- Deux vérifications de l'autotest dépendaient de l'heure réelle : l'essai A/B du NR, refusé si une carte DWD était prévue dans les 4 min (règle de la 2.32.3), et la dernière carte du bulletin, cherchée dans le dossier du jour réel. Elles ne s'en servent plus ; le logiciel livré n'est pas en cause.

# Version 2.32.5 (20/12/2026, audit de nuit n°1) — P.AMP auto : plus d'essai à la baisse pendant une carte ou un bulletin

Audit des journaux de F4NMK, de 21:45 à 23:30 UTC (2.32.2 toujours en service : la 2.32.4 n'était pas encore installée).

- **P.AMP automatique.** Quand le signal est stable, l'automatisme essaie le cran inférieur : c'est une exploration, qui peut attendre. Il le faisait pourtant en pleine réception :
  - le 19/12 à 18:10, en pleine carte DDH3 : P.AMP 0, SNR −4 dB pendant environ 25 s ;
  - à 23:21, en plein bulletin DDK2 : −8,9 dB, caractères perdus ;
  - à 21:08 : « descente refusée », après un essai déjà perdant.

  Cet essai se fait désormais seulement entre deux cartes ou bulletins. En RTTY, un bulletin compte comme en cours tant que du texte est arrivé dans les 20 dernières secondes. Les réactions au fading (cran supérieur, retour) ne changent pas.
- Constaté sans être une anomalie du logiciel :
  - cartes DDH3 de 22:00 (complète) et GYA2 de 23:12 (prise en cours de route, signal faible) archivées ;
  - bulletins DDK9 de 21:55 et 22:15 archivés ;
  - bulletin DDK2 de 23:15 interrompu par la carte GYA de 23:24 (règle « cartes prioritaires ») et non archivé ; avec la 2.32.3, la partie reçue l'aurait été si son texte avait été un bulletin ;
  - ni gel ni perte audio, mémoire stable (≈ 260 Mo).
- Autotest : test_v2312 (10 vérifications), P.AMP automatique (72 vérifications) conformes.

# Version 2.32.4 (19/12/2026) — mise à jour automatique (option)

- **Aide › « Mise à jour automatique »**, demandée par F4NMK le 19/12 : « la nuit je dors ». L'option est désactivée par défaut et mémorisée dans `configuration/mise_a_jour.json`. Quand elle est cochée, chaque nouvelle version publiée sur GitHub est programmée sans question, puis installée avec les mêmes règles que la mise à jour à la main : jamais pendant une carte, une seconde passe, un bulletin, une session Winlink ou une veille APRS, ni à moins de 4 min d'une carte prévue. La station redémarre ensuite seule. Un fichier du programme modifié à la main l'empêche, et le journal le dit une fois.
- GitHub est interrogé toutes les 30 min au lieu de 3 h (lecture seule, git fetch).
- Autotest : test_v2312 (9 vérifications ; l'essai ne lance jamais de « git pull ») ; essai Qt : 23 fonctions sur 23.

# Version 2.32.3 (19/12/2026) — audit du soir : pertes audio, bulletin RTTY perdu, mise à jour mal placée

Audit des journaux de F4NMK du 19/12, de 18:35 à 21:45 UTC (2.31.3 à 2.32.2).

- **Pertes audio de ≈ 1,2 s : la boîte de message du système en était la cause.** Les 6 pertes de la journée (1 140 à 1 200 ms, dont une en pleine carte DDH3 à 21:08, ligne 955) ont toutes eu lieu 4 s après l'ouverture d'une boîte d'information Windows : « le logiciel est à jour », essai du NR, rapport ADRASEC. Inversement, chacune de ces 6 boîtes a été suivie d'une perte. Les messages s'affichent maintenant dans la fenêtre de l'application elle-même, qui ne joue aucun son du système. Le mécanisme exact côté Windows (son du système, pilote audio) n'est pas établi ; la corrélation, elle, est de 6 sur 6.
- **Bulletin RTTY perdu sans message (corrigé).** Le bulletin Atlantique Nord de DDK9 de 21:37 (1 921 caractères de tableaux « SU 20. 12Z: W 5 6-7 ») n'a pas été archivé, et rien n'a été écrit au journal. En quittant le RTTY, l'archivage dépendait de la qualité lexicale des dernières secondes, c'est-à-dire de la boucle RYRY / CQ qui suit le bulletin. Désormais, c'est le texte lui-même qui décide : boucle de service retirée, contenu de bulletin exigé, refus écrit au journal.
- **Boucle de service collée au bulletin.** Quand les fins de ligne sont perdues dans le fading, le bulletin et la boucle « CQ … FREQUENCIES » tiennent sur une seule ligne, et toute la ligne était jetée. Le texte qui précède la boucle est maintenant gardé. Sur le texte du 19/12 : 1 217 caractères gardés, reconnus comme bulletin.
- **Mise à jour différée mieux placée.**
  - Le 19/12, la station a redémarré à 21:35:20, 2 s après l'enregistrement d'une carte DDH3 : la seconde passe de cette carte a été perdue.
  - Elle a été relancée 40 s avant la carte de 21:36, qui a été manquée (prise en cours de route à 21:43).
  - La mise à jour attend désormais la fin de la seconde passe ou de la fusion, et ne redémarre jamais à moins de 4 min d'une carte prévue.
- Autotest : test_v2312 (8 vérifications) ; essai Qt : 23 fonctions sur 23 ; tests du RTTY et de la planification conformes.

# Version 2.32.2 (19/12/2026) — façade radioamateur condensée : puces plus petites, spectre jusqu'en haut

- Remarque de F4NMK sur sa capture de la 2.32.1 : les puces (P.AMP1, CAT, RF100 %…) étaient trop grosses. Leur rangée s'étendait jusqu'au-dessus de la zone du spectre, ce qui empêchait spectre et chute d'eau de monter jusqu'en haut de l'afficheur. En mode spectre, la rangée des puces est désormais plus basse (14 % de la hauteur de l'afficheur au lieu de 19 %) et ses textes plus petits. Avec toutes les puces allumées (CAT, RF100 %), la rangée s'arrête avant le spectre, qui reprend toute la hauteur. La ligne du bas (bande, VFO, cadence, QTH) est aussi écrite plus petit.
- Rendu contrôlé ici à 1910 px de large, poste simulé (CAT et RF100 % allumés). Essai Qt : 23 fonctions sur 23.

# Version 2.32.1 (19/12/2026) — façade radioamateur condensée : spectre plus haut, S-mètre remonté, bargraphes HAM

Demande de F4NMK du 19/12, d'après sa capture de la 2.32.0.

- **Spectre et chute d'eau plus hauts** : ils occupent toute la hauteur de l'afficheur, du haut (quand les puces s'arrêtent avant) jusqu'en bas, soit environ deux fois plus de hauteur qu'en 2.32.0. L'afficheur passe à 168 px de haut au moins dans ce mode.
- **S-mètre remonté** juste sous la rangée des voyants. Dessous, **trois bargraphes à barreaux** dans le style du S-mètre : S/N bande, Porteuse (écart et fréquence) et Copie du mode en cours (WEFAX ou RTTY). Avant, ces mesures étaient écrites sur la ligne du bas.
- **Voyants RX / TX plus petits** dans ce mode ; le TX reste toujours éteint.
- La ligne du bas (bande, VFO, cadence, QTH) s'arrête au bord du spectre.
- Essai Qt : 23 fonctions sur 23. Rendu contrôlé à 1920×1080 avec un spectre simulé (porteuse à 2 315 Hz) ; pas encore vérifié sur le PC de F4NMK.

# Version 2.32.0 (19/12/2026) — affichage condensé (option), spectre et mesures dans la façade radioamateur

Suite de l'analyse de l'affichage du 19/12. F4NMK a donné son accord pour les simplifications proposées, « dans un premier temps » sous forme d'option. En présentation radioamateur, il a demandé de remonter le spectre et les mesures dans le bandeau du haut.

- **Affichage › « Affichage condensé » (F7)**, mémorisé et désactivé par défaut. Rien n'est retiré : tout reste dans les menus.
  - Barre d'outils réduite à Réception, « 🗂 Cartes » et Bulletin météo. « Cartes » est un menu : historique, dernière carte, dossier des cartes. Connexion + scan, REC et Rejouer un WAV se trouvent dans le menu Réception.
  - Journal affiché sans les lignes techniques (CAT_PROBE, RF_VERIFY, SCAN_DETAIL, veille spectrale, sauvegardes de sécurité…). Le journal CSV les garde toutes, et l'affichage complet les remontre aussitôt.
  - Téléscripteur affiché seulement pendant un bulletin texte et 5 min après ; le reste du temps, le journal prend toute la largeur.
  - Une seule ligne de qualité, celle du mode en cours. Les boutons P.AMP et ATT sont grisés quand AUTO P.AMP/ATT les règle.
  - La source audio n'est plus répétée dans la barre du bas : elle figure déjà dans le titre du spectre.
  - En présentation radioamateur sur grand écran, le spectre s'affiche au-dessus de la chute d'eau dans l'afficheur du haut, et les mesures (S/N bande, porteuse) sur sa ligne du bas. Le panneau de droite ne garde que les commandes, et le groupe SHACK n'est plus coupé. Les puces P.AMP, FIL et ATT de l'afficheur deviennent cliquables (P.AMP 0 → 1 → 2, FIL1 → 2 → 3, ATT marche / arrêt) ; elles remplacent les boutons P.AMP et FIL du groupe TRX.
- Dans tous les modes :
  - sans carte en cours, la fiabilité affichée est « — » (avant : « 8 % [D] » ou « 67 % [B] » sans signal) ;
  - la puce NR apparaît dans la façade radioamateur ;
  - « Profil Optimal WEFAX actif » n'est plus écrit 4 fois de suite au démarrage.
- Aide F1 (rubrique « Affichage condensé ») et guide mis à jour. Essai Qt : 23 fonctions sur 23, dont la nouvelle sur l'affichage condensé, vérifiée à 1920×1080 et à 1600×900. Pas encore vérifié sur le PC de F4NMK.

# Version 2.31.4 (19/12/2026) — rotation d'une carte consultée

- **Rotation (↶ / ↷ 90°) en consultation** (remarque F4NMK du 19/12). Dans l'interface Qt, la rotation n'était jamais appliquée à l'affichage : elle ne servait qu'au fichier enregistré à la fin de la carte en cours. Rien ne tournait donc à l'écran, et surtout pas une carte de l'historique. Désormais, la vue tourne. En consultation (historique, dernière carte, carte Internet), seule la vue tourne : la carte archivée garde son fichier, la réception en cours garde son sens, et « Exporter PNG » enregistre la carte dans le sens affiché. Chaque carte consultée s'ouvre dans son sens d'origine. En direct, la rotation s'affiche et vaut toujours pour le fichier de la carte. L'interface Tk (--tk) n'est pas modifiée.
- Essai Qt : vérification de la rotation en consultation (22 fonctions sur 22).
- Interface Tk : la fenêtre d'aide fermée n'est plus touchée par un rappel en attente. Une erreur Tcl (« invalid command name …listbox ») était apparue une fois sur GitHub pendant l'essai des menus, et elle ne se reproduisait pas ici.

# Version 2.31.3 (19/12/2026) — NR affiché dans le bandeau du poste, voyant « mise à jour disponible »

- **NR affiché** (remarque F4NMK du 19/12). Quand le réducteur de bruit du poste est en marche, la ligne du poste en haut à gauche (VFO · mode · FIL · AGC · P.AMP) affiche « NR », qu'il ait été mis en marche par l'essai A/B de l'appli ou à la main sur le poste. Sur Icom, l'état est relu toutes les 6 s avec la commande 16 40 en lecture seule ; sur Yaesu, avec NR0;. Le profil WEFAX remet le NR à l'arrêt à chaque changement de fréquence, et l'affichage suit.
- **Voyant « ⬆ Mise à jour (n) »** dans la barre d'outils, demandé par F4NMK : il apparaît quand GitHub a une nouvelle version. La station interroge GitHub 1 min 30 après le démarrage puis toutes les 3 h, en lecture seule (git fetch) ; rien n'est installé sans accord. L'info-bulle liste les modifications, et un clic programme la mise à jour habituelle, faite entre deux cartes. La disponibilité est notée une fois dans le journal, et le voyant garde son état hors ligne. Avec l'interface Tk, le message s'affiche dans la ligne d'état.
- Autotest : 2 vérifications de plus (test_v2312) ; essai Qt : voyant et NR vérifiés (22 fonctions sur 22). Les essais n'interrogent pas GitHub (WEFAX_NO_UPDATE_WATCH).
- Contrôle GitHub de la 2.31.2 en échec sur 2 vérifications qui ne concernent pas le code livré : le choix jour / nuit des fréquences DWD (test_2100_core, test_2172) dépendait de la prévision de propagation et de l'historique laissés par les tests précédents. Ces deux tests isolent maintenant la règle qu'ils vérifient. Les mêmes tests passaient ici dans l'ordre complet. Contrat d'interface : show_update_indicator documenté dans INTERFACE.md.

# Version 2.31.2 (19/12/2026) — carte perdue après un changement de fréquence en pleine carte ; avis de lisibilité

Contrôle de l'appli qui tourne chez F4NMK (2.31.1, démarrée à 14:37 UTC) le 19/12 à 17:09 UTC.

- **Carte perdue après un changement de fréquence en pleine carte (corrigé).** Le 19/12 à 14:47, F4NMK choisit DDK6 pendant une carte DDK3. Le morceau DDK3 (222 lignes) est bien archivé dans cartes/partielles. Mais la feuille n'est pas remise à neuf : la carte DDK6 (SNR jusqu'à 36 dB) est tracée à la suite, sur la feuille déjà archivée, puis n'est jamais enregistrée, sans aucun message. À 14:58, « Fin de carte à L.1513 — Sauvegarde » n'est suivi d'aucune sauvegarde. Désormais, le choix d'une station et la mesure demandée par l'opérateur repartent d'une feuille neuve. Et, quel que soit le chemin (scan, passage en RTTY, etc.), rien n'est plus tracé sur une feuille déjà archivée : le journal dit « Carte précédente déjà archivée : nouvelle feuille pour la suite », et la carte suivante est prise en cours de route puis archivée. Reproduit puis vérifié en simulation (test_v2312).
- **Avis de lisibilité sur les cartes reçues avant 2.30.0.** F4NMK a noté 19 cartes, mais 15 d'entre elles dataient d'avant 2.30.0 et leur fiche n'a pas les mesures de bruit. L'étalonnage restait donc impossible, avec le message trompeur « 19 sur 8 nécessaires ». Les mesures sont maintenant recalculées à partir de l'image décodée gardée dans `cartes/details/`. Sur les 19 avis du 19/12, l'indice range déjà 97 % des paires de cartes comme l'opérateur ; après étalonnage (coefficient 3), il les range toutes comme lui. Le message compte les cartes réellement utilisables.
- **Pièces jointes Winlink : la plus légère pour la HF** (remarque F4NMK du 19/12). La HF est la liaison la plus lente, et c'est pourtant elle qui recevait la plus grosse image : 26 ko, soit ≈ 19 min en VARA gratuit, contre 9 ko en VHF. Les limites sont inversées : moins de 12 ko pour la HF et moins de 30 ko pour la VHF en paquet 1200 bauds, soit ≈ 8 min dans les deux cas.
- **Veille APRS affichée comme telle.** Pendant la séance, la façade affichait encore « DWD Pinneberg » avec l'étiquette WEFAX, et le spectre BF restait figé sur la dernière image HF : la porteuse blanche à 2 315 Hz de DDH3. Désormais, le service « APRS · AFSK 1200 Bd » est affiché, le spectre BF suit l'audio VHF avec des repères à 1 200 et 2 200 Hz, et le bandeau indique le nombre de trames, les stations météo, la dernière station entendue et le délai avant le retour en HF. Chaque station entendue est notée une fois dans le journal, avec sa nature (position, station météo, message…). L'aide F1 explique ce qu'on reçoit. Sur le poste de F4NMK, le 19/12 de 17:16 à 17:36 : 3 trames valides, aucune station météo.
- Dernière carte du bulletin : une carte datée après l'heure demandée n'est plus retenue (cela rendait un test sensible à l'heure du lancement).
- Autotest : test_v2312 (3 vérifications) et 1 vérification APRS de plus ; série complète : 459 vérifications sur 460 conformes, puis l'échec dû à l'heure du lancement a été corrigé et revérifié ; essai Qt : 22 fonctions sur 22.

# Version 2.31.1 (19/12/2026) — avertissement « divide by zero » sur un audio silencieux

- La console affichait `RuntimeWarning: divide by zero encountered in log10` (wefax_demod.py, ligne 266). Ce message venait de la recherche d'une porteuse parasite dans le canal WEFAX, quand le bloc audio reçu était entièrement nul (silence numérique). Il n'avait aucun effet sur la réception : la ligne en cause était simplement ignorée. Le calcul est maintenant borné et l'avertissement ne s'affiche plus. Vérifié avec des avertissements transformés en erreurs ; tests rapides : 16 sur 16.

# Version 2.31.0 (19/12/2026) — vigilance avec fin de validité, accès rapide au bulletin, bulletin cohérent

Contrôle du rapport ADRASEC de F4NMK du 19/12 à 14:01 UTC, avec la vigilance de la préfecture saisie (jaune pluies-inondations, 8h47).

- **Vigilance ou alerte recopiée avec une fin de validité.** Réglages › Opérateur : champ « Valable jusqu'au » (24 h par défaut) et bouton « Enregistrer la vigilance ». La vigilance est enregistrée dans `configuration/vigilance_operateur.json`. Avant, elle était gardée en mémoire seulement : perdue au redémarrage et reprise sans limite dans tous les bulletins tant que l'appli tournait. Elle n'est reprise que tant qu'elle est valable, avec la mention « Valable jusqu'au … » ; une fois expirée, elle disparaît des bulletins et le journal le dit une fois. Une fin déjà passée est refusée, et un bouton « Effacer » retire la vigilance.
- **Accès rapide après le rapport en un clic** : une fenêtre propose « Ouvrir le bulletin », « Ouvrir le dossier », « Copier le texte » et « Message Winlink ». Avant, seul le chemin complet, long et non cliquable, était affiché.
- **Position et secteur enregistrés** : un bouton « Enregistrer la position et le plan » se trouve maintenant dans le cadre de la position (il n'était qu'en bas de la page). Fermer les réglages avec une position ou un secteur modifiés sans enregistrement le signale et propose de l'enregistrer. Le 19/12, la position du plan datait du 12/12 (43,56 / 7,04, JN33MN, rayon 500 km) : aucune modification n'avait été enregistrée.
- **Dernière carte** : le bulletin et le message Winlink prennent la dernière carte archivée des 12 dernières heures, dans sa meilleure version (fusion, puis seconde passe). Le 19/12 à 14:01, juste après un redémarrage, le bulletin disait « Pas de carte archivée dans cette session » malgré 9 cartes en 12 h, et le message Winlink n'avait pas de carte jointe.
- **Synthèse par échéance cohérente avec « EN BREF »** : elle porte sur les mêmes lieux, ceux de la côte du secteur d'abord ; le large plus sévère est cité à part (« plus au large (golfe du Lion) : … »). Le 19/12, elle annonçait « danger important » d'après le golfe du Lion et les Baléares (227 à 444 km), alors qu'« EN BREF » disait « prudence » pour la mer Ligure. La ligne du journal du rapport suit le même niveau.
- Aide F1 (ADRASEC) et guide mis à jour. Autotest : test_v2310 (3 vérifications), essai Qt complété ; tests concernés : 40 sur 41 vérifications conformes dans la série complète, dont 1 échec de l'essai NR (bulletin texte resté « en cours » d'un test précédent), corrigé et revérifié (27 sur 27) ; tests rapides : 16 sur 16.

# Version 2.30.2 (19/12/2026) — mise à jour intégrée : Git trouvé ou expliqué

F4NMK, 19/12 à 13:57 UTC : le menu Aide › « Mettre à jour le logiciel » répondait seulement que Git n'était pas installé, sans dire où ni comment l'obtenir.

- **Git est cherché** dans le PATH, puis aux emplacements habituels de Git for Windows (Program Files, Programs de l'utilisateur) et de GitHub Desktop, qui embarque son propre Git hors du PATH.
- **Sans Git, la marche à suivre est donnée** : dans une invite de commandes Windows, `winget install --id Git.Git -e --source winget`, ou « Git for Windows » sur https://git-scm.com/download/win, puis relancer la station. Le message propose d'ouvrir la page de téléchargement et rappelle la mise à jour à la main (`git pull origin main` entre deux cartes).
- Aide F1 « Mettre à jour » et README complétés. Autotest : test_v2300 complété (21 vérifications conformes sur les tests concernés). La recherche dans les dossiers Windows n'a pas été essayée sur le poste.

# Version 2.30.1 (19/12/2026) — santé du processus enfin relevée sous Windows

Premier démarrage de la 2.30.0 chez F4NMK, le 19/12 à 13:48 UTC : le comptage des erreurs avalées (2.30.0) a montré deux erreurs dans le journal technique.

- **Mémoire et ressources Windows jamais relevées.** Les appels Windows de la ligne « santé » (mémoire, objets graphiques, poignées) étaient faits sans types déclarés. La poignée 64 bits du processus débordait (OverflowError) et l'erreur était avalée en silence. Depuis la 2.23.2, le fichier « vivant » ne notait donc que le nombre de fils (« fils 2 »), jamais la mémoire. Les types sont maintenant déclarés : la mémoire, les objets GDI / USER et les poignées seront relevés toutes les 10 min. Non vérifié sur le poste au moment de la publication : à confirmer dans `blocages_interface.txt`.
- **pypdf absent** (lecture des documents PDF officiels) : la bibliothèque est facultative et la lecture minimale prend le relais, comme avant. L'absence n'est plus comptée comme une erreur.
- Démarrage de la 2.30.0 conforme :
  - rétention appliquée (56 images de plus de 7 jours purgées, fiches gardées) ;
  - 102 mesures de veille spectrale relues ;
  - CAT et profil vérifiés, puis carte reprise en cours de route sur DDK6 à 13:49.

# Version 2.30.0 (19/12/2026) — audit du 19/12, priorités 2 et 3 : ADRASEC, mesures à terre, Winlink, options APRS et SDR

Cette version regroupe les actions de priorité 2 et 3 de l'audit, validées par F4NMK le 19/12. Les nouveautés marquées « non essayé sur le poste » n'ont été vérifiées que sur simulateur et dans l'autotest.

**Bulletin ADRASEC et prévision du secteur**
- **Secteur à couvrir** (Réglages › Plan de réception) : un ou plusieurs départements, une zone tracée (sommets « lat, lon ; … ») ou un fichier GeoJSON. Les distances se comptent jusqu'au bord du secteur, et la marge (50 km par défaut) remplace le cercle de 500 km. Le secteur délimité prime sur la case placée sur une carte. Les contours des départements viennent d'IGN Admin Express, sous Licence ouverte (`assets/departements.json`, simplifiés à environ 1 km).
- **Rapport ADRASEC** :
  - la vigilance officielle recopiée par l'opérateur (Réglages › Opérateur), distincte des repères calculés ;
  - une synthèse par échéance : 0-6 h avec l'indice de fiabilité, 6-24 h, 1 à 3 jours ;
  - une rubrique « À terre » ;
  - une ligne par secteur quand il y en a plusieurs ;
  - puis la mer.
- **Station météo de l'opérateur** (non essayé sur le poste) : Cumulus / CumulusMX (realtime.txt), Weather Display (clientraw.txt) ou JSON, lus sur le réseau local toutes les 10 min. La tendance de pression sur 3 h est calculée par la station. Le relevé remplace la saisie quand il est plus récent ; l'état de la mer saisi reste. L'ordre des champs Cumulus est à vérifier avec le bouton « Essayer ».
- **GRIB « terre »** : la demande Saildocs a une case « terre » (GUST, RAIN, AIRTMP, CAPE). Le résultat donne les rafales, la pluie (mm/h), la température et le risque d'orage d'après le CAPE. Les codes GRIB lus (180, 59, 11, 157) sont à confirmer sur un premier fichier réel.
- **Message Winlink prêt** (dossier `mes_bulletins/winlink`) : le texte sans la technique, et la dernière carte en PNG noir et blanc. Elle pèse 25 à 28 ko à 1 000 px pour la HF (contre 113 ko en médiane pour les copies `_winlink.png`) et moins de 12 ko pour une passerelle VHF en paquet 1 200 bauds. La fenêtre Bulletins › Message Winlink permet de copier l'objet et le texte et d'enregistrer les destinataires. Rien n'est envoyé par la station.

**Qualité des cartes et choix de fréquence**
- **Prévision de propagation étalonnée** sur `propagation_bilan.json`. Par fréquence et par tranche de 2 h, la part de cartes bonnes (≥ 50 %) corrige la probabilité d'ouverture du modèle, d'autant plus fort qu'il y a de cartes (2 cartes : poids 1/3). Exemple : DDK3, prévue « fermée » le 13/12 au soir et reçue à 56 et 63 %, devient « incertaine ». La fenêtre de prévision affiche l'étalonnage.
- **Indice de lisibilité** : c'est le % de pixels fiables, diminué selon les points isolés et le fond grisé. Il a été étalonné sur 40 cartes du 10 au 12/12 : les cartes de jour nettes ne perdent rien, les cartes de nuit sur 3 855 kHz perdent de 10 à 20 points. Il est enregistré dans la fiche de chaque carte et affiché dans l'historique. Dans l'historique, l'avis de l'opérateur (lisible / moyenne / illisible) étalonne l'indice dès 8 avis. Le choix entre fréquences sœurs d'après les cartes des 2 h 30 précédentes utilise cet indice quand toutes les cartes comparées l'ont.
- **Traduction RTTY** : nœuds, « environ », grains de force N, visibilités très réduites, eaux voisines, hauteur significative des vagues, directions variables, parties de mer. Ces mots restaient en anglais dans FQMM79 du 13/12. « de force 10 (tempête) grains » devient « des grains de force 10 (tempête) ».
- **Même bulletin reçu plusieurs fois** : les échéances perdues dans une réception sont reprises d'une autre (même en-tête OMM), et le bulletin affiche une seule ligne « reçu 4 fois ».
- **Essai A/B du réducteur de bruit du poste** (menu Réception, 2 min entre deux cartes ; non essayé sur le poste). Il compare 6 périodes de 20 s avec le NR arrêté puis en marche ; le NR est remis à l'arrêt à la fin. Une fiche d'aide « Réception de nuit sur 80 m » l'accompagne.

**Options (non essayées sur le poste)**
- **Veille APRS en VHF** pendant les silences du programme. Elle est proposée seulement si le poste reçoit HF et VHF (table des modèles : IC-705, IC-7100, FT-991A, FT-817/818…) et si une antenne VHF est déclarée. La séance dure 20 min au plus, quand la prochaine carte et le prochain bulletin sont à plus de 35 min. Le poste passe en FM sur 144,800 MHz, puis revient sur sa fréquence HF en USB-D. L'automatisme est suspendu pendant la séance, et une carte en cours n'est jamais interrompue. Un essai de 10 min est disponible dans le menu Réception. Les relevés entendus entrent dans « À terre ».
- **Second récepteur SDR** (Réglages › Radio). Le logiciel (SDR++, SDR#, GQRX) envoie l'audio vers un câble virtuel ; la commande rigctl est facultative et l'émission y est refusée.
  - Rôle « sœur » : une autre fréquence de la famille pendant chaque carte, avec 90 s d'avance pour le START et le phasage. La copie est décodée à la fin de la carte et fusionnée avec celle du poste ; le SDR n'est jamais déplacé pendant une carte.
  - Rôle « APRS » : veille VHF continue.

**Code et robustesse**
- **Erreurs avalées comptées** : 141 blocs `except Exception: pass` appellent désormais `note_swallowed`. Le compte par endroit apparaît dans la fenêtre Diagnostics et au journal à la fermeture, et la première occurrence est écrite dans le journal technique. La réception n'est pas changée.
- **Choix de fréquence** sorti de `arbiter.py` vers `hybrid/frequency_choice.py` (classe de base de l'arbitre, comportement inchangé).
- **Interface Qt seule** : les lanceurs et le .exe ouvrent toujours Qt, et le menu « Interface au démarrage » est retiré. `--tk` ouvre encore l'interface Tkinter historique (outils de pointage sur la carte, banc d'essai de l'autotest), qui ne reçoit plus de nouvelles fonctions.
- `deps.py` : un serveur de son injoignable (PortAudioError) ne fait plus planter le démarrage. Le contrôle GitHub de la 2.28.0 l'a révélé ; la CI démarre maintenant une carte son virtuelle (PulseAudio).
- Aides : 8 nouvelles rubriques F1 (ADRASEC, message Winlink, station météo, APRS, second récepteur, lisibilité, réception de nuit, mise à jour) et la conservation des données corrigée. Guide illustré : nouvelles sections 8 (ADRASEC) et 9 (options), en français et en anglais. README réécrit.
- Autotest : test_v2290 (17 vérifications) et test_v2300 (9 vérifications). Autotest complet : 453 sur 454 vérifications conformes ; le contrat d'interface manquait les deux nouveaux modules de logique, c'est corrigé et revérifié (76 sur 76 sur les tests concernés). Essai Qt : 22 fonctions sur 22 ; tests rapides : 16 sur 16 ; découpage : 113 fichiers de logique, aucun écart.

# Version 2.28.0 (19/12/2026) — audit du 19/12, priorité 1 : rien ne se perd sans le savoir

Audit complet du 19/12 (fonctionnement réel du 12 au 19/12 chez F4NMK). Six corrections de priorité 1 et un nettoyage du dépôt.

- **Port du poste tenu par un autre programme.** Le 18/12, Decodium a tenu COM14 de 20:27 à 06:49. La station a réessayé toutes les 15 s, mais rien ne le montrait après le message de 20:31 : dix heures sans carte. Désormais :
  - un bandeau rouge « AUCUNE RÉCEPTION » reste affiché jusqu'à la libération du port ;
  - une notification Windows apparaît et la barre des tâches clignote au premier refus ;
  - le journal rappelle chaque heure la durée sans réception ;
  - à la libération, le journal donne le temps perdu.
- **Rétention par nature de fichier.** Les images et l'audio restent gardés 7 jours, les fiches JSON des cartes et les bulletins reçus 60 jours, les journaux 30 jours et vos bulletins (mes_bulletins) 1 an. Le choix des fréquences d'après l'historique (45 jours) ne voyait jusqu'ici que 7 jours. Les durées se règlent dans `configuration/politique_retention.json` (`fiches_days`, `journaux_days`, `bulletins_adrasec_days`).
- **Veille spectrale enregistrée.** La dernière heure de mesures est écrite dans `configuration/veille_spectrale.json` et relue au démarrage : « station entendue dans l'heure » survit à un redémarrage ou à une mise à jour. (Correction de la note de la 2.27.13 : la table de propagation était déjà enregistrée, seule la veille spectrale était perdue.)
- **Créneaux DWD recalés sur ce qui est vraiment émis.** Le programme observé relève l'écart de chaque START à l'heure du programme, jusqu'à ±15 min. Quand deux jours concordent, le créneau est recalé : la carte de 18:51 du 13/12 (4 min 41 s après le créneau de 18:47) était archivée sans nom. Un créneau muet 5 jours et jamais reçu n'est plus attendu, et il le redevient dès qu'un START y est entendu. Cela concerne 10 créneaux DWD chez F4NMK, dont 05:12, 13:08, 18:34 et 19:39. Le programme officiel n'est pas modifié. Le journal donne une ligne par jour avec les créneaux recalés et retirés.
- **Mise à jour sans couper une carte.** Le menu Aide propose « Mettre à jour le logiciel (après la carte en cours) ». La station vérifie GitHub, puis attend qu'aucune carte, aucun bulletin texte, aucune session Winlink ni aucun enregistrement ne soit en cours. Elle fait alors `git pull --ff-only` et redémarre seule dans la nouvelle version (le gardien relance tout de suite, hors du compte des plantages). Cela fonctionne seulement pour une installation par `git clone`, avec Git installé. Une modification locale d'un fichier du programme bloque la mise à jour, et le message le dit.
- **Contrôle automatique sur GitHub.** À chaque publication, `.github/workflows/controle.yml` lance pyflakes, la vérification du découpage, les tests rapides (bloquants), l'essai de l'interface Qt et l'autotest complet.
- **Nettoyage.** Sont supprimés `docs/REVUE_2.23.md` (revue périmée), deux captures d'écran inutilisées (`docs/img/image.jpg`, `docs/img/receptions.jpg`) et `outils/reorganiser_archives.py`. Ce dernier rangeait les jours d'avant la 2.11.0, qui ont tous dépassé la rétention. Le paquet .exe n'embarque plus que le guide construit, sans ses sources ni ses images. Les avertissements pyflakes ont été corrigés (imports inutilisés).
- Autotest : test_v2280 (16 vérifications). Autotest complet : 428 sur 428 vérifications conformes ; essai Qt : 21 fonctions sur 21 ; tests rapides : 16 sur 16.

# Version 2.27.13 (13/12/2026) — relève de nuit : une sœur entendue dans l'heure est essayée

Le 13/12 au soir chez F4NMK, les cartes de nuit sur DDH3 (3 855 kHz) étaient médiocres : glaces de 21:00 à 52,7 % de pixels fiables, contre 60 à 75 % les nuits précédentes, avec un SNR entre 0 et 17 dB. Pendant ces cartes, la relève (2.27.6) refusait DDK3 (7 880 kHz) parce que la prévision le donnait fermé (« MUF 5,0 à 5,6 MHz »). Pourtant DDK3 portait à +38 sur la veille spectrale à 20:35 et donnait 22,8 dB de SNR à 20:47.

- Une station « réellement entendue dans l'heure » n'est plus jugée fermée par la prévision. C'est le cas d'une porteuse « forte » (+20) sur la veille spectrale, d'une émission WEFAX reconnue par un scan ou, pour la relève, d'une carte reçue à 50 % de pixels fiables ou plus. Elle peut alors être essayée en relève pendant une carte, et elle reste possible pour le choix d'une fréquence sans émission.
- Inchangé : une sœur prévue fermée que rien n'a entendue reste écartée. Les essais inutiles de DDK3 à 04:32–05:33 UTC (2.27.6) ne reviennent pas.
- Limite : la veille spectrale est en mémoire, si bien qu'après un redémarrage de l'appli, l'« entendu dans l'heure » d'après le spectre repart de zéro (la table de propagation, elle, est enregistrée). Corrigé en 2.28.0.
- Autotest : test_2276 complété.

# Version 2.27.12 (13/12/2026) — l'écoute réelle l'emporte sur la prévision

Le 13/12 à 20:50, avec la 2.27.11, le contrôle sans émission a quitté DDK3 (7 880 kHz) pour DDH3 (3 855 kHz) sur la seule prévision (« MUF 5,0 MHz »). Or DDK3 portait : porteuse de repos à +38 sur la veille spectrale à 20:35, fin de carte et STOP reçus à 19:15, SNR 22,8 dB. Sur DDH3, le SNR est tombé à 5,5 dB.

- Scan sans aucune émission reconnue : la fréquence de départ est gardée si sa porteuse a été vue « forte » (+20 ou plus) sur la veille spectrale dans les 15 dernières minutes. Journal : « SCAN_QUIET … DDK3 gardé, porteuse vue forte … ». La veille garde pour cela l'historique d'une heure de chaque station, car le fading fait varier une même porteuse de +8 à +38 d'un balayage à l'autre.
- Une station n'est plus jugée « fermée » par la prévision si elle a été vue forte sur le spectre dans les 15 dernières minutes.
- Bandeau « Ensuite : » : la station indiquée pour une carte à venir n'est plus une station prévue fermée (« 21:00 glaces [DDK6] » affiché le 13/12 à 20:55).
- Autotest : test_2280 complété.

# Version 2.27.11 (13/12/2026) — scan sans émission : plus de retour aveugle sur 13 882,5 kHz la nuit

Soirée du 13/12 chez F4NMK : à 17:58, avant la carte DWD de 18:00, puis au redémarrage de 18:12, aucune des trois fréquences du DWD n'émettait. Les deux fois, le poste est allé sur DDK6 (13 882,5 kHz), fermé la nuit. À 18:04, le programme observé a même noté le créneau de 18:00 « muet » alors que le poste écoutait une fréquence fermée.

- **Cause :** quand aucune fréquence ne montre de modulation WEFAX (rang 0 partout), chaque mesure du scan vaut −∞. La liste des candidats était donc vide, et le choix prévu pour ce cas (2.15.9 : fréquence de la dernière carte, historique, prévision, règle jour / nuit) ne s'appliquait jamais. Le poste revenait simplement sur la fréquence de départ du scan.
- **Correction :** le choix se fait désormais parmi les fréquences écoutées de la famille de départ (journal « SCAN_QUIET … au lieu de …, fréquence de départ du scan »). Un contrôle d'une autre famille sans résultat ramène toujours sur la fréquence de départ, comme avant.
- **Retour aux cartes après un bulletin :** une station « vue nette » sur le spectre n'est plus suivie si la prévision la donne fermée (probabilité d'ouverture < 5 %). Le 13/12 à 18:01, un pic de bruit (+14) sur 13 882,5 kHz avait ramené le poste sur DDK6.
- **Règle jour / nuit de secours :** quand la prévision ne départage pas nettement, elle n'écarte plus seulement par la période ; une fréquence prévue fermée n'est jamais retenue (la règle comptait encore 17:58 UTC comme le jour).
- Autotest : test_2280.

# Version 2.27.10 (13/12/2026) — bulletin RTTY : la vraie raison du choix de fréquence

- Le 13/12 à 17:14, pour l'avis aux navigateurs de 17:15, le journal disait « DDH7 : … fréquence choisie selon l'heure (nuit : la plus basse) ». En réalité, DDH7 (7 646 kHz) avait été retenu par la prévision de propagation : la règle jour / nuit aurait donné DDK2 (4 583 kHz). Le journal donne maintenant la raison réelle : la prévision et son détail, ou la règle jour / nuit quand la prévision ne départage pas.
- À observer : le 13/12, 7 880 kHz et 7 646 kHz se sont tus vers 16:40 UTC chez F4NMK, alors que le modèle les donnait encore ouverts à 17:15 (probabilité 0,95). La veille, le 12/12, ces deux fréquences s'entendaient encore à 17:18 UTC : le modèle n'est pas changé, ce point sera vérifié sur les soirées suivantes.

# Version 2.27.9 (13/12/2026) — journal du préampli automatique fidèle au plafond de bande

- Sous 10 MHz, le préampli automatique ne dépasse jamais P.AMP 1 : c'est le plafond de bande, en place depuis la version 2.18.0. Le journal annonçait pourtant « Fading … → essai P.AMP 2 » (cinq fois le 13/12 sur 7 880 kHz) sans que ce réglage soit jamais envoyé au poste. La ligne dit désormais « Fading … → P.AMP 2 non essayé (plafond P.AMP 1 sur cette bande, réglage actuel P.AMP 1) ». Le comportement du poste ne change pas.
- Bilan de l'après-midi du 13/12 : six rediffusions DWD fusionnées avec la bonne copie d'origine. Les cartes de 14:44 et 15:04 (programme d'émission) ont 80 à 82 % de pixels fiables, celle de 15:19 (glaces de l'Atlantique Nord-Ouest) 72 %. Quatre bulletins RTTY DDK9 ont été archivés avec une fiabilité de 86 à 100 %. Redémarrage en 2.27.8 à 16:28 sans erreur.

# Version 2.27.8 (13/12/2026) — fusion des rediffusions : indice de fiabilité honnête

Première fusion réelle chez F4NMK le 13/12 : rediffusion de 12:36 (DDK3, analyse de surface de 10:50) combinée avec la réception de 11:01 (DDK6). 1 140 lignes recalées sur 1 295, corrélation médiane 0,74. La partie basse de la carte, délavée sur la copie de 12:36, est complétée.

- Le pourcentage de « pixels fiables » de la carte fusionnée prenait, pour chaque pixel, la meilleure confiance des deux copies, même là où l'autre copie, plus bruitée (bruit 10,4 contre 3,3), ne pèse presque rien dans l'image. Il annonçait 87,8 %. La confiance de l'autre copie compte désormais à proportion de sa part dans chaque pixel : 81,8 % sur la même carte (copie seule : 70,6 %). L'image fusionnée change sur 1 % des pixels, sans différence visible.

# Version 2.27.7 (13/12/2026) — fréquences sœurs : départagées par les cartes reçues

Question de F4NMK le 13/12 : « bizarre de rester en pleine journée sur 7 880 kHz ? ». Ses cartes du jour :

| Heure (UTC) | Fréquence | Pixels fiables |
|---|---|---|
| 07:04 à 08:17 | DDK3 | 78 à 87 % |
| 10:50 et 11:11 | DDK6 | 62 et 68 % |
| 11:35 | DDK3 | 60 % (carte coupée) |

À midi, les deux fréquences se valaient. Le choix, lui, reposait sur une écoute de 5 s par fréquence pendant le scan. Or DDK6 (13 882,5 kHz, près de la MUF) passait de « rien » à « fort » toutes les 2 min (veille spectrale de −5 à +36) : à 11:31 et à 11:42, l'écoute est tombée dans un creux de DDK6.

- Pour un même programme diffusé sur plusieurs fréquences (DWD), la sœur dont les cartes des 2 h 30 précédentes sont nettement meilleures (+8 points de pixels fiables, en médiane) l'emporte désormais sur l'écoute de 5 s. Une sœur seule à avoir des cartes récentes l'emporte si elles dépassent 65 %. Une structure WEFAX reconnue pendant le scan (rang 3) reste décisive, et la sœur doit être prévue ouverte (probabilité ≥ 0,5). Journal : « SCAN_HISTORY … retenu au lieu de … : cartes des dernières 2 h 30 … ».
- Sur les données du 13/12 à 11:31, la règle garde DDK3 (74,8 % sur DDK3 contre 64,7 % sur DDK6, sur les 2 h 30 précédentes) : le choix de la station était défendable. La règle sert le jour où l'écart est net.
- Autotest : test_2277.

# Version 2.27.6 (13/12/2026) — relève en cours de carte : seulement vers une fréquence utile

Journaux de F4NMK des 12 et 13/12 : 21 relèves (essai d'une fréquence sœur quand la carte s'effondre), une seule réussie (13:01, DDK3 +13,8 dB). Chaque essai éloigne le poste 12 s de la carte, et l'un d'eux a laissé le P.AMP 2 en place (corrigé en 2.27.5). Les échecs se répartissent ainsi :

- **Sœur prévue fermée.** DDK3 (7 880 kHz) a été essayé à 04:32, 04:37, 05:29 et 05:33 UTC alors que la prévision de propagation lui donnait 6 % de chances d'être ouvert. Ces sœurs sont maintenant écartées (probabilité d'ouverture inférieure à 0,2), sauf si elles ont été entendues depuis 15 min.
- **Sœur très en dessous de la fréquence d'origine.** C'est le cas de DDH3 à midi : −25,6 dB prévus contre −2,5 dB pour DDK6, à cause de l'absorption de la couche D. Une sœur prévue à plus de 15 dB sous la fréquence d'origine est écartée.
- **Même sœur réessayée dans la même carte.** Une sœur essayée sans gain n'est plus réessayée avant la carte suivante.

S'il ne reste aucune sœur, le journal l'indique une fois (« 🛟 … aucune autre fréquence n'est ouverte d'après la prévision ») et la carte continue sur sa fréquence.

- Autotest : test_2276 (à 04:32, DDK3 et DDK6 fermés ne sont pas essayés ; à 10:47, DDK3 seul, DDH3 absorbé ; DDK3 déjà essayé, plus rien).

# Version 2.27.5 (13/12/2026) — P.AMP : un cran oublié après une relève redescend ; bulletins RTTY mieux réparés

Signalé par F4NMK le 13/12 à 11:21 UTC : signal très fort, et P.AMP 2. Son écran montre DDK6 (13 882,5 kHz) à S9+20 et un S/N de bande de +7,9 dB seulement.

- **Cause (journal) :** à 10:47, un essai automatique de P.AMP 2 a été jugé non concluant à cause du fading. Le cran a été laissé jusqu'à la fin de la carte, comme prévu, avec la mention « posé par l'automatisme ». À 10:52, une relève en cours de carte (DDK6 → DDK3 → DDK6) a changé deux fois de fréquence, et chaque changement remet à zéro le P.AMP automatique. Cette mention a été perdue : la descente vers le réglage de base n'était faite que pour un cran marqué ainsi. P.AMP 2 est donc resté en place plus de 30 min.
- **Correction :** tout cran au-dessus du réglage de base redescend, mesure à l'appui (la descente est annulée si le SNR baisse), sans délai sur un signal à S9+20 ou plus. Au changement de station, un cran au-dessus du réglage de base est remis au réglage de base, même sans trace d'essai. Un choix de l'opérateur reste respecté pendant ses 15 min de pause.
- **Bulletins RTTY : mots tombés dans la rangée des chiffres, cas élargi.** Bulletin FQMM78 (Méditerranée occidentale) du 13/12 sur DDK9, reçu à 96 % : « (7 BFT, APPROX. 30 KNOTS) » y apparaît comme « (7 BFT, 1-0049/. 30 KNOTS) ». Un changement de rangée lettres/chiffres a été perdu : A s'imprime « - », P « 0 », R « 4 », O « 9 », X « / ». Jusqu'ici, seul un mot contenant un signe propre aux chiffres (' $ ! & # ( ) ? + =) était candidat. Un mot sans ce signe l'est maintenant aussi, à quatre conditions : il n'a rien d'un nombre, d'une date ou d'une position ; il fait au moins 4 lettres ; sa version en lettres est un mot connu ; un seul caractère parasite peut être retiré en tête. Le vocabulaire gagne les mots courants des bulletins anglais du DWD (APPROX, KNOTS, SIGNIFICANT, jours de la semaine, MISTRAL…). Passé sur les 40 textes archivés disponibles : seul ce mot est modifié.
- Autotest : test_2275 (P.AMP 2 sans trace d'essai, S9+20 en pleine carte : retour vers P.AMP 1, et rien ne bouge pendant la pause de l'opérateur ; « 1-0049/. » remis en « APPROX. », nombres, dates et positions inchangés).

# Version 2.27.4 (13/12/2026) — interface : téléscripteur agrandi pendant un bulletin

Capture de l'écran de F4NMK le 13/12 à 10:28 UTC (2.27.3), pendant le bulletin RTTY Méditerranée occidentale sur DDK9 (copie 100 %) : la feuille de carte, vide, occupait le centre de l'écran, et le téléscripteur ne montrait que 5 lignes du bulletin.

- Pendant un bulletin texte (RTTY / NAVTEX), le bandeau du bas (journal + téléscripteur) s'agrandit à 42 % de la hauteur de la fenêtre. Au retour aux cartes, il reprend sa hauteur. La disposition enregistrée à la fermeture reste celle des cartes. Rien ne change si le téléscripteur est détaché ou masqué.
- essai_qt : « téléscripteur agrandi pendant un bulletin ».

# Version 2.27.3 (13/12/2026) — réglage « Affichage calme des bandes noyées »

Choix de F4NMK le 13/12 au matin, après comparaison sur sa carte DDH3 de 22:11 : un réglage à cocher.

- **Réglages › Image › « Affichage calme des bandes noyées dans le bruit (cartes de nuit) »**, désactivé par défaut et enregistré dans les préférences. Dans les bandes où le signal est noyé (bruit par ligne de l'image décodée au-delà de 14/255, et 20 à 30/255 dans les évanouissements de DDH3, contre 4 à 8 dans les bandes lisibles), le rendu complet trace une grêle noire. Ces lignes sont fondues dans une version fortement débruitée, d'autant plus que le bruit est fort (jusqu'à 85 %). Les lignes lisibles ne sont pas touchées. En contrepartie, les rares traits encore visibles dans ces bandes sont atténués.
- S'applique partout où la carte est restaurée : affichage en cours, carte archivée, seconde passe, fusion des rediffusions. Sans effet avec la binarisation forte.
- Autotest : test_2274 (désactivé par défaut ; coché, la bande noyée se calme et les lignes lisibles restent identiques ; préférence enregistrée ; décoché, retour au rendu habituel).

# Version 2.27.2 (13/12/2026) — fusion : identification par le programme, cartes partielles complétées

- **Même code ne veut pas dire même carte — renforcé.** Contrôle de nuit sur les cartes du 12/12 : avec le lissage du recalage, l'analyse 12Z (16:36) et l'analyse 06Z (10:50), même fond et isobares voisines, se ressemblent sur 37,5 % des blocs (seuil : 50 %). Sur leurs 400 premières lignes, une copie partielle passait même le test. La station rattache maintenant chaque carte à sa diffusion d'après le programme (core/chart_copies.product_key) :
  - « rediffusion de 10:50 » (DWD) renvoie à la diffusion de 10:50 ;
  - « (18Z) » (Northwood) donne l'heure de référence ;
  - sinon, c'est le créneau du programme le plus proche (±4 min).

  Deux cartes de diffusions différentes ne sont plus jamais fusionnées. Si le programme ne dit rien, l'image décide seule, avec une marge plus large : 75 % de blocs ressemblants, et pas de copie partielle.
- **Cartes partielles.** Les fragments (cartes/partielles : carte prise en cours de route, ou interrompue) sont aussi cherchés et fusionnés. Ils sont reconnus sur la zone commune : au moins 5 blocs ressemblants, formant 70 % de la zone qu'ils couvrent, avec le même écart vertical d'un bloc au suivant. La copie la plus complète sert de base. Une carte prise en cours de route est ainsi complétée par une réception entière de la même carte, et le résultat est rangé parmi les cartes.
- Autotest : test_2270 (l'analyse de 04:30, même code, est écartée ; seule la diffusion de 10:50 est retenue), test_2273 (fragment reconnu ; autre carte au même fond refusée ; fragment complété sur toute la hauteur, rangé parmi les cartes).

# Version 2.27.1 (13/12/2026) — nuit : Northwood vraiment écouté pendant le silence du DWD

Veille de la nuit du 12 au 13/12 chez F4NMK (2.26.4). Le DWD n'émet aucune carte de 22:12 à 04:30. La station est pourtant restée sur DDH3, muet, sans prendre une seule carte de Northwood (GYA), qui émet toute la nuit :

- **Contrôle reporté qui ne partait jamais à l'heure — corrigé.** Pour arriver juste avant une carte de Northwood, le contrôle est reporté (« ⏳ Contrôle de GYA reporté à 22:58:30 »). Le report était calculé avec l'intervalle de base de 8 min, alors que le prochain contrôle attend 16 ou 32 min après une série de contrôles sans résultat. Il partait donc 8 min trop tard (23:06:36 au lieu de 22:58:30), après le début de la carte, puis était reporté de nouveau, à 23:10:30, 23:22:30 et 23:34:30. Chaque report comptait de plus comme un contrôle sans résultat et allongeait l'intervalle. Le report utilise maintenant l'intervalle réel et ne compte plus comme un contrôle (arbiter._defer_recheck).
- **Retour sur une famille muette — corrigé.** Le seul contrôle fait (23:58:37, 90 s avant la carte de 00:00) ne trouvait aucune émission reconnue : Northwood coupe sa modulation entre deux cartes ; sur GYA2 seule une raie faible à 2 300 Hz, environ 12 dB. Le poste revenait donc sur DDH3, muet pour encore 4 h 30. Désormais, si la famille d'origine n'a aucune carte prévue dans l'heure et que la famille contrôlée en a une dans les 10 min, le poste reste sur la famille contrôlée. La fréquence retenue est celle de sa dernière carte reçue, ou celle conseillée par l'historique et la propagation (« 🌙 DWD n'a aucune carte prévue dans l'heure… »). De jour, ou quand le DWD émet bientôt, rien ne change : le retour du 01/12 à 17:11 (2.16.3) reste valable. Le retour vers la famille de référence avant ses cartes (04:30) n'est pas touché.
- Autotest : test_2271 (report à l'heure annoncée, pour les intervalles de 8, 16 et 32 min), test_2272 (DWD muet : reste sur Northwood ; DWD dans 30 min ou Northwood dans 25 min : retour).

# Version 2.27.0 (13/12/2026) — fusion des rediffusions : une carte plus lisible à partir de plusieurs réceptions faibles

Demande de F4NMK (12/12 au soir) : les cartes de nuit sur DDH3 sont peu lisibles, à cause de la propagation et de l'installation. Améliorer la lecture aiderait tous les OM dans le même cas.

Les services rediffusent la même carte plusieurs fois par jour :
- DWD : l'analyse de 10:50 est reprise à 12:36 et 13:56 ; les prévisions H+36 à H+108 de 05:12 à 08:17 sont reprises de 12:56 à 13:44 ;
- Northwood : les analyses marquées « rediffusion ».

Deux réceptions de la même carte ont un bruit indépendant et des évanouissements à des endroits différents. Les combiner est le gain le plus fort possible sans toucher à l'antenne. La station le faisait déjà pour le NAVTEX (2.25.0) ; c'est maintenant le cas des cartes WEFAX.

- **Recherche** (core/chart_copies.py) : quand une carte est archivée, la station cherche les réceptions des 14 dernières heures (jour même et veille) qui portent le même code de programme. Pour chacune, elle prend la seconde passe si elle a été gardée. Trois copies au plus.
- **Vérification sur l'image et recalage** (dsp/chart_fusion.py) : recalage par blocs de 32 lignes (écart vertical suivi d'un bloc à l'autre, origine de ligne libre), puis ligne par ligne entre les recalages voisins. Sur la paire réelle du 12/12 (analyse de 10:50 reçue à 11:01 sur DDK6, rediffusion de 13:56 reçue sur DDK3), le recalage trouve 91 lignes d'écart et trois origines de ligne successives (−6, −639 puis +530 px). Ce sont des resynchronisations en cours de carte.
- **Refus des cartes différentes** : deux cartes différentes ont souvent le même fond (côtes, quadrillage, cartouche). La fusion n'est faite que si au moins 50 % des blocs se ressemblent (corrélation ≥ 0,5). Mesures sur les cartes du 12/12 : même carte 88 à 90 % ; prévisions H+84 / H+108, 0 % ; analyses 06Z / 12Z, 2 %. Sur l'autotest : même fond, autre situation, 10 %.
- **Combinaison** : moyenne pondérée par la confiance de chaque pixel et l'inverse du bruit de chaque ligne (combinaison à rapport maximal), après ajustement des niveaux d'une copie sur l'autre. Une ligne noyée dans une copie est reprise de l'autre.
- **Banc** (extrait de la carte DWD de 11:46, deux réceptions simulées) :

  | Réceptions | copie 1 | copie 2 | fusion |
  |---|---|---|---|
  | 6 dB / 6 dB | 0,930 | 0,929 | 0,964 |
  | 3 dB / 3 dB | 0,856 | 0,855 | 0,924 |
  | évanouissements 8 dB / 8 dB | 0,525 | 0,536 | 0,640 |
  | 10 dB / 3 dB | 0,974 | 0,855 | 0,975 |

  Une bonne copie n'est jamais dégradée par une mauvaise. Paire réelle du 12/12 : carte de 14:07 plus propre, sans les amas noirs des pointages de stations ; isobares continues. Calcul en 0,6 s.
- **Archivage** : « …_fusion_carte.png », visible dans l'historique. Les cartes reçues ne sont pas modifiées. Journal : « 🧩 Fusion des rediffusions : carte combinée avec N réception(s) précédente(s) », ou « 🧩 Pas de fusion » si la carte au même code n'est pas la même.
- second_pass.render_body : rendu commun (pente, restauration, rotation) à la seconde passe et à la fusion.
- Note des fréquences (historique des réceptions, résumé de l'automatisme) : les fiches dérivées (« _2e_passe », « _fusion ») ne comptent plus comme des réceptions supplémentaires. La seconde passe doublait déjà le poids d'une carte depuis la 2.25 ; une fusion, plus propre que chaque copie, aurait en plus flatté la fréquence de la dernière copie.
- Autotest : l'historique ne compte pas la carte fusionnée.
- Autotest : test_2270 (autre carte au même fond refusée ; deux réceptions à 4 dB avec évanouissements, recalées et fusionnées : 0,50 / 0,50 → 0,59).

# Version 2.26.5 (12/12/2026) — seconde passe : les évanouissements restent à la seconde passe

Veille du soir sur la 2.26.4 de F4NMK (démarrée à 20:11 UTC) :

- **Ce qui va bien :** aucun débordement de la carte son depuis le passage en 2.26.4, alors que la 2.26.2 en signalait un après chaque seconde passe longue. Quatre cartes DDH3 de nuit (21:11, 21:30, 21:47, 22:11), toutes avec une seconde passe archivée, ce qui est normal pour un signal faible.
- **Ce qui est corrigé :** la seconde passe recopiait jusqu'à 114 lignes de la première passe par carte (22:11 : 112 lignes sur 1 297). Ces lignes étaient regroupées dans les évanouissements, où la première passe n'est que du bruit : ressemblance avec les lignes voisines 0,16, contre 0,49 sur l'ensemble de la carte. La seconde passe y était remplacée justement là où elle apporte le plus. Une ligne n'est désormais reprise que si la première passe y est fiable (ressemblance ≥ 0,6 avec une voisine). Le recalage ligne par ligne de la 2.26.3 n'est pas touché : sur la carte de 11:22, le titre reste propre.
- Autotest : test_2263 vérifie aussi qu'un évanouissement reste à la seconde passe.

# Version 2.26.4 (12/12/2026) — seconde passe nette (boucles recalées) et plus d'audio perdu pendant son calcul

Cartes DDK3 reçues chez F4NMK le 12/12 de 13:43 à 16:47, encore en 2.26.2 (la 2.26.3 a démarré à 18:04 UTC) :

- **Audio perdu au début de la carte suivante — corrigé.** Le journal montre un débordement de la carte son environ 20 s après chaque lancement de seconde passe sur les cartes longues : 14:44 (856 ms perdues, comblées par la 2.26.2), puis 15:04 et 15:40. La boucle de la seconde passe convertissait la carte entière (13 millions d'échantillons) d'un seul bloc et gardait la main jusqu'à 0,6 s : le rappel audio n'était plus servi. Elle travaille maintenant par tranches de 4 096 échantillons, avec un résultat identique au bit près. Mesure sur 2 200 lignes : attente maximale du fil audio 573 ms → 11 ms.
- **Texte « fantôme » des 2es passes (carte des glaces de 15:55, liste des émissions de 14:44) — corrigé.** La boucle avant est en retard sur le signal et la boucle arrière en avance. Sur un vrai signal, ce retard atteint environ 5 échantillons (environ 2 px) de chaque côté, et la moyenne dédoublait les traits fins. Les deux retards sont maintenant mesurés sur la carte elle-même, par corrélation avec le discriminateur, puis compensés avant la moyenne. Banc sur un extrait de votre carte DWD de 11:46, bruitée artificiellement :

  | SNR | direct | 2e passe 2.26.3 | 2e passe 2.26.4 |
  |---|---|---|---|
  | 12 dB | 0,978 | 0,955 | 0,979 |
  | 8 dB | 0,958 | 0,949 | 0,971 |
  | 5 dB | 0,909 | 0,936 | 0,958 |
  | 3 dB | 0,859 | 0,912 | 0,935 |

  Résultat identique sur un second extrait. Sur la mire synthétique du banc (grands aplats), la moyenne non recalée restait meilleure, parce que l'étalement y joue le rôle d'un lissage. Ce sont les cartes réelles, avec leurs traits fins, qui ont décidé.
- La règle de la 2.26.3 est conservée : la 2e passe n'est archivée qu'au seuil FM (clics ≥ 0,15 %).
- Autotest : test_2264 (boucle par tranches identique, gain des boucles recalées sur une carte de texte à 6 dB, fil audio jamais bloqué plus de 60 ms).

# Version 2.26.3 (12/12/2026) — seconde passe : plus de doublon flou sur signal fort, titre recalé

Analyse des cartes DDK6 reçues chez F4NMK le 12/12 (11:01, 11:22, 11:46), comparées pixel par pixel :

- **La 2.26.2 corrige bien les décalages par blocs** : carte de 11:46 sans aucun saut, aucun « 🩹 » ni « ⚠️ Carte son » au journal.
- **Seconde passe gardée seulement au seuil FM.** La boucle avant + arrière enlève les « clics » du bruit (gain net au banc : 0,72 → 0,83 à 3 dB, 0,57 → 0,63 en fading fort), mais elle adoucit les contours. Sur les signaux forts du 12/12, la 2e passe était moins nette que la 1re : netteté des contours 93 → 57, pixels gris 15 → 21 %. Le même effet a été reproduit sur l'enregistrement DDK6 du 02/12. La station mesure désormais la part de clics FM dans l'audio de la carte : en dessous de 0,15 % par ligne (médiane), la boucle n'est pas lancée et la 2e passe n'est pas archivée (« 🔁 Seconde passe non archivée … »). Mesures : DDK6 du 12/12 0 % ; enregistrements faibles DDK3 07:17 0,7 % et DDH3 21:36 2,8 %.
- **Titre haché de la 2e passe (11:22, « Ten ipe rature ») corrigé.** La 1re passe avait corrigé 3 sauts de ligne, ce qui décale quelques lignes (18 et 26 px) par rapport à l'audio conservé. Le recalage par blocs de 40 lignes ne les suivait pas. Chaque ligne est maintenant recalée seule quand le gain est net. Une ligne qui reste sans rapport avec la 1re passe reprend celle de la 1re passe. Vérifié sur les fichiers de 11:22 : titre propre.
- Essayé puis écarté : n'utiliser la boucle du direct que sur les lignes à clics. Sur l'enregistrement DDK6, la boucle rend en fait le direct plus net (pixels gris 4,4 → 3,7 %) : elle reste active sous 16 dB comme en 2.25.
- Autotest : test_2263 (recalage ligne par ligne, pas de 2e passe sur signal fort, 2e passe au seuil). test_2250 : 2e passe essayée à 5 dB.

# Version 2.26.2 (12/12/2026) — cartes décalées par blocs : audio perdu par la carte son, trou comblé

Cartes DDK6 du 12/12 (10:50 et 11:01, très bon signal, S9) : la suite de la carte saute d'un bloc d'environ
650 px vers la droite à deux reprises (vers les lignes 300-320 et 470, au moment du changement automatique
de préampli puis de l'enregistrement du plan de réception), alors qu'aucun échantillon n'a été jeté par la
station (colonne audio_drops du journal à 0). 650 px = 180 ms d'audio : c'est le pilote de la carte son qui
les a perdus, son tampon (latence « haute » MME ≈ 0,2 s) ayant débordé pendant que l'interpréteur Python ne
pouvait pas exécuter le rappel audio. La station ne le voyait pas : seul un drapeau d'état l'indiquait, et il
n'était pas lu. Le détecteur de saut sur l'image ne corrige que jusqu'à 160 px. Les cartes en 2.22.5 et
2.23.1 (10 et 11/12) ne montrent pas ces sauts ; la charge de calcul ajoutée depuis (boucle à verrouillage de
phase, seconde passe, prévision) rend ces débordements plus probables.

* **tampon d'entrée audio porté à 1 s** (au lieu de ≈ 0,2 s) : un ralentissement de moins d'une seconde ne
  perd plus rien (le spectre et le S-mètre ne sont pas retardés) ; repli automatique sur l'ancien réglage si
  le pilote le refuse ;
* **trou comblé** (dsp/audio_gap.py) : le temps écoulé (horloge haute précision) est comparé au nombre
  d'échantillons reçus ; au premier signe (drapeau de débordement ou rappel audio en retard), la station
  retient 2,5 s d'audio, mesure la durée perdue et met autant de silence à sa place : la suite de la carte
  garde son alignement, seules les lignes du trou sont vides (réparées par la restauration). Journal :
  « 🩹 La carte son a perdu ≈ 180 ms d'audio … ». Les drapeaux d'état de la carte son sont aussi notés
  (« ⚠️ Carte son : … débordement d'entrée ») pour confirmer le diagnostic ;
* fenêtre Prévision de propagation : message corrigé quand la position manque (plan, sinon locator Winlink).

Vérifié : test 2262 (trou de 180 ms : 651 px de décalage sans compensation, 3 px avec ; flux normal avec 10 ms
de gigue : rien retenu, rien inséré). Non vérifié sur le PC de F4NMK : que son pilote accepte le tampon de 1 s
et que les sauts disparaissent (le journal le dira : « 🩹 » ou « ⚠️ Carte son »).

# Version 2.26.1 (12/12/2026) — prévision de propagation : position prise comme pour les autres analyses

Journal de F4NMK, 12/12 à 10:42 UTC : « Prévision de propagation : position de l'opérateur non renseignée ».
La 2.26.0 ne lisait que la position du plan de réception ; chez F4NMK, la position vient du locator déclaré
dans Winlink Express (les prévisions locales s'en servent déjà). La prévision prend désormais la position
dans le même ordre que les autres analyses : plan de réception, sinon locator Winlink Express, sinon centre
de la zone à couvrir ; l'origine est rappelée dans le bilan (« réception : locator JN33… (Winlink Express) »).
Tant que la position manquait, la station gardait l'ancienne règle jour / nuit (rien de faux, mais pas de
prévision) et la pastille restait « ☀️ JOUR UTC (10h) » au lieu de « ☀️ JOUR · MUF … ».

Vérifié : test 2260 (plan sans position, locator Winlink JN33MN : prévision faite au bon endroit).

# Version 2.26.0 (12/12/2026) — prévision de propagation pour le choix des fréquences

Demande de F4NMK : choisir les fréquences par anticipation, d'après la propagation (données Internet quand la
liaison existe, sinon estimation selon la position, la saison, l'heure et le cycle solaire).

* **Modèle de propagation** (propagation/model.py) : foF2 au milieu du trajet émetteur → opérateur (hauteur du
  soleil, anomalie d'hiver, montée du matin avec ≈ 1 h de retard, vidage lent de la couche le soir), MUF et
  FOT d'un bond (géométrie sphérique), absorption en couche D (formule de George et Bradley), bruit plus fort
  aux basses fréquences, effet des orages géomagnétiques (Kp ≥ 5). Contrôles : foF2 de midi à moins de
  0,9 MHz des ionosondes de Dourbes, Rome, Roquetes, Athènes et Juliusruh le 11/12 à 13 h UTC ; sur les 18
  bonnes cartes DWD reçues chez F4NMK du 06 au 11/12 (DDH3 la nuit et à l'aube, DDK3 le matin et le soir,
  DDK6 en milieu de journée), la prévision hors ligne conseille la fréquence effectivement reçue 18 fois sur
  18 ; les deux cartes partielles médiocres sur DDK3 à 21 h étaient prévues « près de la MUF ».
* **Météo de l'espace** (propagation/space_weather.py), toutes les 30 min dans un fil séparé, jamais quand
  l'accès Internet est coupé (bouton 🌐) : flux solaire à 10,7 cm et indice Kp (NOAA SWPC), foF2 mesuré par les
  ionosondes européennes (prop.kc2g.com, données GIRO). Le foF2 du modèle est corrigé par le rapport mesure /
  modèle des ionosondes proches du milieu du trajet (pleinement sur l'heure, puis demi-vie 3 h pour la
  prévision lointaine). Sans Internet : flux de la prévision officielle du cycle 25 (table NOAA jusqu'à fin
  2030), Kp supposé calme. Relevé gardé dans configuration/meteo_spatiale.json.
* **Choix de fréquence** : la prévision remplace partout la règle fixe « nuit de 17 à 7 h UTC » et le bonus
  jour / nuit — classement des fréquences sœurs pour la relève, choix de retour aux cartes, fréquence d'un
  bulletin quand tout est mesuré faible, fréquences mesurées par la veille et par le scan RTTY DWD (les
  fréquences prévues fermées ne sont plus essayées). Elle reste derrière les mesures récentes, le spectre du
  poste et l'historique de vos cartes. Elle est évaluée au milieu de la prochaine carte si celle-ci commence
  dans les 30 min (au crépuscule, on se cale pour la carte entière). « Ensuite : » donne pour chaque carte à
  venir la station prévue à son heure.
* **Affichage** : Réception › Prévision de propagation — courbes MUF / FOT / LUF sur 24 h, fréquences des
  stations (trait épais là où chacune est conseillée), début des cartes, plan horaire des fréquences,
  conditions (R, Kp, ionosondes utilisées) et bilan de la prévision sur vos dernières cartes
  (configuration/propagation_bilan.json, rempli à chaque carte reçue). Colonne « Prévision » dans le tableau
  des stations. Pastille de la barre : « 🌙 NUIT · MUF 6,4 » (détail en infobulle). Bilan au journal toutes
  les 3 h (« 🌐 Propagation — … »).

Vérifié : test 2260 (modèle / ionosondes, cartes réelles de F4NMK, lecture des trois sources et du cache,
correction par ionosonde, choix et bonus dans la station, rien téléchargé quand Internet est coupé), essai
Qt (fenêtre de prévision), autotest complet. Non vérifié : les téléchargements réels depuis le PC de F4NMK
(sites inaccessibles depuis mon environnement ; formats relevés le 11-12/12) et la qualité de la prévision
sur Northwood et Athènes (aucune carte récente pour comparer).

# Version 2.25.0 (11/12/2026) — WEFAX plus robuste au signal faible, seconde passe, NAVTEX combiné

Demandé par F4NMK (idées 1, 2, 5 et 6 de la liste du 11/12). Mesures sur le banc simulé (outils/banc_hf.py,
corrélation carte décodée / carte émise, 3 tirages par condition) et sur 5 enregistrements réels de F4NMK
(DDH3, DDK3, DDK6, GYA3, 01-02/12, copiés en lecture seule).

* **Boucle à verrouillage de phase quand le signal est faible** (dsp/wefax_demod.py) : sous ~16 dB, une
  boucle du 2e ordre suit la fréquence au lieu du discriminateur par différence de phase, qui « décroche »
  dans le bruit (le grain des cartes faibles). Jamais pendant START, phasage et STOP (mesure d'horloge et
  détection inchangées) ; repli automatique quand une porteuse fixe est repérée dans le canal (un brouilleur
  capture la boucle : essayé à 1800 Hz -3 dB, la carte passait de 0,739 à 0,522 et de faux START
  apparaissaient). Banc : SNR 10 dB 0,885 → 0,916 · 6 dB 0,748 → 0,834 · 3 dB 0,593 → 0,724 · 0 dB 0,403 →
  0,519 · flutter 8 dB 0,561 → 0,652 · fading fort 10 dB 0,493 → 0,558 · QRN 15 dB 0,907 → 0,925 · propre et
  brouilleurs inchangés. Enregistrements réels : sans carte de référence, pas de chiffre honnête ; à l'œil,
  fond nettement plus blanc et moins de stries sur DDH3 de nuit, gain douteux sur GYA3 très faible.
  Coût : ~3 ms de plus par ligne de 500 ms.
* **Seconde passe** (dsp/second_pass.py) : la feuille garde l'audio de chaque ligne tracée (11 kHz, 16 bits,
  ~30 Mo pour 2 800 lignes, recadrages suivis). Une fois la carte archivée, un fil séparé la redémodule avec
  l'accord final dès la première ligne et une boucle passée dans les deux sens du temps (moyenne avant +
  arrière : plus de retard sur les traits, raccrochage après les creux). Le résultat, recalé sur la première
  passe et restauré de la même façon, est archivé à côté (…_2e_passe_carte.png, visible dans l'historique,
  sa propre fiche .json avec le bilan) ; la carte d'origine et sa copie Winlink ne sont jamais modifiées.
  Banc, direct → seconde passe : SNR 6 dB 0,839 → 0,893 · 3 dB 0,724 → 0,833 · flutter 8 dB 0,652 → 0,743 ·
  fading fort 10 dB 0,558 → 0,617 · propre 0,965 → 0,971 · QRN 15 dB 0,925 → 0,914. Sur DDK3 réel avec bruit
  ajouté (6 dB) : « H » et chiffres sans traînée, fond plus propre. ~10 ms par ligne en arrière-plan
  (≈ 25 s pour une carte de 20 min), avec des pauses pour l'interface.
* **NAVTEX : rediffusions combinées** (rtty/navtex_merge.py) : chaque copie d'un message est gardée 96 h
  (configuration/navtex_copies.json) ; à la deuxième copie du même identifiant, les copies sont alignées et
  combinées par vote, pondéré par leur taux d'erreur. Un caractère illisible dans toutes les copies reste
  « * ». Numéro 00 (urgent, non numéroté) jamais combiné. Message combiné dans bulletins/NAVTEX_…_combine.txt.
  Simulation SITOR-B (flutter -2 dB) : 2 caractères illisibles → 0 ; erreurs simulées de 20 % : 80 % de
  caractères justes avec une copie, 93 % avec deux, 97 % avec trois.
* **RTTY : pondération des deux tonalités par leur niveau — essayée, non livrée.** Banc RTTY (6 tirages,
  fading sélectif, pente de filtre de 10 à 20 dB, accord en bord de bande) : aucun gain mesurable, et le
  flutter se dégradait (28,8 % → 37,0 % d'erreurs). L'ATC actuelle place déjà le seuil sur la tonalité
  forte. À reprendre sur de vrais enregistrements RTTY.

Vérifié : banc simulé (ci-dessus), tests 2250 et 2251 (relecture d'une carte à 8 dB dans la station : seconde
passe archivée, même taille, au moins aussi fidèle ; NAVTEX simulé de bout en bout), autotest complet, essai Qt.
Non vérifié : en réception réelle chez F4NMK (Windows, IC-705).

# Version 2.24.1 (11/12/2026) — les « plantages » étaient des redémarrages de Windows Update

Bilan 🩺 de la 2.23.2 au premier démarrage chez F4NMK : le 10/12, redémarrage demandé par MoUsoCoreWorker.exe
(Windows Update, « Service pack (planifié) ») à 13:07:02 UTC — dernier signe de vie de la station 13:06:05 ;
le 11/12, même cause à 04:53:43 — dernier signe de vie 04:52:51. L'application n'avait pas planté : Windows
l'a fermée sans qu'elle s'en aperçoive. (Le 11/12 à 06:34 : arrêt demandé depuis le menu Démarrer.)

* **accents** : la sortie de wevtutil était lue en UTF-8 (« Red�marrer ») ; elle est demandée en Unicode
  (/uni:true), avec repli UTF-8, page de code OEM puis ANSI ;
* **fermeture propre quand Windows ferme la session** (arrêt, redémarrage pour mise à jour) : carte en cours
  enregistrée, préférences, gain RF de l'opérateur rendu, liaison fermée, journal « 🪟 Windows ferme la
  session » ; Qt (commitDataRequest) et Tkinter (WM_SAVE_YOURSELF). Au démarrage suivant : « la session
  précédente a été fermée proprement par Windows (… Windows Update …) » au lieu d'un faux plantage ;
* **relance par Windows après une mise à jour** : la station s'inscrit auprès du gestionnaire de redémarrage de
  Windows (RegisterApplicationRestart ; pas pour les plantages, déjà relancés par le gardien). Effet seulement
  si l'option Windows « Enregistrer automatiquement mes applications redémarrables et les redémarrer lorsque je
  me reconnecte » est active et que la session se rouvre ; aucun réglage de Windows n'est modifié ;
* **redémarrage en attente signalé** : toutes les heures, le registre est lu (sans rien modifier) ; si une mise
  à jour attend de redémarrer, le journal le dit (au plus toutes les 6 h) avec les heures d'activité et la
  façon de choisir le moment.
* **boutons coupés à droite en affichage standard** (capture de F4NMK, 11/12) : le titre du spectre contient le
  nom Windows de l'entrée audio (« 1: Microphone (…) ») ; en affichage standard (lettres espacées) il était plus
  large que la colonne de droite, qui débordait alors de son cadre : ATT −20, Stations, Contraste, Corriger,
  Réglages coupés. Le titre est désormais raccourci par « … » (texte complet en infobulle) et n'élargit plus la
  colonne ; l'affichage radioamateur, aux lettres non espacées, n'était pas touché.

Vérifié : essai Qt « colonne de droite » (titre de 100 caractères, deux affichages : aucun bouton hors cadre), test 2241 (accents dans 4 encodages ; arrêt de Windows : fermeture propre, session suivante non
comptée comme plantage ; message), fin de session Qt hors écran, autotest complet, essai Qt. Non vérifié sur
Windows : la relance par Windows après une vraie mise à jour (dépend du réglage de l'opérateur).

# Version 2.24.0 (11/12/2026) — station qui repart seule, interface plus légère, accueil du premier lancement

Demande de F4NMK : optimiser et ajouter des ajustements utiles.

* **relance automatique après un plantage** : le lanceur (Qt, Tkinter, .exe) démarre la station comme
  sous-programme et la relance 15 s après un arrêt brutal (plantage natif, abandon), 3 fois par heure au plus
  (au-delà : message, plus de relance, pour ne pas boucler sur un défaut permanent). Pas de relance après une
  fermeture normale, une erreur au démarrage ou un arrêt forcé (Gestionnaire des tâches). La station relancée
  le dit au journal (« 🔁 Relance automatique n° … ») ; le bilan 🩺 de la 2.23.2 en donne la cause. Relances
  notées dans `configuration\demarrage\relances.csv`. Désactivation : `--sans-relance` ou
  `configuration\relance_automatique.json` → `{"active": false}`. Les 10 et 11/12, la station était restée
  arrêtée 7 h puis 13 h ;
* **spectre BF 8 fois plus léger** : la densité spectrale (méthode de Welch), calculée une dizaine de fois par
  seconde dans le fil de l'interface, ne passe plus par `scipy.signal.welch` (fenêtre reconstruite et contrôles
  à chaque appel) mais par `dsp/fast_psd.py` (fenêtre gardée, segments sans copie, une FFT) : mêmes valeurs à
  1e-14 près. Mesuré pendant une réception rejouée en temps réel (90 s) : analyse du spectre 11,1 s → 1,3 s ;
  fil de l'interface 16 % → 7 % d'un cœur (une partie de l'écart venait du faux port série du banc, qui
  tournait à vide : il attend désormais comme un vrai port). Aussi utilisé par le RTTY et le diagnostic du scan ;
* **accueil du premier lancement (Qt)** : s'il manque l'indicatif ou la position, une fenêtre les demande
  (indicatif, locator ; locator de Winlink Express proposé) ; « Plus tard » la referme jusqu'au démarrage
  suivant. Les deux réglages restent dans Réglages › Opérateur et › Plan de réception ;
* **plus de dossier « F4NMK » par défaut** : sans indicatif, les données d'une installation neuve vont dans
  `donnees\operateurs\OPERATEUR` ; les stations déjà réglées (indicatif enregistré) ne changent pas.

Vérifié : test 2240 (spectre identique à scipy ; gardien : plantages simulés puis session normale ; position
par locator, locator faux refusé, dossier neutre), essai de la fenêtre d'accueil hors écran, autotest complet,
essai Qt. Non vérifié sur Windows : codes de sortie réels d'un plantage (0xC0000005…), relance du .exe.

# Version 2.23.2 (11/12/2026) — arrêts brutaux : la cause est gardée et lue dans le journal de Windows

F4NMK, 11/12 : « ça fait 2 jours que l'application plante toute seule ». Journaux : deux sessions arrêtées
net, sans erreur Python et sans gel de l'interface (l'enregistreur de gel n'a rien écrit) : le 10/12 vers
13:06 UTC (2.22.5, après 6 h 38, en pleine réception d'une carte DDK6) et le 11/12 vers 04:52 UTC (2.23.1,
après 8 h, en attente sur DDH3). La trace écrite par faulthandler (`plantage_qt.txt`) avait été **effacée au
démarrage suivant** : la cause était perdue. Rien ne permettait non plus de distinguer un plantage du
programme, un redémarrage de Windows (mise à jour du 8/12 ; 04:52 est l'heure typique d'un redémarrage
automatique) ou un épuisement de la mémoire.

* **trace gardée** : si la session précédente n'a pas fini normalement, sa trace devient
  `plantage_qt_AAAAMMJJ_HHMMSS.txt` (les 5 dernières) ; même chose en Tkinter (`plantage_tk.txt`, nouvelle) ;
* **marqueur de session** (`configuration\demarrage\session.json`) : début, dernier signe de vie, ressources,
  fermeture propre ou non ;
* **bilan au démarrage** (lignes 🩺 du journal) : « la session précédente (version, début, dernier signe de vie
  après X h) ne s'est pas fermée normalement », ressources à ce moment, résumé de la trace, puis **cause
  probable lue dans le journal de Windows** (wevtutil, lecture seule) : plantage d'un composant (lequel, code),
  programme fermé parce qu'il ne répondait plus, redémarrage demandé (par Windows Update…), arrêt inattendu
  (courant, batterie), mise en veille. Au premier démarrage de cette version : bilan des arrêts des 7 derniers
  jours, donc des deux plantages du 10 et du 11/12 ;
* **santé du processus** dans le fichier « vivant » toutes les 10 min : mémoire (pic, privée), objets GDI /
  USER de Windows (refusés au-delà de 10 000), poignées, fils ; alerte au journal si une limite approche.

Recherche de fuite : essai d'endurance de 25 min (interface Qt, poste IC-705 simulé, relectures WEFAX en
boucle) : mémoire, objets Python, objets Qt et fils stables d'une relecture à l'autre ; journal et
téléscripteur plafonnés (1 500 / 3 000 lignes). Pas de fuite trouvée sur ce banc (Linux, sans affichage ni
carte son réels) : ce qui est propre à Windows (pilote audio, objets graphiques, mises à jour) sera tranché
par le bilan ci-dessus au prochain démarrage.

Vérifié : test 2233 (journal de Windows simulé : plantage de Qt6Gui.dll, redémarrage par Windows Update ;
marqueur ; trace gardée ; santé), autotest complet, essai Qt, découpage logique / interface.

# Version 2.23.1 (09/12/2026) — corrections de la revue appliquées

Suite donnée point par point : `docs/REVUE_2.23.md`, § 5. Rien n'a été changé sans mesure avant / après sur
le même banc.

* **RTTY sous flutter (fading rapide)** : pour chaque polarité, un second décodeur lit la décision par
  rapport (m−s)/(m+s), insensible au niveau ; il n'est choisi que si le décodeur habituel (ATC) lit moins de
  75 % de caractères valides. CER : flutter 12 dB 45,8 → 31,1 % ; 20 dB 41,4 → 27,2 % ; fadings, QRN,
  SNR faibles inchangés ; bruit seul : toujours 0 caractère. NAVTEX inchangé ;
* **mots tombés dans la rangée des chiffres** (LTRS perdu : « )92 » au lieu de « LOW ») remis en lettres pour
  la lecture et la traduction, seulement si le mot obtenu est du vocabulaire météo ; texte brut jamais
  modifié ; nombres, positions et indicatifs jamais touchés ;
* **APRS météo VHF (nouveau, hors réception en direct)** : paquet `aprs/` (démodulateur AFSK 1 200 Bd,
  trames AX.25 contrôlées par CRC, relevés météo en unités métriques) et outil
  `outils/decoder_aprs.py ENREGISTREMENT.wav` ;
* **test rapide** `outils/test_rapide.py` (16 vérifications en 5 s, sans fenêtre ni poste) à lancer après
  chaque modification ; autotest : tests 2231 et 2232 ;
* analyse statique : 23 remarques (imports et variables inutilisés) → 0 ;
* WEFAX START / STOP : mesuré sur les décisions (et non plus les lignes) : 12 / 12 jusqu'à SNR −4 dB et en
  fading moyen 6 dB ; laissé tel quel. Le chiffre « STOP 5 sur 10 » du rapport 2.23.0 comptait des lignes.

Non fait : NAVTEX choisi selon la position (lettres et horaires des stations non vérifiables ici : liste
officielle nécessaire) ; couleurs Qt écrites en dur (changement visuel non vérifiable sans écran Windows).

# Version 2.23.0 (09/12/2026) — revue : réception plus robuste, décodage plus léger, interface Qt modernisée

Revue complète demandée par F4NMK (optimisation, robustesse WEFAX / RTTY, autres sources radio, interface).
Rapport détaillé, mesures et sources radio recensées : `docs/REVUE_2.23.md`.

* **WEFAX : strie verticale en début de ligne supprimée.** La phase de l'oscillateur local sautait à chaque
  pas d'AFC (et une fois par heure) : une vingtaine de pixels abîmés en début de ligne (écart-type 24 → 0,15
  niveau de gris sur une teinte unie). Banc : SNR 10 dB 0,865 → 0,885 ; QRN 0,891 → 0,907 ; accord +40 Hz
  0,919 → 0,935 ; autres cas inchangés ;
* **RTTY et NAVTEX : accord retrouvé seul jusqu'à ±250 Hz** (squelch fermé ; deux mesures concordantes
  exigées ; une tonalité seule ne déplace rien). CER à 5 dB : RTTY +45 Hz 84 % → 3,6 % ; +60 Hz 97 % →
  1,0 % ; −90 Hz 100 % → 3,6 % ; NAVTEX −90 Hz 33 % → 0,4 % ; bruit seul : 0 caractère, accord immobile ;
* **décodage texte plus léger** : moyenne glissante du filtre adapté en somme cumulée (même résultat, temps
  linéaire) et un seul spectre par évaluation. RTTY 5,8 → 3,5 % d'un cœur, NAVTEX 5,2 → 3,7 % ;
* **banc HF** : le NAVTEX simulé (1 700 Hz) était décodé réglé sur 1 900 Hz, soit 200 Hz de désaccord non
  voulu dans tous les résultats publiés. Corrigé ; cas « accord +60 / −90 Hz » et « flutter » ajoutés ;
* **interface Qt** : thème complet (menus, listes, tableaux, onglets, champs, cases cochées, barres de
  défilement des fenêtres de réglages), palette unique, boutons à rôle (*Réception* = action principale,
  verte quand elle tourne) ; pastille « 📍 Position non renseignée » cliquable vers *Réglages › Plan de
  réception* ; raccourcis Ctrl+K (connexion + scan), Ctrl+R (réception), Ctrl+B (bulletin), Ctrl+L (dernière
  carte) ; présentation « radioamateur » complétée de même.

Reste à faire (mesuré, non corrigé) : RTTY sous flutter (CER 39–46 % à 12–20 dB) ; START / STOP WEFAX sous
fading moyen ; voir le rapport.

Vérifié : bancs avant / après sur le même banc corrigé, autotest (nouveau test 2230), essai Qt, captures des
fenêtres. Non vérifié : réception réelle sur l'air, PC Windows.

# Version 2.22.5 (08/12/2026) — compilation en .exe par un fichier .bat

* **`Compiler_Station_WEFAX_PRO_exe.bat`** (dossier du programme) : trouve Python 3.13 / 3.12, crée un
  environnement de compilation à part (`.venv_compilation`, seules les dépendances du programme et
  PyInstaller), compile le lanceur universel (Qt par défaut, Tkinter sinon) avec le guide illustré, le logo
  et tous les modules, range le résultat dans `dist\station_wefax_pro_X.Y.Z\StationWEFAXPro.exe` (dossier de
  version : les données communes `dist\StationWEFAXPro` sont reprises d'une version à l'autre) et fabrique
  `station_wefax_pro_X.Y.Z_windows.zip` à distribuer. Si le dossier contient déjà les données de la version
  Python, il propose de les partager (après le .zip, qui reste neutre). Options `--sans-zip`, `--propre` ;
* le menu Réglages › Compiler en .exe (Tkinter) ouvre ce script dans sa propre fenêtre au lieu d'une
  ancienne commande PyInstaller (interface Tkinter seule, sans guide ni logo) ;
* .exe sans console : une erreur de démarrage s'affiche dans une fenêtre Windows au lieu de planter sur
  « Entrée pour fermer » ;
* dossiers `dist`, `compilation`, `.venv_compilation` exclus du dépôt.

Vérifié : compilation réelle PyInstaller 6.22 avec les mêmes options (sous Linux, faute de Windows ici),
programme compilé lancé : interface Qt prête, données créées à côté du dossier de version, guide et logo
présents, recherche du poste active. Le .bat lui-même n'a pas pu être exécuté ici (pas de Windows) :
structure contrôlée, à valider par une première compilation sur PC.

# Version 2.22.4 (04/12/2026) — port du poste tenu par un autre programme : diagnostic et reprise automatique

F4NMK, 04/12 : « j'ai installé un programme et depuis je ne peux plus me connecter ». Journal : jusqu'à
19:38 UTC, liaison normale sur COM14 (IC-705, CI-V 0xA4) ; à partir de 20:10, Windows refuse l'ouverture de
COM14 et de COM15 (les deux ports USB de l'IC-705) : « PermissionError(13, 'Accès refusé') ». Un autre
programme les tient ouverts : sur le PC, Decodium (logiciel FT8 dérivé de WSJT-X, avec commande CAT et PTT)
venait d'être installé — suspect principal, non confirmé (configuration de Decodium non lue). L'application
prenait ce refus pour un poste éteint : « Radio non détectée… Allumez la radio », et relançait toutes les 15 s
trois recherches complètes (13 s de sondes chacune, toutes les vitesses sur chaque port).

* un refus d'ouverture (« accès refusé ») est reconnu comme **port occupé par un autre programme** ; les
  autres vitesses ne sont plus essayées sur ce port ;
* message clair, une seule fois : quel port (« COM14 est le port qui commandait votre poste »), quels
  programmes radio ouverts peuvent le tenir (liste de logiciels connus : Decodium, WSJT-X, JTDX, flrig,
  OmniRig, wfview, CS-705, terminaux série…), et quoi faire ; barre d'état explicite ; plus de « Allumez la radio » ;
* **retour automatique à la normale** : tant que le port reste tenu, un simple essai d'ouverture est refait
  toutes les 15 s (aucune sonde, aucune commande au poste) ; dès qu'il est libéré, liaison, profil de
  réception et scan reprennent d'eux-mêmes, avec « 🔓 Port libéré : liaison rétablie » au journal ; un port
  apparu ou disparu (poste rebranché, renuméroté) relance une recherche complète ; la reprise automatique vaut
  aussi après un clic sur « Connecter » ;
* l'application ne ferme jamais un autre programme et ne touche pas à ses réglages ;
* sécurité : le port est désormais ouvert RTS bas dès l'ouverture (Windows montait RTS un instant avant que
  l'application ne le baisse).

Vérifié : test 2224 (port refusé simulé sur un IC-705 simulé, puis libéré ; message unique côté
application), ouverture réelle par pyserial sur un port virtuel (RTS bas), autotest complet, essai Qt. Pas
encore vérifié sur le PC de F4NMK avec le port réellement tenu par Decodium.

# Version 2.22.3 (04/12/2026) — chute d'eau plus grande dans l'afficheur

F4NMK, 04/12 : « agrandis le waterfall, il y a de la place ». Dans l'afficheur de la façade radioamateur (grand
écran), la colonne de la station réservait une part fixe de la largeur, bien plus que son texte : place vide
entre « Northwood (UK) » et la chute d'eau.

* la colonne station prend la largeur de son texte (indicatif et nom) ; la chute d'eau prend tout le reste
  jusqu'au S-mètre, et toute la hauteur entre les annonciateurs et la ligne du bas (environ 400 px de large au
  lieu de 315 sur un écran de 1 920 px) ; écran étroit inchangé.

Vérifié : rendu de l'afficheur comparé avant / après, essai de l'interface Qt.

# Version 2.22.2 (04/12/2026) — la carte annoncée est celle de la station écoutée

Signalé par F4NMK le 04/12 à 06:32 UTC : poste sur DDH3 (DWD), l'en-tête annonçait « Northwood — Analyse de
surface (00Z) — rediffusion · poste encore sur DDH3 · dans 4 min », alors que la ligne « Ensuite » donnait la
carte DWD de 06:38 et que le poste n'allait pas chercher Northwood (journal : aucune bascule prévue). L'en-tête
prenait la carte la plus proche toutes stations confondues.

* la prochaine carte annoncée (fenêtre principale, Bulletins & hybride, Qt et Tk) est celle de la famille que le
  poste suit — la même que « Ensuite » ; une autre station n'est citée que si la famille suivie n'a plus de
  carte prévue, avec « autre station, poste sur … ».

Vérifié : test 2222 (le cas du 04/12 rejoué, et le cas inverse poste sur Northwood), autotest complet, essai Qt.

# Version 2.22.1 (04/12/2026) — chez l'opérateur, où qu'il soit : plus de position par défaut

Question de F4NMK : les prévisions doivent suivre l'endroit de l'opérateur ou la zone qu'il doit couvrir, pas
Le Cannet. C'était le cas dès que la position était réglée ; mais sur une installation neuve, sans réglage,
l'application calculait en silence pour Le Cannet (43,58 N / 7,02 E, 500 km). Corrigé avant la diffusion aux
ADRASEC :

* **aucune position par défaut** : tant que l'opérateur n'a pas indiqué où il est, ni la frise 0-12 h, ni le
  secteur 3-6 h, ni le « près de chez vous » des bulletins, ni le message de secours ne sont calculés ; l'écran
  affiche « 📍 Position non renseignée » et dit où la régler (une fois, au journal, au premier calcul). Le
  carnet de vérification n'enregistre rien. Les avis de coup de vent du bulletin compilé sont alors tous
  repris (aucun tri par distance possible) ;
* **Réglages › Plan de réception** : « Position de la station, ou centre de la zone à couvrir » — locator
  Maidenhead (JN33 ≈ 100 km, JN33AN ≈ 5 km) ou latitude / longitude (virgule acceptée, O / W pour l'ouest), et
  le rayon à couvrir. Champs vides = position retirée ; saisie fausse refusée avec un message. Le locator
  retenu est affiché ; la frise et le bandeau sont recalculés aussitôt ;
* **case d'analyse** : une case placée par l'opérateur sur une carte repérée reste la zone (zone à couvrir) ;
  une carte repérée dont la case n'a jamais été placée centre d'elle-même la case sur la position déclarée.
  La position de la case par défaut (calée sur Le Cannet) ne compte plus comme un choix de l'opérateur ;
* **locator Winlink Express** : sans position saisie, le locator que l'opérateur a déclaré dans Winlink
  Express (Grid Square) sert de position, et l'écran le dit (« locator JN33MN déclaré dans Winlink Express, à
  changer si besoin ») ; une position saisie dans le plan de réception l'emporte toujours ;
* **GRIB Saildocs** : la zone suit la même position ; sans aucune, aucune demande n'est préparée ;
* libellés neutres : plus de « 06/83 », « Le Cannet / Mt Vinaigre » ni de secteur prérempli « Le Cannet /
  Alpes-Maritimes » dans l'interface ; aides et guide mis à jour.

Stations existantes : un plan de réception enregistré avant 2.22.1 garde sa position, et une case enregistrée
garde sa place. Chez F4NMK (lu sur son PC, sans rien modifier), aucun plan de réception n'avait été enregistré :
la station tournait elle aussi sur la position cachée. Elle prendra désormais le locator de Winlink Express,
JN33MN (43,56 N / 7,04 E, à 3 km de l'ancien point), nom de secteur « Le Cannet / Alpes-Maritimes » inchangé.

Vérifié : autotest (nouveau test 2221 : locator, plan neuf / ancien, saisie refusée, case centrée, aucune
prévision sans position, GRIB) et essai de l'interface Qt (premier lancement sans position, saisie d'un
locator). Essais sur simulateur et fichiers de test, pas encore sur une installation neuve réelle.

# Version 2.22.0 (03/12/2026) — les 12 prochaines heures chez vous, fiabilité mesurée, message de secours

Objectif de F4NMK : qu'en cas de coupure des réseaux un opérateur ADRASEC puisse dire, avec la seule station
HF, le temps à 3, 6 et 12 h près de chez lui, avec une fiabilité connue ; simple et robuste.

**Frise 0 → 12 h au point de l'opérateur** (weather/outlook.py, premier onglet du Bulletin météo) :
* prévisions par points du DWD reçues en RTTY lues à maintenant, +3, +6, +9 et +12 h : interpolation entre
  les deux échéances qui encadrent l'heure (le vent comme un vecteur), puis entre les points voisins (poids en
  1/distance²) ; vent, rafales, mer, averses / orages / brouillard ;
* un bulletin plus ancien comble les heures que le dernier ne couvre pas et garde un point qu'il ne cite plus
  (le 28/11, le point « mer Ligure » manquait au bulletin de midi) ;
* « jusqu'à 6 au large » : un point proche plus venté à la même heure, signalé et non lissé ;
* l'observation de l'opérateur (ou un SYNOP / SHIP à moins de 100 km, moins de 3 h) fait « maintenant » et
  pèse encore à +3 h (50 %) et +6 h (20 %) ; une baisse rapide de pression (≥ 3,6 hPa / 3 h) ajoute une
  force aux échéances suivantes (deux au-delà de 6 hPa) ;
* sans prévision pour une heure, la case le dit : rien n'est extrapolé.

**Fiabilité mesurée** (carnet de vérification, dossier de profil de l'opérateur, 60 jours) : chaque prévision
(+3 à +12 h, une par tranche de 3 h) est gardée puis comparée à ce qui s'est passé — l'observation de
l'opérateur, un SYNOP / SHIP à moins de 100 km, à défaut un bulletin émis plus tard (contrôle plus faible,
toujours distingué). Juste = force dans la plage à ±1, direction à moins de 45° (ignorée par vent faible). La
fiabilité affichée passe d'estimée (barre hachurée) à mesurée (barre pleine) à partir de 8 contrôles, les
vraies observations d'abord. Essai rétrospectif sur les bulletins reçus chez F4NMK les 20/11, 28/11 et
02-03/12 : 10 contrôles, tous contre des bulletins plus récents — le mécanisme est en place, la mesure se
construira avec les observations de l'opérateur.

**Message de secours** (six lignes, à lire en phonie ou à envoyer par Winlink) : indicatif, heure, secteur,
maintenant, +3 / +6 / +12 h, pression si elle bouge, fiabilité à 6 h, « Pas un avis officiel ». Boutons
Copier et Envoyer par Winlink.

**Écran principal** : la ligne « Secteur 3-6 h » devient « ⏱ +3 h NE 4 · +6 h E 4-5 · +12 h SE 5 · fiab. B ».
**Bulletin texte** : bloc « Le temps sur votre secteur, de maintenant à +12 h ».

Calcul toutes les 10 min hors de l'interface (avec l'aperçu du secteur), contrôle et enregistrement du carnet
au même moment. Aide « Les 12 prochaines heures et le message de secours », guide.

**Corrections trouvées en route** :
* recherche automatique du poste : depuis la 2.21.2, les adresses CI-V des autres Icom étaient essayées sur
  TOUS les ports et à toutes les vitesses ; un port muet coûtait 9 s de plus à chaque recherche (16,5 s au lieu de
  7,2 s, poste éteint), et l'essai de l'interface Qt échouait parfois faute de pouvoir fermer pendant la
  recherche. Elles ne sont plus essayées que sur un port de type Icom (puce USB Icom ou Silicon Labs CP210x) ;
* version Tkinter : le calcul en arrière-plan ne lit plus aucune variable de l'interface (nom du secteur,
  indicatif), lues avant dans le fil de l'interface — Tkinter n'accepte pas d'appels d'un autre fil.

# Version 2.21.3 (03/12/2026) — nuit sans cartes : molette sur le sélecteur de mode, MANUEL limité, gain RF

Audit de la nuit du 02 au 03/12 chez F4NMK (lecture seule des journaux) : aucune carte de 19:15 à 06:30 UTC.

**Cause** : à 21:17:08 UTC le mode est passé HYBRIDE → WEFAX → BULLETINS → MANUEL dans la même seconde. C'est
la molette : en faisant défiler le panneau de gauche, trois crans passés sur le sélecteur de mode, qui gardait le
focus d'un choix fait à 19:25, ont changé le mode sans clic. En MANUEL, aucune bascule automatique : le poste
est resté sur DDK9 en RTTY jusqu'au matin.

**Corrections** :
* garde-molette dans toute l'interface Qt : une liste déroulante fermée ne change jamais de valeur à la molette
  (elle fait défiler le panneau) ; un champ numérique ou un curseur seulement après un clic dedans ;
* mode MANUEL et pause manuelle limités : sans action de l'opérateur pendant 60 min (changement de mode, choix
  de station), retour automatique au mode HYBRIDE, écrit au journal ;
* le bandeau annonce le mode en tête (« ⏸ Mode MANUEL : aucune bascule automatique ») avec l'heure du retour,
  au lieu d'afficher le programme comme s'il allait être suivi ;
* gain RF automatique : à la fermeture, le gain baissé par l'automatisme est rendu à l'opérateur. Sinon le poste
  restait au palier réduit et, au démarrage suivant, ce palier devenait la référence (100 % la veille, 80 % ce
  matin) ;
* gain RF automatique : après deux essais annulés d'affilée faute d'émission, pause de 15 min (de 03:07 à 06:30,
  un essai lancé puis annulé toutes les 2 à 5 min sur une émission intermittente).

**Lanceur universel** `Lancer_Station_WEFAX_PRO.bat` : cherche un Python 3.13 ou 3.12 qui a les bibliothèques
(lanceur `py`), sinon `python` du PATH, et ouvre l'interface choisie (Tkinter si PySide6 manque). L'ancien
`lancer_station_wefax_2.11.2.bat` contenait le chemin de Python de la station de F4NMK. Lanceur écrit pour
Windows mais pas exécuté ici (pas de Windows dans l'environnement d'essai).

Test « aperçu par bande » : la référence de coût est prise une fois la fenêtre de contexte pleine (les toutes
premières bandes, plus petites, faisaient échouer le test au hasard ; coût mesuré stable de 150 à 190 ms par
bande sur la DDK3 de 18:19, 2 277 lignes).

Rien d'autre d'anormal : aucun blocage de l'interface (signal de vie toutes les 10 min jusqu'à 06:26), liaison
CAT stable, 8 bulletins RTTY DDK9 archivés après 21:17, 3 boucles d'attente RYRY / CQ écartées.

# Version 2.21.2 (02/12/2026) — mode Bulletins automatique, postes Icom et Yaesu, aides non centrées sur l'IC-705

Demandes de F4NMK (02/12, 23:27).

**Mode « Bulletins seulement »** : le poste restait sur la dernière station écoutée et l'écran affichait
« écoute choisie par l'opérateur » alors que personne n'avait choisi (relu sur le PC de F4NMK : NAVTEX 518 kHz
gardé). La fréquence suit désormais le programme des bulletins, avec le même choix automatique qu'en mode
HYBRIDE. Libellés : « choix automatique » pour un bulletin du programme, « station choisie par l'opérateur »
seulement après un choix dans le tableau des stations ; journal : « Créneau NAVTEX en cours (choix automatique) ».

**Postes Icom** : l'adresse CI-V d'usine des Icom récents est essayée seule (IC-7300 94, IC-7610 98, IC-9700 A2,
IC-905 AC, IC-7100 88, IC-7851 8E, IC-7600 7A) : plus besoin de la saisir. Le modèle reconnu est nommé dans le
journal (« [IC-7300] QSY confirmé ») au lieu de « [IC-705] » pour tout Icom. La fréquence relue après un QSY est
comparée à la demande : un écart (poste en mode mémoire, verrouillé) est signalé au lieu d'être annoncé confirmé.
Un réglage de protocole enregistré par une version antérieure est repris.

**Postes Yaesu** : garde-fou en liste blanche — seules les commandes de réception utilisées partent vers le poste
(fréquence, mode, CAG, NR, notch, préampli, atténuateur, S-mètre, identifiant). VOX, break-in, écriture de menu
et, sur FT-817/857/897, écriture d'EEPROM sont refusés en plus de l'émission. FT-450D reconnu (ID 0244).

**Textes** : réglages, assistant Winlink, diagnostic VARA, messages du journal et à-propos parlent « du poste »
et non plus de l'IC-705 (exemples Icom et Yaesu donnés côte à côte). Aide « Postes compatibles et liaison
CAT / CI-V » réécrite (modèles, réglages par marque, ce que le programme règle, réception sans CAT, ce qui a été
essayé en réel ou sur simulateur) ; Démarrage et Winlink revus ; guide : autres Icom, liste blanche, réception
sans CAT ; README.

Essais : IC-7300 et IC-7610 simulés (adresse trouvée, QSY, USB-D, aucune commande d'émission), écart de
fréquence relue, liste blanche Yaesu. Seul l'IC-705 a été essayé sur un vrai poste.

Audit du traitement du signal et de l'ergonomie : rapport séparé (axes d'amélioration et feuille de route).

# Version 2.21.1 (02/12/2026) — façade retouchée, journal et téléscripteur côte à côte, interface au démarrage

Demandes de F4NMK (02/12, 20:29).

**Présentation radioamateur** :
* horloge plus grande (chiffres agrandis, bloc élargi) ;
* plaque d'indicatif gravée sous l'horloge, soulignée d'un filet ambré, locator à droite (« SWL » sans indicatif) ;
* logo cadré entre l'afficheur et l'horloge, exactement à la hauteur de l'afficheur ;
* S-mètre de l'afficheur plus compact sur grand écran (22 % de la largeur, 330 px au plus, au lieu de 33 % et
  480 px) ; la chute d'eau prend la place libérée.

**Présentation standard** : indicatif et locator dans un badge au-dessus de l'heure UTC, seulement s'ils sont saisis
(Réglages › Opérateur).

**Bandeau du bas** : journal et téléscripteur côte à côte, en deux colonnes (55 / 45), dans les deux présentations,
au lieu de deux onglets. Un autre panneau du menu Affichage peut s'y ajouter en onglet par glisser-déposer. La
disposition enregistrée par une version antérieure n'est pas reprise (seules la taille et la position de la
fenêtre le sont) : la nouvelle s'applique d'elle-même.

**Interface au démarrage** : menu Affichage › Interface au démarrage (Qt) ou Réglages › Interface au démarrage
(Tkinter). Le choix est rangé dans configuration/interface_demarrage.json et vaut pour launch.bat comme pour
launchQt.bat ; `--tk` / `--qt` force l'autre une fois ; sans PySide6, Tkinter s'ouvre. Sans choix enregistré,
chaque lanceur garde son interface comme avant.

**Bouton « ⏺ Auto » renommé « ⏺ WAV auto »** (commandes STATION / SHACK) avec une bulle claire : il enregistre le
son de chaque carte en WAV (environ 60 Mo par carte) pour rejouer ou re-décoder ; il ne change rien à la qualité
de l'image et reste désactivé par défaut pour ménager le disque.

**RTTY : porteuse d'attente non archivée** — relu sur le PC de F4NMK : à 17:14 et 17:15 UTC, deux « bulletins »
DDH7 (fiabilité affichée 72 %) ne contenaient que la boucle d'attente (RYRY, CQ DE DDK2 DDH7 DDK9, liste des
fréquences) et des parasites. Un texte n'est plus archivé automatiquement s'il ne contient ni ZCZC / NNNN, ni
tableau de prévision (heures « 03Z: », positions), ni au moins quatre mots du vocabulaire des bulletins (anglais
ou allemand). L'archivage manuel n'est pas filtré. Vérifié sur 31 fichiers reçus chez F4NMK (20/11, 28/11, 02/12) :
la boucle de 17:14 est écartée, les 30 autres (dont le bulletin de 18:22, en tableau seul) sont gardés.

# Version 2.21.0 (02/12/2026) — bandeaux pleine largeur, bouton et fenêtre « Bulletin météo » repensés

Demandes de F4NMK (02/12, 18:04).

**Présentation radioamateur** : sur grand écran, la chute d'eau passe dans l'afficheur, entre la station et le
S-mètre (la place était vide) ; sur un écran plus étroit, elle reste sous le spectre, dans le panneau de droite.

**Présentation standard** : bandeau en quatre blocs sur toute la largeur — FRÉQUENCE (chiffres de 20 à 38 pt
selon l'écran, réglages du poste en dessous), STATION et PROGRAMME, SIGNAL (nouveau S-mètre à barreaux
S1…S9 +20 +40 +60, fiabilité), HEURE UTC (même taille que la fréquence) avec la date.

**Bouton « 🌦 Bulletin météo »** dans la barre des deux présentations (« Bulletin WX » en radioamateur).

**Fenêtre Bulletin météo** (texte jugé trop dense) :
* en-tête : niveau du jour en couleur (vert, jaune, orange, rouge), heure de compilation, nombre de sources ;
* onglet **Lecture** : le texte mis en page — bandeau « En bref » coloré, fiches par zone (nom en gras, barre de
  couleur du niveau, jauges colorées par jour), intertitres, part lisible des bulletins colorée, légende des
  quatre niveaux ; rien n'est retiré ni inventé ;
* onglet **Texte à envoyer** : le texte simple, modifiable, que l'on enregistre, copie, envoie ou met au rapport
  (la lecture suit les modifications) ;
* **Envoyer par Winlink** : copie le texte et ouvre la fenêtre Winlink (nouveau message, Ctrl+V) ;
* réceptions avec de vraies cases à cocher, fiabilité colorée.

**Rédaction : avis lointains** — le bulletin DDK9 de 10:14 UTC (mer Égée, mer de Libye, « local warnings »)
faisait passer le niveau 3-6 h du secteur de Le Cannet à ORANGE alors que la prévision y donnait force 0 à 2 et
« pas de danger particulier » : deux niveaux contradictoires dans le même bulletin. Un avis de coup de vent ne
compte désormais que s'il nomme une zone dans le rayon (ou s'il s'agit d'un avis explicite sans zone) ; les
autres sont comptés à part (« 3 avis pour des zones hors de votre rayon, non repris »). Les phrases anglaises
mal traduites de ces avis (« sont BLOWING ») disparaissent du même coup.

# Version 2.20.3 (02/12/2026) — restauration réglée ligne par ligne (évanouissement en cours de carte)

F4NMK (14:37) : « la qualité de l'image reçue semble parfaite au départ, puis se dégrade, puis revient nette ».
Carte DDK6 de 13:25 UTC relue sur son PC : bruit σ = 3 jusqu'à la ligne 240, puis 10 à 19 (évanouissement de
DDK6) jusqu'à la relève par DDK3 à la ligne 371 (+19 dB). La dégradation vient du signal ; mais la restauration
réglait sa force sur le bruit MÉDIAN de toute la carte, dominé par les lignes propres :
* débruitage : force calculée par bande de 64 lignes (avant : une seule force pour la carte, trop faible pour la
  bande abîmée) ;
* « Contraste » : décision ligne par ligne (bruit lissé sur 25 lignes) au lieu d'une seule pour la carte —
  rendu doux sous σ = 4, complet au-dessus de σ = 6,5, fondu progressif entre les deux, sans couture.
Banc HF (bruit uniforme) inchangé : 0 dB 0,840 ; 10 dB 0,926 → 0,929 ; 30 dB 0,965 → 0,966 ; fading 0,792 → 0,790
(débruitage seul en fading : 0,588 → 0,609). Sur la carte de F4NMK, la bande abîmée est nettement plus lisible
avec « Contraste » actif (il était coupé dans ses réglages depuis 13:14).

# Version 2.20.2 (02/12/2026) — correctif : l'interface Qt 2.20 ne s'ouvrait pas sur Windows

Trace relevée chez F4NMK grâce au lanceur 2.20.1 (Python 3.13.13, PySide6 6.12.1) : « Fatal Python error:
Aborted » dans `load_ui_prefs`, sur le regroupement du téléscripteur avec le journal (`tabifyDockWidget`) fait
une seconde fois, après la reprise de la disposition enregistrée par la 2.19. Qt s'arrêtait net, sans message
Python. Correctif : les deux panneaux ne sont regroupés qu'une fois, à la construction de la fenêtre ; une
disposition enregistrée avant la 2.20 n'est plus reprise (la taille et la place de la fenêtre, si).

# Version 2.20.1 (02/12/2026) — diagnostic de démarrage de l'interface Qt

F4NMK (14:19) : la 2.20.0 ne s'ouvre pas, sans message d'erreur. Le journal s'arrête juste après le chargement de
l'espace de l'opérateur, à chaque lancement (13:15, 13:16, 13:17, 13:18 UTC). Le même démarrage, avec ses
réglages, sa disposition d'écran et son logo, s'ouvre normalement ici (Linux, PySide6 6.12.1) : la cause est
propre à son PC. Le lanceur garde maintenant la trace :
* erreur Python : écrite dans `<données>/configuration/demarrage/erreur_qt.txt`, et la fenêtre de commande
  reste ouverte jusqu'à Entrée ;
* plantage de Qt lui-même (aucun message Python) : pile d'appels et messages de Qt dans `plantage_qt.txt`, au
  même endroit, avec les versions de Python et de PySide6.

# Version 2.20.0 (02/12/2026) — chute d'eau et logo sur la façade, téléscripteur repensé, « Contraste » fidèle

Demandes de F4NMK (02/12, 13:39) après une matinée en 2.19.0.

**Vérifié sur son PC (journaux et fichiers du 02/12, lecture seule)** : 2.19.0 en service depuis 06:41 UTC sans
blocage de l'interface ; depuis minuit, 9 cartes DDH3, DDK3 et DDK6 reçues complètes et 8 bulletins RTTY
archivés (DDH7 à 05:14, DDK9 de 08:59 à 11:59) ; plafond du préampli appliqué (P.AMP 1 puis 0 sur DDK3 à S9+20).
NAVTEX 490 kHz : rien reçu, station mise en sommeil après 4 créneaux. La règle des bulletins de nuit (2.19.0)
n'a pas encore tourné de nuit.

**« Traits fins » dénaturait l'image — remplacé par « Contraste », doux sur une carte bien reçue**
* Testé sur la carte DDK6 en cours de réception chez F4NMK (SNR 27 dB, bruit σ = 3,0) : l'option (fond papier,
  accentuation, courbe de tons, nettoyage du fond) amincissait et pointillait les isobares, empâtait les
  chiffres et hachait le quadrillage. Sur le banc HF à 30 dB elle ne gagnait rien (0,965 contre 0,971 sans).
* Désormais, sous un bruit σ = 5 (signal propre) : fond seulement blanchi, sans accentuation ni nettoyage
  (banc 30 dB : 0,967). Au-dessus (signal bruité), la chaîne complète reste appliquée : elle y est nettement
  meilleure (10 dB : 0,926 contre 0,907 ; 0 dB : 0,840 contre 0,716). Hystérésis pour que l'aperçu en direct ne
  change pas de rendu d'une bande à l'autre.
* Bouton renommé « Contraste » (Réglages › Image : « Fond blanchi et contraste »), le nom « traits fins » ne
  correspondait pas à ce que fait l'option.

**Présentation radioamateur**
* **Chute d'eau (waterfall)** sous le spectre audio : 0-3 000 Hz, environ 5 lignes par seconde, palette noir →
  bleu → ambre → blanc, repères du mode (WEFAX 1500 / 1900 / blanc ; RTTY S / M).
* **Logo** à côté de l'horloge (Réglages › Opérateur › Logo de la façade radioamateur) : Automatique = logo
  personnel s'il est chargé, sinon ADRASEC pour un membre, sinon aucun ; ou Logo personnel / ADRASEC / Aucun.
  Le logo de l'ADRASEC se charge depuis son fichier (« Charger le logo ADRASEC… », copié dans le profil) ; le
  logiciel ne le fournit pas. Sans fichier, une plaque sérigraphiée « ADRASEC » le remplace.

**Interface**
* Boutons de zoom (🔍− 🔍+ ⤢) dans la barre de boutons : la ligne au-dessus de la carte disparaît, la carte
  gagne sa hauteur. Le bandeau de consultation n'occupe de place que pendant une consultation.
* **Téléscripteur de la fenêtre principale** : en onglet à côté du journal, en bas, sur toute la largeur (à
  droite, il coupait les lignes tous les 11 caractères). En-tête : voyant (décodage / porteuse FSK / attente /
  veille), émetteur, protocole, caractères, fiabilité, Mark / Space ; commandes Fenêtre complète, Archiver,
  Effacer. Texte en police machine : ZCZC / NNNN en ambre, avis de coup de vent et de tempête en rouge, RYRY et
  CQ grisés ; vert phosphore en présentation radioamateur. Il passe devant au début d'un bulletin.
* **Fenêtre Téléscripteur** repensée : bande d'état sobre (voyant coloré au lieu d'un fond plein), émetteur et
  commandes sur une ligne, programme en gris, commandes du texte au-dessus du texte (boutons courts avec bulle),
  texte reçu en police machine colorée à gauche, lecture en français à droite, mesures techniques en bas.

# Version 2.19.0 (02/12/2026) — présentation radioamateur, écrans de toutes tailles, bulletins RTTY de nuit

Demande de F4NMK (01/12, 23:42) : vérifier la 2.18.0 en service, rendre la présentation radioamateur plus
« radioamateur », interface professionnelle et lisible quelle que soit la taille de l'écran, aides à jour.

**Constaté sur la 2.18.0 en service (journaux du 01/12, lecture seule)**
* Cartes : DDH3 reçues complètes à 19:15, 21:16, 21:47 et 22:11 UTC ; plafond du préampli appliqué
  (P.AMP 0 à S9+21 sur 3855 kHz).
* **P.AMP automatique mis en pause à tort** : après chaque contrôle des fréquences (20:31, 20:46, 21:25, 21:55),
  « P.AMP 1 choisi par l'opérateur : automatisme en pause 15 min ». C'était le profil de scan (mesures en
  P.AMP 1), pas l'opérateur. Corrigé : un réglage posé par l'application ne compte plus comme un choix manuel.
* **Bulletins RTTY de la soirée ignorés** (21:30, 21:55, 22:15) : la veille avait mesuré DDK2, DDH7 et DDK9 à
  5-7 % (quelques secondes par fréquence). Un bulletin n'est plus ignoré que si une carte commence dans les
  6 min ; sinon le poste l'écoute quand même, sur la fréquence la plus basse la nuit (17-07 UTC), la plus haute
  le jour. Une carte qui commence l'interrompt toujours (cartes prioritaires). Non vérifié en réception réelle.

**Présentation « radioamateur » : façade de transceiver** (Affichage › Présentation)
* Afficheur LCD ambré dessiné à segments (fantômes visibles comme sur un vrai afficheur) : QRG en MHz
  (`3.855.00`), ambre pâle sans liaison CAT.
* Annonciateurs : service, mode, filtre, AGC, P.AMP, ATT, CAT, gain RF ; voyants RX (vert) et TX (toujours
  éteint : le logiciel n'émet jamais).
* S-mètre à barreaux gradué S1…S9 +20 +40 +60 ; station, bande, VFO, QTH (locator), copie.
* Horloge en heure Z à segments, indicatif de l'opérateur (« SWL » s'il n'est pas renseigné), locator.
* Thème « châssis » de toute la fenêtre : touches caoutchouc, voyant vert sur une touche enclenchée, onglets,
  menus, tableaux et bulles assortis ; spectre ambré, bargraphes à barreaux de LED.
* Tout est dessiné à la taille du bandeau : rien à installer, lisible du portable au grand écran.

**Écrans de toutes tailles**
* Aucune boîte de dialogue ne dépasse l'écran (zone utile, barre des tâches exclue) ; les listes déroulantes aux
  libellés très longs ne fixent plus la largeur des fenêtres (téléscripteur : 1 412 → 1 228 px sur un écran de
  1 280 px).
* Barre de boutons abrégée quand la fenêtre est étroite (icône ou mot court ; bulle = libellé complet) ; bandeau
  standard compact (chiffres 20 pt, nom de station en bulle) sous 1 180 px. Largeur minimale de la fenêtre :
  1 229 → 1 009 px.
* Boutons du téléscripteur qui passent à la ligne ; assistant Winlink dans une zone à défilement (écran de
  720 px de haut).
* Longs messages (indices de qualité…) dans une fenêtre à défilement ; le journal n'en garde que la première
  ligne.
* Aide : paragraphes et listes à puces, texte renvoyé à la ligne ; guide illustré sans débordement sur mobile.

**Ergonomie**
* Téléscripteur fermé au démarrage (il s'ouvre au début d'un bulletin) ; copie du mode inactif grisée
  (Copie RTTY pendant une carte, Copie WEFAX pendant un bulletin).
* Indicatif et position (locator) relus en continu ; libellé du filtre FI sans nom de poste (universel).

**Aide et guide** : rubriques Interface (version Qt), Image et zoom, Puces d'automatismes, Préampli (plafond par
bande, scans), Stations texte (bulletins de nuit) mises à jour ; nouvelles rubriques Présentation
radioamateur, Commandes rapides, Qualité de l'image, Relève par une fréquence sœur. Guide : écran Qt et
présentation radioamateur (FR / EN), capture d'écran.

# Version 2.18.0 (01/12/2026) — interface Qt repensée ; qualité de l'image et préampli sur les bandes basses

Demandes de F4NMK (01/12 au soir).

**Interface Qt**
* Menu **Affichage** : Journal et Téléscripteur se remettent d'un clic après fermeture ; panneau de droite (F8) ;
  zoom sur la carte (Ctrl + / Ctrl − / Ctrl 0) ; tableau de bord replié (F9) ; plein écran (F11) ; disposition
  par défaut.
* **Zoom et déplacement sur la carte** : molette (zoom autour du pointeur), glisser pour se déplacer,
  double-clic pour revoir la carte entière ; boutons 🔍− 🔍+ ⤢ au-dessus de la carte.
* **Puces AUTO P.AMP/ATT, AUTO GAIN RF, ANTI-QRM, NETTETÉ** sous les bargraphes.
* **Programme dans le bandeau du poste** : ce qui est en cours et ce qui vient (cartes et bulletins) ; la place
  gagnée va à la carte.
* **Panneau de commandes rapides** sous les puces : poste (P.AMP 0/1/2, ATT, filtre FI, stations), image
  (restaurée / brute, lissage, traits fins, rotation, recalage, correction), station (mode de réception,
  Internet, enregistrement automatique, mise en veille, réglages). L'état affiché suit les automatismes.
* **Présentation « radioamateur »** (Affichage › Présentation) : QRG, bande (80 m, 40 m…), QTH en locator
  Maidenhead, S-mètre, copie WEFAX / RTTY, TRX / SHACK. La présentation standard reste celle par défaut.
* Disposition, panneaux et présentation retrouvés au démarrage (`configuration/interface_qt.json`, dans le
  dossier portable).

**Qualité de l'image**
* **Qualité WEFAX affichée** : la netteté de l'image compte maintenant pour 60 % (bruit mesuré sur les
  dernières lignes décodées). Le 01/12 à 19:06, « 81 % [A] » était affiché sur DDH3 (S9+22 dB) pour une carte
  mitraillée de bruit : le SNR de bande mesure la porteuse, pas la netteté des traits.
* **Préampli plafonné sous 10 MHz** : P.AMP 1 au plus, P.AMP 0 au-dessus de S9+20. Sur 80 et 40 m le bruit de
  bande dépasse de loin celui du récepteur : le préampli n'ajoute que de l'intermodulation (radiodiffusion 75 m
  voisine de DDH3 la nuit). À 19:00, le P.AMP automatique était passé en P.AMP 2 sur DDH3 à S9+22 dB.
* **Traits faibles gardés** : une isobare reçue avec du bruit sort en gris, sans cœur noir, et le nettoyage du
  fond l'effaçait (carte DDH3 de 19:04, isobares 1015-1020). Un trait long et fin est maintenant gardé ; le grain
  isolé reste effacé. Banc HF inchangé ou meilleur (0 dB : 0,836 → 0,840).

# Version 2.17.2 (01/12/2026) — relève par une fréquence sœur en cours de carte (DWD)

Accord de F4NMK (« je te laisse la main ») après l'audit du 01/12 : à 18:00, DDK3 (+22 dB à 17:45) s'est
effondré au crépuscule (SNR à 0 dB pendant 5 min, carte perdue) alors que DDH3 recevait la même carte à +21 dB.

* Pendant une carte DWD, si la réception reste mauvaise 60 s (SNR médian < 3 dB), le poste essaie une
  fréquence sœur (DDH3 la nuit, DDK6 le jour, ou la mieux mesurée depuis moins d'une heure) **sans couper la
  carte** : l'audio continue d'arriver, la cadence des lignes est conservée (même émetteur, même instant).
  Après 8 s de mesure, il reste sur la sœur si elle est meilleure d'au moins 6 dB et au-dessus de 8 dB, sinon
  il revient. Deux essais au plus par carte, 4 min entre deux essais. Rien n'est tenté contre un choix de
  l'opérateur, en mode manuel, pendant un scan, une relecture ou une session Winlink.
* Seulement pour le DWD (diffusion simultanée vérifiée dans les journaux). Essai sur simulateur et dans
  l'autotest : le comportement sur un vrai effondrement reste à observer chez F4NMK.

# Version 2.17.1 (01/12/2026) — audit de la version Qt en service chez F4NMK

Audit demandé par F4NMK (« fais un audit sur l'application qui tourne sur mon PC, teste tous les menus et
options »). Version Qt 2.17.0 lancée à 18:20 UTC ; journaux lus et menus ouverts un par un, sans changer de
fréquence ni toucher au poste (seule la netteté a été basculée puis remise sur AUTO).

* **Début de carte** : une salve START aperçue sur une seule ligne (fading) puis, quelques secondes plus tard,
  la structure de la carte suffit maintenant à dire que le début de la carte a été reçu. Le 01/12 à 18:00
  sur DDK3, la carte prise dès son phasage était rangée « prise en cours de route, haut de carte manquant ».
* **Historique** : cartes triées par heure de réception (lue dans le nom du fichier) ; une carte de 05:44
  apparaissait entre celles de 18:06 et 17:24.
* **Programme affiché** : une carte d'une autre station n'est plus annoncée avec la fréquence écoutée
  (« Northwood — Analyse de surface … · DDH3 3.855 MHz » laissait croire que Northwood émettait sur 3855 kHz).
* **Version Qt** : « Consultation : … » ne reste plus affiché après le retour au direct ; colonnes des
  tableaux (Météo & bulletin, Winlink, stations, historique, bulletins reçus) à la largeur de leur contenu
  (heures, fréquences et types tronqués) ; colonne des bulletins reçus élargie.

# Version 2.17.0 (01/12/2026) — interface Qt complète : toutes les fenêtres et tous les menus

Demande de F4NMK : « poursuis le déploiement de Qt en profondeur afin que je puisse rapidement passer sous Qt et
vérifier que l'ensemble des fonctions fonctionne ».

* **Menus Qt** identiques à la version Tkinter : Réception (démarrage auto, reprise en milieu de carte, scan,
  stations, qualité par heure, mode de réception, enregistrement audio), Cartes (direct, dernière carte,
  historique, ouvrir une image, export PNG, carte Internet, recalage, correction à la main, rotation, image
  brute, tableau de bord replié F9, plein écran F11), Bulletins (téléscripteur, Météo & bulletin, rapport en un
  clic, sources officielles), Winlink, Réglages (Radio, Image, Opérateur & observations, Plan de réception,
  nouveau scan, mise en veille, accès Internet, diagnostics, journal, archives), Aide (F1, guide, à propos).
* **Fenêtres Qt** : Réglages en 4 onglets (poste et audio, crans RF, automatismes, netteté, restauration,
  copie Winlink, indicatif, ADRASEC, logo, observations locales, plan de réception et stations texte) ;
  stations et choix de fréquence (accorder, mesurer, rendre la main, scans) ; téléscripteur avec bulletins
  reçus par jour, recherche, lecture en français ; Météo & bulletin (réceptions à cocher, bulletin compilé,
  copier, enregistrer, statistiques) ; assistant Winlink (passerelles, connexion, fin de session, demande
  GRIB Saildocs, installation, GRIB reçus, bandeau de session) ; sources officielles ; géométrie ; aide ;
  diagnostics. Restent propres à la version Tkinter : le pointage à la souris sur la carte (marge, repère
  06/83, zone d'analyse, repérage) et les annotations.
* **Correction (version Qt)** : le texte RTTY / NAVTEX reçu était affiché sans être archivé (le tampon et
  l'archivage par bulletin vivaient dans la fenêtre Tkinter). Ils sont dans l'arbitre
  (`receive_rtty_text`), commun aux deux interfaces.
* **Logique commune** (sans interface, vérifiée par `outils/verifier_decoupage.py`, 83 fichiers) :
  `app/station_actions.py` (tableau des stations, choix et mesure, mode et plan de réception, export, carte
  Internet, géométrie, diagnostics), `app/bulletin_compose.py` (bulletin compilé, statistiques),
  `app/winlink_link.py` (configuration, passerelles, session, GRIB). La version Tkinter les utilise aussi.
* Essai hors écran (`outils/essai_qt.py`, repris par l'autotest) : 16 groupes de fonctions essayés, dont un
  bulletin reçu par morceaux et archivé à son NNNN. Essai sans poste ni Internet : la connexion au poste réel,
  la carte Internet et Winlink restent à vérifier chez F4NMK.

# Version 2.16.3 (01/12/2026) — cartes exécrables : la station la plus forte, pas la première venue

Demande de F4NMK (« vérifies la qualité des images reçues et vois pourquoi elles sont exécrables »).
Journaux du 01/12 lus sans rien modifier : la cause est le choix de la fréquence, pas le traitement d'image.

* **Fréquences sœurs DWD** : DDH3, DDK3 et DDK6 diffusent le même programme au même moment (vérifié dans les
  journaux du 01/12 : DDH3 et DDK3 reconnues ensemble à 07:08 et 16:45, DDK3 et DDK6 à 10:45 et 11:16). Le
  scan garde désormais la sœur nettement plus forte (≥ 8 dB) quand aucune carte n'est encore reconnue.
  À 17:03, DDK3 (S9+, +25 dB) avait été écarté au profit de DDH3 (+13 dB, carte de 16:43 tachée).
  Pour Northwood et Athènes, faute de vérification équivalente, rien ne change.
* **Porteuse blanche** : une raie fixe et nette sur le blanc de la station (1900 Hz + demi-shift, 2325 Hz
  pour le DWD), émise entre deux cartes, compte maintenant comme « porteuse de la station » (rang 1) et non
  plus comme « rien ».
* **Contrôle des autres fréquences** (« aucune carte depuis 8 min ») : s'il ne trouve rien, le poste revient
  sur la fréquence de départ. À 17:11, le contrôle de Northwood parti de DDH3 avait laissé le poste sur GYA3
  (fréquence par défaut de la famille), faible ce soir-là : carte de 17:12 à SNR 0 à 8 dB.
* Traitement d'image vérifié au banc HF simulé (corrélation carte restaurée / émise, 2 tirages) : 0 dB
  0,35 → 0,84 ; 3 dB 0,54 → 0,91 ; 6 dB 0,70 → 0,94. La restauration améliore nettement les cartes faibles :
  elle n'est pas en cause et reste inchangée. Mesures sur simulateur uniquement.

# Version 2.16.2 (01/12/2026) — interface Qt : historique et consultation des cartes

* **Historique** (bouton « 🗂 Historique ») : cartes du jour UTC, la plus récente d'abord, avec heure, station,
  nombre de lignes, fin de carte (STOP, perte de signal…) et état (complète / partielle) lus dans la fiche
  de chaque carte ; double-clic pour l'afficher.
* **Consultation** : carte archivée affichée en couleurs (avec son cartouche), bandeau orange « Consultation »,
  bouton « 📡 Retour au direct » ; « 🗺 Dernière carte » affiche la dernière carte complète reçue. Comme
  dans la version Tkinter, une nouvelle carte qui commence, ou 90 s sans action pendant une réception,
  ramènent automatiquement à la vue en direct.
* Socle commun : `app/archive_access.py` (liste des cartes, chargement d'une carte, règle de retour au
  direct), utilisé aussi par la version Tkinter. Bouton « ⟳ Auto » raccourci (barre de boutons moins large).

# Version 2.16.1 (01/12/2026) — interface Qt : bargraphes de télémétrie et spectre BF

* **Bargraphes** (demande de F4NMK, « il manque mes bargraphes ») : colonne de droite de la fenêtre Qt avec
  le spectre BF (repères 1500 / 1900 / blanc en WEFAX, S / M en RTTY) et les 5 barres de télémétrie (RF brut,
  bande / réf., pic / réf., qualité WEFAX, qualité RTTY), rafraîchies par la boucle de réception. Les valeurs
  sont calculées par le socle commun (`quality_rows()`, `spectrum_state()`), identiques à la version Tkinter.
* Pastille d'état : « RX LIGNE n » de la carte précédente remplacée par « ARMÉ 120 RPM » sur la feuille neuve.

Contrôle de la version Qt chez F4NMK (2.16.0, lancée à 16:45 UTC, journaux lus sans rien modifier) : CAT
COM14 vérifié, entrée audio USB Audio CODEC, scan complet bande par bande, DDK3 retenu (structure WEFAX),
carte prise en cours de route rangée dans `partielles` (132 lignes, STOP confirmé), P.AMP automatique
(essai P.AMP 0 sur signal fort), aucun blocage de l'interface, aucune erreur.

# Version 2.16.0 (01/12/2026) — première interface Qt (PySide6), sur le même moteur

Demande de F4NMK : passer à Qt, en gardant une application universelle (PySide6, licence LGPL : diffusion
libre). La version Tkinter reste la version complète et celle de tous les jours ; rien n'y change à l'écran.

* **Interface Qt (aperçu)** : `python station_wefax_pro_qt.py` (une fois : `python -m pip install PySide6`).
  Bandeau du poste (fréquence, station, crans, grande heure UTC, S-mètre, fiabilité, puces AUTO P.AMP/ATT,
  AUTO GAIN RF, ANTI-QRM, NETTETÉ cliquables), carte en cours, programme, journal, téléscripteur
  RTTY / NAVTEX, boutons Connexion + scan, Réception WEFAX, REC, Rejouer un WAV, Dossier des cartes. Mêmes
  réglages, mêmes archives, même moteur que la version Tkinter. Ne pas lancer les deux en même temps.
  Pas encore portés : réglages, historique, bulletins, archives, outils d'image, aide (INTERFACE.md § 3).
* **Socle commun sans interface** (utilisé par les deux versions) : `app/station_core.py` (état du moteur,
  journal, file d'événements, entretien toutes les 15 s, chien de garde du poste, sauvegarde de sécurité,
  enregistreur de gel, netteté / filtre anti-QRM / copie Winlink, programmes, puces du bandeau, arrêt
  propre, démarrage de toutes les boucles avec les mêmes délais), `app/chart_stamp.py` (cartouche des
  cartes, zone d'analyse, profil ADRASEC), `app/audio_recording.py` (enregistrement WAV et relecture) ;
  préférences et espace de l'opérateur (`app/operator_profile.py`) sans aucun widget.
* **Contrôle** : `outils/verifier_decoupage.py` couvre maintenant 79 fichiers de logique (0 écart) ;
  `outils/essai_qt.py` (repris par l'autotest) lance la station Qt hors écran sans jamais charger Tkinter,
  vérifie les 61 services, les puces et la fermeture, puis rejoue une émission WEFAX à travers un canal HF
  simulé : START, phasage, STOP, carte de 238 lignes enregistrée, corrélation 0,97 avec l'originale.
* **Correctifs trouvés par l'essai Qt (valables aussi pour la version Tkinter)** : pendant la relecture d'un
  WAV, poste absent, la reconnexion CAT automatique (toutes les 15 s) suspendait la réception et jetait des
  morceaux de l'enregistrement, dont le START : plus de tentative CAT pendant une relecture, et l'audio
  rejoué n'est plus jeté pendant une connexion. Un clic sur les puces AUTO GAIN RF et NETTETÉ enregistrait
  les préférences deux fois.

Vérifié sur simulateur et hors écran seulement ; pas encore essayé avec le poste.

# Version 2.15.14 (01/12/2026) — logique entièrement séparée de l'interface (étape 6, préparation Qt)

Comportement identique : aucune règle de réception, de scan ou d'automatisme ne change, rien de visible ne
bouge. Demande de F4NMK : finaliser l'application avant de passer à Qt (ou toute autre interface).

* **Liaison radio, scan, veille spectrale, boucle de réception** (`app/radio_link.py`, `scanner.py`,
  `spectral_watch.py`, `reception.py`) : plus aucun widget, plus de `root.after`, plus de boîte de
  dialogue. Minuteries, questions à l'opérateur, réglages saisis et affichage passent par des services
  publics de l'application (59, listés dans INTERFACE.md).
* **Affichage Tkinter regroupé** dans `app/station_view.py` (état du poste, boutons des options, boutons
  « Réception WEFAX », table des stations, compteur de lignes, étapes APT…). Une interface Qt fournit les
  mêmes méthodes sur ses widgets ; les mixins de logique sont repris tels quels.
* **Arbitre et planificateur** : plus d'accès aux widgets (formulaire d'observations, bulletin rédigé,
  boutons de réception, fenêtre Bulletins) ; la fenêtre « Programmes : sources officielles » sort du
  planificateur vers `ui/sources_window.py`.
* **Dossier portable** (`storage/portable.py`) : plus de boîte de dialogue dans le stockage ; la question
  à l'opérateur est fournie par l'interface.
* **Options sans Tkinter** : `core/options.Option` (get / set / observateurs) pour les réglages lus par la
  logique (notch FFT, tenseur, binarisation, blanker, décalage USB, zone, copie Winlink).
* **Garde-fou permanent** : `outils/verifier_decoupage.py`, repris par l'autotest, contrôle 75 fichiers de
  logique (aucun import Tkinter, aucun widget, aucun `after()`, aucune méthode interne de l'interface) et
  vérifie que chaque service appelé existe et figure dans INTERFACE.md. Index des méthodes de MODULES.md
  régénéré d'après le code.

Reste pour l'étape 7 (Qt) : une fenêtre Qt qui fournit ces services, puis les fenêtres secondaires
(réglages, historique, bulletins, aide, archives, outils d'image), qui sont de l'affichage pur.

# Version 2.15.13 (01/12/2026) — cartes faibles prises pour du bruit (audit de la nuit du 30/11)

Audit de la nuit du 30/11 au 01/12 (2.15.12 depuis 18:50 UTC, journaux de F4NMK lus sans rien modifier) :
aucune erreur, aucun blocage de l'interface (signe de vie toutes les 10 min jusqu'à 06:43). Contrôles
espacés à 32 min après 1 h sans carte, comme prévu ; ordre de scan par bande appliqué (SCAN_ORDER).

* **Correctif — cartes faibles closes comme du bruit** : trois fois dans la soirée (DDH3 18:53, DDK3 21:34
  et 21:38), une vraie carte en fading (corrélation entre lignes 0,25 à 0,27) a été close par la règle
  « feuille de bruit » de 2.15.11, puis rouverte 10 s plus tard par la détection de structure. La carte
  WWXX48 de 21:36 a ainsi perdu son haut (≈ 270 lignes), celle de 18:47 ≈ 670 lignes. Une carte faible a
  des passages lisibles (8 lignes de suite à corrélation ≥ 0,5, le critère qui ouvre une feuille) ; un
  bruit stationnaire n'en a pas. La feuille n'est plus close tant qu'il y a au moins 6 passages lisibles
  dans les 2 dernières minutes. Banc : carte de référence en fading (médiane 0,25) jamais close (l'ancienne
  règle la fermait à L.576) ; bruit + ronflement toujours clos en 2 min.
* **Programme observé** : la nuit, GYA était noté « muet avec un bon signal » sur un simple pic du spectre,
  alors que le contrôle de la famille, quelques minutes plus tôt, ne trouvait aucune modulation WEFAX sur
  ses quatre fréquences. Pendant 40 min après un tel contrôle, le spectre seul ne compte plus comme bon
  signal : pas de créneau noté « muet » (puis « à vérifier ») à tort.

Constats sans défaut logiciel : pas d'émission DWD de 22:12 à 04:30 (programme), Northwood sans aucune
modulation WEFAX toute la nuit sur 2618,5 / 4610 / 8040 / 11086,5 kHz ; reprise DWD à 04:28 (DDH3), carte
de 05:25 reçue complète (START et STOP confirmés, 2 281 lignes comme la veille : produit en plusieurs
  panneaux), malgré un fading marqué (P.AMP auto : essais vérifiés, retour au cran de base). Bulletins RTTY de nuit faibles (DDH7 22:14
à 31 % [D], 22:29 à 67 % [B]), NAVTEX 490 / 518 kHz sans FSK reconnue. Puces du bandeau essayées à 18:50
(NETTETÉ) : fonctionnement normal.

# Version 2.15.12 (30/11/2026) — puces du bandeau cliquables, aperçu calculé en arrière-plan

* **Puces cliquables** (demande de F4NMK) : sous la fréquence, AUTO P.AMP/ATT, AUTO GAIN RF et ANTI-QRM se
  basculent d'un clic (contour cyan = actif, gris = coupé), le choix est enregistré. Nouvelle puce
  **NETTETÉ** : AUTO → DÉTAIL → ROBUSTE à chaque clic. Seuls les automatismes d'usage courant y figurent ;
  les réglages rares (notch FFT, tenseur, binarisation, pente…) restent dans les menus pour ne pas
  surcharger le bandeau. Sur un écran étroit, les libellés s'abrègent (P.AMP/ATT, GAIN RF, QRM, NET.) au
  lieu de faire disparaître la dernière puce (constaté au banc à 1 180 px de large).
* **Aperçu restauré en direct calculé hors du fil de l'interface** (`core/background.LatestJob`) : les
  0,1 s de calcul toutes les 25 lignes ne figent plus l'affichage. Le résultat n'est recopié que si la
  feuille n'a pas été remise à neuf, recadrée ou recalée entre-temps ; une erreur du calcul est journalisée
  comme les autres erreurs de la boucle. Pas de changement sur la carte archivée (sa restauration complète
  reste faite en fin de carte, comme avant).
* **Aide et guide** : nouvelle rubrique « Puces d'automatismes (cliquables) » ; mises à jour des rubriques
  S-mètre / P.AMP (mesure encadrée, essai du cran inférieur), scan (une bande après l'autre, choix par
  l'historique, contrôles espacés à 32 min), archives (dossiers `partielles`, `details`, `winlink`), début
  et fin de carte (START / STOP lus sur l'image, rejet du ronflement, fins sans STOP). Capture du bandeau
  refaite (heure UTC agrandie, 4 puces).
* Correctif : deux retours à la ligne mal encodés dans l'aide (rubriques scan et début / fin de carte)
  empêchaient le chargement du module d'aide ; repérés par l'autotest avant publication.

Audit de l'après-midi du 30/11 (2.15.11 depuis 14:14 UTC, journaux lus sans rien modifier) : chaque START
et STOP confirmé par le démodulateur, aucune carte fantôme, bulletins RTTY reçus à 95–98 % [A] (14:15,
15:56, 16:09), ordre de scan par bande appliqué, aucun blocage.

# Version 2.15.11 (30/11/2026) — ronflement secteur : faux START et cartes fantômes

Audit de la matinée du 30/11 (2.15.9, journaux de F4NMK lus sans rien modifier) : aucune erreur, aucun
blocage de l'interface. Mais deux défauts graves, dus au même phénomène :

* Rayures verticales à 50, 100, 150… Hz (harmoniques du secteur 50 Hz : 25, 50, 75… périodes par ligne)
  présentes dans l'image de 08:30 à 12:30, mesurées sur l'image en cours de 12:30 (raie à 100 Hz
  dominante). La raie à 300 Hz (150 périodes par ligne) est exactement celle de la salve START.
* Faux START lus sur l'image : de 08:33 à 09:38 (DDK3), une coupure toutes les 300 lignes, 19 morceaux
  rangés dans « partielles » et 3 cartes amputées. Une salve doit désormais (1) aller du noir au blanc
  (amplitude ≥ 40 sur 0–255 ; 162 pour une salve parfaite) et (2) ne pas être déjà présente 12 lignes plus
  tôt (une salve dure 5 s, un ronflement dure). Même règle pour le STOP. Banc : ronflement permanent → au
  plus une fausse salve à son apparition, au lieu d'une toutes les 2 min 30 ; vraie salve toujours vue.
* Cartes fantômes : à 11:47 (DDK6), après un faux START, 2 250 lignes de fond blanc et de bruit ont été
  archivées comme carte, puis 1 600 lignes de bruit rayé étaient en cours à 12:30. Le bruit restait
  « au-dessus du squelch » et ses rayures trompaient la fin de carte par structure. Pendant ce temps la
  « carte en cours, jamais interrompue » bloquait l'automatisme : aucun bulletin RTTY / NAVTEX pris, aucun
  contrôle de fréquence. Nouveau `core/wefax_receiver.NoiseSheetDetector` : corrélation entre lignes
  (8 lignes, zones blanches neutres) ; vraie carte DDH3 du 30/11 : 0,41 à 0,78 ; bruit rayé : 0,17 à 0,25.
  Sous 0,30 pendant 2 min (4 min pour une carte commencée par un START) : carte close, bruit retiré,
  rien d'archivé s'il ne reste pas 200 lignes de carte.

Bulletins RTTY / NAVTEX : de jour ils ont été pris entre les cartes quand le créneau le permettait (10:18
DDH7, 11:24 DDK9 fiabilité 93 %), les cartes restant prioritaires. La nuit du 29 au 30, les trois fréquences
DWD RTTY mesuraient « silence » (marque / espace +1 à +7 dB) à chaque bulletin, sauf DDH7 à 82 % une fois
à 00:57 : bulletins ignorés faute de signal, pas de défaut logiciel identifié.

# Version 2.15.10 (30/11/2026) — séparation logique / interface terminée pour la réception

Comportement identique (aucune règle de réception ne change).

* Fins de carte sans STOP (porteuse non modulée 2 min, signal perdu, hauteur maximale, structure d'image
  perdue) : règles dans `core/wefax_receiver.end_by_*`, qui rendent un événement `END` ; l'interface
  l'exécute comme les autres événements. Toutes les règles de réception sont maintenant dans le noyau.
* L'automatisme (`hybrid/arbiter.py`) n'appelle plus que des services publics de l'interface :
  `finish_current_chart`, `clear_sheet`, `continue_scan`, `check_audio_passband`, `sync_radio_view`,
  `refresh_propagation_views`, en plus de `call_later` / `notify_warning` (2.15.8). L'autotest vérifie qu'il
  n'utilise ni Tkinter ni méthode interne de réception.
* `INTERFACE.md` mis à jour : événements (dont `END`), services à fournir, ce qu'une nouvelle interface doit
  reprendre (boucle d'enchaînement, exécuteur d'événements, calculs lourds à confier à un fil de calcul).

# Version 2.15.9 (30/11/2026) — corrections après la nuit du 29 au 30/11 (2.15.7)

Bilan de la nuit (journaux de F4NMK, lus sans rien modifier) : aucune erreur, aucun blocage de
l'interface ; scan de démarrage dans l'ordre des bandes (WEFAX et RTTY ensemble) ; STOP et START lus sur
l'image utilisés 4 fois ; P.AMP : mesures encadrées correctes (P.AMP 0 gardé ou refusé selon la mesure).
Quatre défauts corrigés :

* Contrôle de fréquences sans aucune émission (porteuse coupée entre deux cartes) : la fréquence gardée
  était celle dont le bruit mesurait le plus haut. Le 29/11 à 21:55 et le 30/11 à 04:28 le poste est parti
  sur DDK3 (7 880 kHz) en pleine nuit ; les analyses de 22:00 et 04:30, émises sur DDH3, ont été manquées.
  Désormais : fréquence de la dernière carte reçue (moins de 1 h 30), sinon historique des cartes / règle
  jour-nuit. Journal : « SCAN_QUIET … retenu (…) ».
* Carte des glaces DWD de 21:15 coupée à la hauteur maximale (2 400 lignes) avant sa fin : hauteur portée
  à 2 800 lignes (23 min 20 s).
* START lu sur l'image puis confirmé une seconde après par le démodulateur : deux « nouvelle feuille » pour
  une seule salve (1 à 2 lignes perdues). La salve n'est plus traitée deux fois.
* Nuit sans réception de Northwood (15 contrôles de 4 fréquences de 22:11 à 04:09, aucune émission
  reconnue) : après plus d'une heure sans aucune carte, les contrôles passent de 16 à 32 min, pour ménager
  le poste. Le retour vers DWD pour ses cartes programmées n'est pas concerné.

# Version 2.15.8 (29/11/2026) — séquence APT en événements, contrat d'interface

Préparation du passage à Qt (ou à toute autre interface). Comportement identique : aucune règle de
réception ne change dans cette version.

* `core/wefax_receiver.ChartProtocol` : pour chaque ligne démodulée, la séquence START → phasage → STOP
  (et les salves START / STOP lues sur l'image) est rendue sous forme d'événements (`START`, `PHASE_SPLIT`,
  `PHASE_HEADER`, `STOP_UNFOLLOWED`, `STOP`, `IMAGE_STOP`, `IMAGE_START`, `WAIT_START`). L'interface ne
  fait plus qu'exécuter ces événements (`_apply_protocol_event`). Testé sans écran.
* L'arbitre (`hybrid/arbiter.py`) n'importe plus Tkinter : minuteries et avertissements passent par
  `call_later`, `cancel_call` et `notify_warning`, fournis par l'interface.
* `INTERFACE.md` : ce qui est déjà dans le noyau, les événements et leur exécution, les services que toute
  interface doit fournir, ce qui reste à séparer.
* Autotest : le test de bascule RTTY ne dépend plus de l'heure à laquelle il est lancé (une carte due à
  l'heure réelle ramenait parfois le poste sur DDH3).

# Version 2.15.7 (29/11/2026) — cartes tronquées, START hachuré, erreurs des boucles

## Cartes prises en cours de route rangées parmi les cartes complètes
* Constaté (journaux du 29/11) : la carte GYA3 de 17:11 (1 160 lignes, sans START) est rangée dans
  « cartes » alors que son haut manque. Le décodage avait été repris à 17:01:25 et le tracé a commencé
  8 s plus tard, au milieu de la carte. La règle ne regardait que la longueur (92 % de 1 250 lignes =
  1 150) : une carte Northwood (≈ 1 300 lignes) prise 1 min 30 après son début passait.
* Nouveau : le logiciel note depuis quand il écoute la fréquence sans interruption (QSY, scan, reprise du
  décodage ou audio absent remettent ce compteur à zéro). Tracé commencé moins de 25 s après l'arrivée et
  sans START : haut manquant, carte rangée dans « partielles », quelle que soit sa longueur. À l'écoute
  depuis plus longtemps (START manqué par fading, le haut est là) : règle des cartes avec START. Le
  journal dit pourquoi une carte est jugée incomplète.

## START hachuré par le fading
* Le 29/11 à 19:04 (DDH3, 3,8 MHz), juste après un STOP, la salve START alternait START / rien d'une ligne
  à l'autre : jamais 3 lignes de suite, START non confirmé, carte prise « sans START ». Après un STOP (ou
  sur feuille vide), 4 lignes START sur les 8 dernières suffisent désormais ; en pleine carte, la règle
  stricte (5 de suite) est inchangée.
* Pendant l'attente après un STOP, la salve START est aussi cherchée sur l'image (même détecteur que
  2.15.1), au cas où le démodulateur ne la confirme pas.

## Robustesse
* Erreur dans une boucle périodique (réception, RTTY, interface, arbitre) : la 1re occurrence est écrite
  avec l'endroit du code en cause ; la même erreur répétée n'est rappelée qu'une fois par minute avec son
  nombre, au lieu d'une ligne toutes les 180 ms.
* Aucun message d'erreur ni blocage de l'interface dans les journaux du 29/11 (enregistreur de blocages :
  uniquement des lignes « vivant »).

## Séparation logique / interface, étape 3 commencée
* `core/wefax_receiver.py` : règles de carte partielle, délai de fin de carte sans signal, suivi de
  l'écoute, découpe de l'audio en lignes (`LineSlicer`, reste fractionnaire reporté) ; testés sans écran.

# Version 2.15.6 (29/11/2026) — scans une bande après l'autre ; archivage sans interface

## Scans : une bande après l'autre, WEFAX et RTTY ensemble
* Demande de F4NMK : ménager le poste, « tout tester sur une même bande avant de passer à une autre ».
  Le scan de démarrage du 29/11 allait 3 855 → 7 880 → 13 882 → 2 618 → 4 610 → 8 040 → 11 086 → 8 105 →
  4 481 kHz (8 changements de bande pour 9 fréquences), puis repartait mesurer les fréquences RTTY.
* `core/band_order.py` (sans interface, valable pour tout poste) : les fréquences voisines (écart < 12 %)
  forment une bande ; la bande du poste passe en premier, puis les autres dans l'ordre des fréquences
  (côté le plus proche d'abord, aucune bande visitée deux fois). Sur le scan ci-dessus : 5 changements
  au lieu de 8 (le minimum pour 6 bandes).
* Appliqué partout : scan intégral, scan de qualité d'une famille avant une carte, scan RTTY, veille de
  propagation entre deux cartes.
* Scan intégral : les fréquences RTTY du programme (DDH7, DDK9, DDK2…) sont mesurées au passage sur leur
  bande (mesure rapide de 3 s, sans profil RF), au lieu d'une seconde tournée. La mesure RTTY de démarrage
  séparée n'a plus lieu si le scan l'a faite. Le journal donne l'ordre suivi (« SCAN_ORDER … ; N
  changements de bande »).

## Séparation logique / interface, étape 5 (préparation de l'interface Qt)
* `core/chart_archive.py` : nettoyage de la géométrie d'une carte terminée (lignes de phasage, lignes
  vides, recadrage, bord replié) et écriture des fichiers (carte, décodée, confiance, copie Winlink, fiche
  JSON), repris tels quels de l'interface. Comportement identique ; testé sans écran dans l'autotest.

# Version 2.15.5 (29/11/2026) — horloge UTC agrandie

* Demande de F4NMK : « augmente la taille de l'heure UTC, il y a de la place ». L'horloge est désormais
  aussi haute que la fréquence (≈ 37 px au lieu de 24 sur un écran de 1 900 px), chiffres plus lumineux,
  libellé « UTC » plus grand. Si la place manque, elle se réduit par paliers puis passe en HH:MM, comme
  avant ; les puces d'automatismes restent prioritaires et ne sont jamais recouvertes.

# Version 2.15.4 (29/11/2026) — P.AMP automatique : mesure encadrée, cran le plus bas

* Constaté le 29/11 sur DDK3 (7 880 kHz, S9+12) : P.AMP 2 enclenché, bruit visiblement plus fort, et aucun
  changement en repassant à la main en P.AMP 1. Au journal : « P.AMP 2 gardé : SNR 2,2 → 5,7 dB (+3,5) » à
  10:46, puis « P.AMP 2 inutile » à 10:51 et 10:57. Cause : l'essai comparait le SNR AVANT et APRÈS la
  commutation ; si le fading remonte pendant la mesure, le gain est attribué au préampli. À 7,9 MHz, le
  bruit de bande domine le bruit propre du récepteur : le préampli monte signal et bruit d'autant.
* Mesure encadrée : un résultat qui donne raison au cran le plus HAUT (montée réussie, ou descente qui
  semble faire perdre) est vérifié en revenant au cran précédent et en mesurant de nouveau. L'écart est pris
  par rapport à la moyenne des deux mesures qui encadrent l'essai : une remontée ou une chute régulière du
  signal s'annule. Autotest, scénario du 29/11 (fading qui remonte de 0,4 dB/s pendant l'essai) : avant
  « P.AMP 2 gardé (+2,4 dB) », maintenant « inutile après vérification (−3,6 dB) ».
* À écart égal, le cran le plus bas est gardé. Signal stable depuis 2 min au cran de base : essai du cran
  inférieur (jusqu'à P.AMP 0), au plus une fois par demi-heure et par station, gardé s'il ne fait pas
  perdre 1,5 dB (perte vérifiée par mesure encadrée). Le préampli reste utilisé là où il sert (bandes
  hautes, petite antenne, site calme) : la décision vient de la mesure, pour tout poste et tout lieu.
* Le réglage P.AMP de l'opérateur reste la référence : rétabli au changement de station ; une action de
  l'opérateur met l'automatisme en pause 15 min (inchangé).
* Coût : une ou deux commutations de plus par essai. Le démodulateur FM n'y est pas sensible (une ligne
  marquée au plus, voir 2.14.5).

# Version 2.15.3 (29/11/2026) — fréquence choisie d'après la qualité réelle de vos cartes

* Constat : le choix entre les fréquences d'une même famille (par exemple DDH3 / DDK3 / DDK6) reposait sur
  des règles générales (fréquence « de jour » / « de nuit », bonus fixe selon la bande). La bonne fréquence
  dépend en fait du lieu d'écoute, de la saison, du cycle solaire, de l'antenne et du bruit local : elle
  n'est pas la même pour chaque utilisateur. Le 29/11 au Cannet : DDH3 0,8 à 8 dB de SNR d'enveloppe,
  DDK6 16,7 dB la veille.
* `core/reception_history.py` (logique seule) : note de chaque fréquence par heure UTC, tirée des fiches
  JSON enregistrées avec chaque carte de l'opérateur (% de pixels fiables ; 45 derniers jours, les plus
  récentes comptant davantage ; ±1 h 30 autour de l'heure ; au moins 2 cartes ; morceaux de moins de
  300 lignes ignorés).
* L'automatisme s'en sert quand aucune émission n'a été reconnue récemment dans la famille : la fréquence
  la mieux notée à cette heure est prise si elle dépasse la suivante d'au moins 8 points. Sinon (pas assez
  de cartes, notes proches), les règles générales décident comme avant. La raison est écrite au journal.
* Menu Réception › « Qualité des cartes par fréquence et par heure… » : tableau par tranche de 2 h.
* Limite : une fréquence jamais écoutée à une heure n'a pas de note ; les mesures de propagation (veille,
  scan) continuent de la faire essayer. Le bilan se remplit au fil des réceptions, pour chaque utilisateur.

# Version 2.15.2 (29/11/2026) — netteté des cartes : diagnostic, aperçu en direct, pixels perdus

## Diagnostic (« qualité et netteté très mauvaises »)
* Mesuré sur les cartes du 28-29/11 (fiches JSON) : ce sont les cartes à signal faible ou en fading qui sont
  mauvaises, pas la chaîne de traitement. SNR d'enveloppe : DDH3 3 855 kHz 0,8 à 8 dB (55 à 70 % de pixels
  fiables) ; DDK3 7 880 kHz 0,4 à 13,5 dB (73 à 91 %) ; DDK6 13 882,5 kHz 16,7 dB (97 %, carte nette).
  Filtre vidéo resté au profil le plus étroit (0) sur toutes ces cartes, ce qui est le bon choix à ce SNR.
* Banc HF (carte DDK6 réelle émise puis décodée, 2 graines), corrélation carte restaurée / émise :
  - courbe de tons plus douce (seuil d'encre 120 ou 100 au lieu de 150) : rien de mieux, un peu moins bien
    dans le bruit (8 dB : 0,934 → 0,932 / 0,930) ;
  - accentuation réduite de moitié : mieux en fading (0,763 → 0,772), moins bien dans le bruit
    (14 dB 0,950 → 0,948) : pas de réglage meilleur partout, inchangé ;
  - débruitage NLM plus fort (bruit mesuré entre lignes, gabarit 7×7, lissage vertical) : toujours moins
    bien (3 dB : 0,893 → 0,865 à 0,826). Le réglage actuel est le meilleur des essais ;
  - démodulateur à double filtre 1 500 / 2 300 Hz à la place du discriminateur : moins bon partout
    (5 dB : 0,835 → 0,812 en image brute). Le discriminateur actuel est conservé ;
  - égaliseur (CMA, essai précédent) : abandonné, il dégradait.
* Conclusion : avec un seul récepteur, la chaîne est proche de ce que le signal permet ; la perte vient du
  SNR et du fading multitrajet. Ce que confirment les cartes du 29/11 : DDH3 de 07:24 (0,8 dB) illisible par
  endroits, DDK6 du 28/11 (16,7 dB) nette. Résultats du banc = simulateur ; seule la comparaison entre
  stations vient des cartes réelles.

## Pixels perdus reconstruits par diffusion
* `chart_restore.repair_low_confidence` : les pixels de confiance < 0,12 (creux de fading) sont reconstruits
  à partir de tous leurs voisins fiables (cv2.inpaint, Navier-Stokes), plus seulement de la verticale :
  traits obliques et chiffres mieux prolongés. Banc : fading + 8 dB 0,747 → 0,751 (détail 0,363 → 0,373),
  flutter 0,853 → 0,857 ; propre et bruit seul inchangés. Un pixel fiable n'est jamais modifié.

## Aperçu restauré en direct : coût constant
* L'aperçu était restauré sur toute la carte reçue toutes les 25 lignes, sur le fil de l'interface :
  1,8 s par passage à 2 400 lignes sur le banc, et de plus en plus long au fil de la carte. Désormais seule
  la fin est retraitée (contexte de 96 lignes) : ~0,1 s quel que soit l'avancement. Écart moyen avec la
  restauration complète : 0,3 niveau sur l'autotest, aucune couture visible sur la réception en cours du
  29/11. L'image enregistrée en fin de carte reste restaurée d'un seul tenant (inchangée).

# Version 2.15.1 (29/11/2026) — START/STOP/phasage repérés sur l'image, historique lisible

## Deux cartes fusionnées (DDH3 du 29/11, 07:04 UTC)
* Constaté : signal faible (SNR d'enveloppe 0,8 dB), STOP et START suivants non reconnus par le démodulateur.
  La carte « Température 850 hPa » a continué jusqu'à 2 400 lignes en englobant le STOP, le START, le
  phasage et le début de la carte suivante (« Hauteur maximale »), puis un morceau de 209 Ko en partielle.
* Sur l'image, ces signaux sont nets : le START (300 Hz) et le STOP (450 Hz) font 150 et 225 périodes par
  ligne, toujours au même endroit. En moyennant 6 lignes : STOP ×31, START ×75 au-dessus du fond.
* `core/apt_protocol.py` : `AptImageDetector` repère ces salves au-delà de la ligne 300 (raie forte sur la
  ligne entière ET sur chacun de ses trois tiers). STOP → carte archivée sans les lignes de la salve ;
  START → carte archivée et nouvelle feuille. Vérifié sur 24 cartes archivées : aucune fausse détection
  après la ligne 300 ; sur la carte du 29/11, STOP trouvé à L.1304 et START à L.1497.
* `phasing_offset` : si le démodulateur n'a pas reconnu le phasage d'une carte commencée par un START, les
  lignes de phasage tracées en tête sont lues à la ligne 100 : origine de ligne calée sur l'impulsion
  blanche, lignes de phasage et reste de START retirés. Vérifié : DDH3 du 28/11 18:00, impulsion trouvée à
  599 px (le démodulateur avait calé à 598) ; carte suivante du 29/11 07:28 : 1 393 px.

## Interface
* Historique des cartes : fenêtre de 980 × 620 par défaut (noms de fichiers entiers). Cause de la
  régression (2.14.4) : la taille d'une fenêtre encore vide était imposée au placement, ce qui la figeait.
  Désormais la taille n'est imposée que pour réduire une fenêtre plus grande que l'écran ; la fenêtre est
  recentrée une fois remplie. Corrige aussi les autres fenêtres placées avant d'être remplies.
* Téléscripteur : les « ?BR? » envoyés par le DWD (balises de retour à la ligne de ses textes, sans « < »
  ni « > » en télétype) s'affichent comme un retour à la ligne. Le fichier original n'est pas modifié.

# Version 2.15.0 (29/11/2026) — séparation logique / interface, étapes 1 et 2

Aucun changement visible ni de comportement : préparation de l'interface Qt (voir MODULES.md, « Séparation
logique / interface »).

* `core/chart_sheet.py` (nouveau) : la carte en cours (image, confiance, ligne courante, origine de ligne,
  recadrages, correction des sauts de ligne) dans un objet sans interface. `app/reception.py` s'en sert ;
  les anciens noms restent des raccourcis.
* `core/apt_protocol.py` (nouveau) : les règles START / phasage en cours de carte / STOP, sorties de la
  boucle Tkinter, identiques à la 2.14.8.
* Autotest : contrôle 2110 aligné sur le plafond de 16 min de la 2.11.3 (seul échec restant) ; nouveaux
  contrôles 2.15.0 (le noyau se charge sans Tkinter, feuille et protocole testés sans fenêtre).
  254/254 conformes.

# Version 2.14.8 (28/11/2026) — parasites secteur (VMC) : effaceur de stries, ANTI-QRM réévalué

## Constaté (F4NMK, 28/11)
* « Vagues » sur les cartes à 7, 4 et 2 MHz, attribuées par l'opérateur au moteur de la VMC de l'immeuble.
* Mesure sur les cartes du jour (spectre horizontal moyen des lignes) : raie à 100 Hz (deux fois le
  secteur) ×9,4 au-dessus du fond et 200 Hz ×3,7 sur DDH3 16:36 ; 100 Hz ×2,9 sur DDH3 18:00 ; 300 et
  400 Hz sur DDK3 11:46 et 12:42 ; rien sur DDK6 (13,9 MHz). Une ligne dure 0,5 s : 100 Hz donne des bandes
  de 36 px qui glissent lentement d'une ligne à l'autre.

## Effaceur de stries (`dsp/chart_restore.py`, première étape de la réparation)
* Recherche des raies à 100, 200 … 600 Hz (± 4 Hz). Seulement si une raie dépasse 2,5 fois le fond : la
  composante cohérente sur 24 lignes voisines est retirée à cette fréquence, ligne par ligne (le dessin
  de la carte n'est pas cohérent à ces fréquences précises). Sans raie, l'image n'est pas modifiée.
* Banc (bruit haché à 100 Hz ajouté au signal, ANTI-QRM actif) : parasite fort 0,634 → 0,702 ; neutre
  sans parasite, sous QRN et avec un parasite à 300 Hz.

## ANTI-QRM réévalué
* Sur ce même banc, le filtre 1250–2550 Hz aide nettement contre ce type de parasite : 0,879 → 0,956
  (parasite modéré), 0,608 → 0,634 (fort), 0,946 → 0,954 (300 Hz) ; aucune perte sur signal propre ni
  sous QRN dans cet essai. Libellés mis à jour : utile aussi contre les parasites d'appareils (VMC,
  moteur, alimentation). Il reste coupé par défaut (aucun parasite chez la plupart des opérateurs).

# Version 2.14.7 (28/11/2026) — enregistreur de gel de l'interface

## Constaté (F4NMK, 28/11)
* Fenêtre « Ne répond pas », horloge arrêtée à 20:36:49 UTC, aucun message d'erreur. Dernière ligne du
  journal à 20:31:16 (veille spectrale) ; aucune carte en cours, poste sur DDH3 en attente. Le journal ne
  permet pas de trouver la cause : rien n'y est écrit pendant un gel.

## Enregistreur de gel (`app/lifecycle.py`)
* Toutes les 5 s, l'interface réarme une minuterie du module standard faulthandler. Si elle ne répond
  plus pendant 30 s, la pile de tous les fils d'exécution est écrite dans
  `journaux/blocages_interface.txt` (dossier du jour), puis toutes les 30 s tant que le gel dure. Le module
  est écrit en C : il fonctionne même si le blocage tient le verrou de Python.
* Une ligne « vivant » toutes les 10 min et une ligne « reprise après N s » après un ralentissement
  permettent de dater un gel. Aucun effet sur la réception ni sur le poste.

# Version 2.14.6 (28/11/2026) — traduction des bulletins allemands, compléments anglais

## Allemand → français (`weather/marine_translate_de.py`, nouveau)
* Avant : une soixantaine de mots seulement ; directions, « bis », « morgen früh », état de la mer et
  visibilité restaient en allemand, et une ligne de zone (« DEUTSCHE BUCHT: WEST 5 BIS 6, … ») était
  marquée [illisible] à cause de ses virgules.
* Désormais, par expressions et par motifs, sans rien deviner (un mot inconnu reste en majuscules) :
  - situation : « TIEF 985 SUEDNORWEGEN, LANGSAM OSTWAERTS ZIEHEND » → dépression 985 hPa sur le sud de la
    Norvège, se déplaçant lentement vers l'est ; Randtief, Hochkeil, Trog, fronts, comblement, creusement ;
  - vent : directions (16 secteurs), « 5 BIS 6 », « UMLAUFEND », « DABEI BOEEN VON 8 BEAUFORT AUS
    NORDWEST », « RECHTDREHEND » = virant, « RÜCKDREHEND » = reculant, se renforçant, mollissant ;
  - mer (« SEEGANG 2,5 BIS 3 METER », houle), visibilité (bonne, médiocre, mauvaise, en milles), temps
    (averses, orages, brouillard, bruine, neige, givrage) ;
  - échéances et heures (« BIS MORGEN FRÜH », « SONNTAG ABEND », « UM 09:10 UHR GZ » = heure légale) ;
  - zones : côtes allemandes des avis (Frise, estuaire de l'Elbe, Heligoland, Flensburg–Fehmarn, Rügen),
    mer du Nord, Baltique, Manche, Atlantique, Méditerranée ; pays et régions de la situation générale ;
  - avis : « Amtliche Starkwind-/Sturm-/Böen-Warnung », « keine Warnungen », n° d'avis.
* Langue décidée par paragraphe : les bulletins du programme 1 (DDH7, DDK9) mêlent avis anglais et avis
  côtiers allemands ; un titre de zone seul (« ELBMÜNDUNG: ») suit la langue du paragraphe précédent.
* La situation générale allemande (« WETTERLAGE ») alimente aussi la fenêtre Météo & bulletin.
* Vérifié sur les avis côtiers allemands réellement reçus (DDK9 et DDH7, 20/11 et 28/11). **Aucun
  Seewetterbericht complet du programme 2 n'a encore été reçu** : il est vérifié sur un bulletin type
  écrit d'après le format du DWD, à confirmer sur une vraie réception (DDH47, DDH9, DDH8).

## Anglais (`weather/marine_translate.py`)
* Compléments relevés dans les 24 bulletins reçus : « a low / the high » sans pression chiffrée, « is
  moving », « southeastwards towards Crete » (plus de « vers vers »), « will then continue », « on the
  periphery of this system », « following areas », côtes (italienne, française…), « severe gusts »,
  « near-gale-force or gale-force winds », « western and southern Baltic », « moves east ».
* Échéances sans direction ni force (« WE  2. 00Z:   0.5 M // », à chaque point des bulletins à moyenne
  échéance) : « vent non donné, mer 0,5 m » au lieu de [illisible].
* Titres sur une ligne (titre, émetteur, situation) : paragraphes séparés au lieu d'une seule phrase.
* Lignes [illisible] sur les 24 bulletins reçus : 191 → 166 ; celles qui restent sont réellement
  abîmées par la réception (caractères RTTY erronés) et ne sont pas devinées.

# Version 2.14.5 (28/11/2026) — carte d'un seul tenant, fond nettoyé, P.AMP plus réactif, meilleurs défauts

## Bords de carte décalés en cours de carte (`dsp/line_jump.py`, `app/reception.py`)
* Constaté (DDH3, analyse de 18:00) : la carte passe d'un bloc de 32 px vers la gauche à la ligne 798, puis
  de 38 px à la ligne 833 ; cadres gauche et droit déplacés ensemble, largeur inchangée. Ce n'est pas la
  mise en page DWD : c'est de l'audio perdu (≈ 10 ms chaque fois), sans aucun signalement de la carte son
  (`audio_drops` et `audio_status_count` à 0). Même défaut, plus petit, sur DDK6 de 12:56 (−12 et −8 px).
* Correction en direct : la continuité du dessin d'une ligne à l'autre est surveillée ; un saut est
  reconnu 12 lignes après (décalage trouvé sur toute la largeur, confirmé sur deux frontières et sur le
  bloc suivant) et la suite de la carte est remise en place. Journal : « ↔️ Saut de ligne à L.x ».
  Fiche JSON : `sauts_de_ligne_corriges`.
* Vérifié sur vos cartes : DDH3 18:00 corrigée d'un seul tenant (−28 et −38 px), DDK6 12:56 (−12, −8) ;
  aucune fausse correction sur 12 autres cartes archivées (18 fichiers, dont cartouches de texte DWD,
  bruit rayé, queues de bruit) ni sur DDH3 16:36. Limite : environ 40 % des sauts simulés sont retrouvés (ceux qui tombent
  sur une ligne horizontale ou une zone sans dessin ne le sont pas) ; un saut non reconnu reste tel quel.
* Cause probable réduite : flux audio ouvert avec des tampons larges (`latency="high"`) ; le tampon MME
  court débordait quand Python était occupé. **Non vérifié sur le poste.**

## Rendu de la carte (`dsp/chart_restore.py`)
* Nettoyage du fond par seuillage à hystérésis : un gris n'est gardé que s'il touche un cœur noir de
  trait ; le grain du bruit redevient papier. Banc HF : +0,06 de corrélation en fading fort, +0,02 sous
  QRN, neutre sur carte propre, −0,01 avec brouilleur à 2 kHz. Images en niveaux de gris (satellite)
  détectées et laissées intactes. Le fichier `_decodee` (sans perte) n'est pas touché.
* Lignes de phasage tracées en tête (bande noire de 45 lignes sur les cartes DDH3) retirées à
  l'archivage, seulement si l'impulsion blanche du phasage y est visible.

## Taille des fichiers
* Pas de régression : les cartes de 2 à 4 Mo (11:22 à 12:42) sont antérieures à la 2.14.2. Les DDK6 de
  l'après-midi font 0,15 octet/pixel ; DDH3 16:36 en fait 0,47 et DDH3 18:00 0,29 : 3855 kHz le soir est
  bien plus bruité (SNR d'enveloppe 1,6 et 8,1 dB contre 16,7 dB), et le grain se comprime mal. La carte
  de 18:00 est en plus deux fois plus longue (2 326 lignes).
* Avec le nettoyage du fond : DDH3 18:00 1,26 → 0,80 Mo, DDH3 16:36 1,21 → 0,83 Mo, DDK6 12:56
  0,37 → 0,20 Mo (recompressés ici depuis vos fichiers).

## P.AMP automatique pendant une carte (`radio/auto_preamp.py`)
* Mesure toujours toutes les 6 s. Pendant une carte : essai possible 60 s après le précédent (180 s
  avant), après 2 mesures en fading (3 avant), et retour au réglage de base permis quand le signal revient
  (interdit avant : le P.AMP 2 pris à 18:00:43 est resté 19 min). Seuil de 3 dB inchangé (anti-oscillation).
* Justification au banc : avec le démodulateur FM, une commutation de +10 dB ne marque qu'une ligne,
  une baisse de 10 dB ou un trou de 200 ms aucune.

## Réglages par défaut
* Gain RF automatique actif par défaut (nouvelle installation ou préférences sans ce réglage). ANTI-QRM
  reste coupé par défaut : il dégrade la carte sous QRN (0,895 → 0,860 au banc).

# Version 2.14.4 (28/11/2026) — options visibles sur le bandeau du poste, fenêtres entièrement à l'écran

## Bandeau du poste (`ui/vfo_display.py`)
* Puce « RF xx % » : gain RF relu sur le poste (Icom), en ambre s'il est sous 100 %.
* Automatismes de réception de l'application à la suite, dans un autre style (contour seul) : cyan si
  actif, gris si coupé — « AUTO P.AMP/ATT », « AUTO GAIN RF », « ANTI-QRM ». Redessinés dès qu'on bascule
  l'option. Sur un écran étroit, ces puces cèdent la place à l'horloge et au S-mètre.

## Placement des fenêtres et des bulles d'aide (`ui/placement.py`)
* Cause du téléscripteur coupé (capture F4NMK du 28/11) : la position était calculée sur la taille
  demandée par la fenêtre encore vide (quelques pixels), pas sur sa taille réelle (1240×780) : fenêtre
  centrée comme si elle était minuscule, débordant de 180 px à droite et 38 px en bas (reproduit au banc :
  x = 860 ; capture : ≈ 845).
* Désormais : taille réelle, zone utile de l'écran qui porte l'application (Windows : MonitorFromWindow /
  GetMonitorInfo, barre des tâches exclue ; ailleurs : rectangle de la fenêtre principale), réduction si
  la fenêtre est plus grande que l'écran, second contrôle juste après l'ouverture (contenu déployé).
* Réouverture d'une fenêtre existante : ramenée à l'écran seulement si elle déborde (sinon laissée où
  l'opérateur l'a mise, y compris sur un autre écran).
* Boîtes de dialogue Winlink (« Premiers pas », « Vérifier l'installation ») : n'étaient pas placées.
* Bulles d'aide : la bulle simple n'était bornée par rien ; toutes deux restent dans la zone utile et
  passent au-dessus du bouton près du bas de l'écran.
* Vérifié sur écran virtuel 1920×1080 (téléscripteur, Météo & bulletin, Réglages, Aide, Winlink, bulle au
  bord) : tout est visible en entier. **L'appel à l'API Windows n'a pas pu être testé ici** : à confirmer
  sur le poste, en particulier avec deux écrans.

## Divers
* « Gain RF automatique : réservé aux postes Icom » ne s'affiche plus au démarrage avant la connexion CAT.
* Autotest 240/241 (seul échec « 2110 contrôles WEFAX », déjà présent en v2.14).

# Version 2.14.3 (28/11/2026) — netteté : débruitage NLM adaptatif, P.AMP automatique fiabilisé

## Constaté (capture F4NMK du 28/11, DDK3 à S9+7)
* Fond moucheté, chiffres empâtés en taches noires, isobares hachées ; P.AMP 2 à S9+7.
* La restauration accentuait le bruit : l'accentuation et la courbe de tons noircissaient les amas de bruit.
* Journal 12:06 : « P.AMP 2 gardé : SNR 0,0 → 28,8 dB (+28,8) » — fin d'un fading attribuée au préampli.

## Débruitage NLM (moyennes non locales) dans la restauration (`dsp/chart_restore.py`)
* Après la réparation guidée par la confiance, avant l'accentuation. Force adaptée au bruit mesuré sur la
  carte (h = 2,5 σ) : rien sur une carte propre, action sur les cartes bruitées seulement.
* Banc HF (filtre FI du poste, 3 tirages, deux cartes de test dont une à pointillé), corrélation carte
  restaurée / émise : 10 dB + fading 0,629 → 0,810 et 0,602 → 0,707 ; 12 dB fading fort 0,632 → 0,701 ;
  18 dB + fading 0,798 → 0,812 ; fading + QRN 0,747 → 0,795 ; 30 dB et QRN seul inchangés ; jamais pire.
* Écarté après mesure : force fixe (efface le pointillé : QRN 0,888 → 0,848) ; netteté « Détail » sous
  fading (0,803 → 0,729) ; suppression des points isolés (+0,002) ; AGC du poste MID / SLOW / coupé
  (écarts ≤ 0,02, SLOW et coupé moins bons sous QRN) : l'AGC reste FAST.
* Limite : les chiffres restent épais sous fading (bande vidéo étroite du démodulateur) ; le NLM nettoie
  le fond et rend les isobares continues, il ne recrée pas un détail perdu à la réception.
* Coût : ≈ 0,6 s de plus par restauration complète (carte de 1 250 lignes).

## P.AMP automatique (`radio/auto_preamp.py`)
* Garde-fou rendu systématique : une hausse de SNR de plus de 10 dB, ou de plus de 6 dB depuis un SNR de
  départ non mesurable (< 1 dB), est attribuée au retour du signal, plus au préampli. Pendant une carte, le
  cran reste jusqu'au STOP (pas de commutation de plus sur l'image), puis retour au réglage de base.
* Un vrai gain modeste (8 → 11 dB) reste gardé.

## Vérifié
* Autotest 240/241 (nouveaux contrôles NLM et P.AMP) ; seul échec « 2110 contrôles WEFAX », déjà présent.
* Non vérifié sur l'air : à juger sur les prochaines cartes reçues.

# Version 2.14.2 (28/11/2026) — cartes WEFAX prioritaires, fichiers réduits

## Cartes WEFAX prioritaires (décision F4NMK du 28/11 : « c'est l'objectif premier de cette application »)
* Constaté le 28/11 : départ à 11:59 vers l'avis DWD de 12:00 ; la carte GYA de 12:00 n'a été reprise qu'à
  12:03:57, sans son haut (874 lignes sur ≈ 1250).
* Un bulletin RTTY n'est pris que s'il tient avant la carte suivante du programme suivi (≈ 5 min ; 10 min
  pour un créneau NAVTEX). Toute carte qui commence (analyse, prévision, vagues, rediffusion) interrompt le
  bulletin en cours, avis et NAVTEX compris. Une écoute choisie par l'opérateur n'est jamais interrompue.
* Remplace les règles 2.9.0, 2.9.3 et 2.9.7 (seule l'analyse de surface passait devant ; un avis n'était
  interrompu par aucune carte). Aide intégrée et plan de réception mis à jour.
* **Conséquence** (compté sur les programmes intégrés) : en suivant le DWD, ≈ 30 des 70 bulletins d'intérêt
  quotidiens tiennent encore entre deux cartes ; en suivant Northwood (une carte toutes les 12 min), 4.

## Fichiers images réduits (par défaut)
* La carte signée (`_carte.png`) était un PNG couleur alors que la carte est en gris : codée en palette,
  32 niveaux de gris (écart ≤ 4 niveaux sur 255, invisible) + 224 couleurs pour le bandeau.
* `details/_traitee.png` n'est plus écrit : même contenu que la carte, recalculable depuis la décodée.
* `details/_confiance.png` sur 4 niveaux (la limite « pixel fiable » ≥ 128 est conservée).
* `details/_decodee.png` (source de tout retraitement) reste **sans perte** : stockée sur 64 niveaux, elle
  ne gagnait que ≈ 23 % et une carte bruitée retraitée avait 2,7 % de pixels visiblement changés.
* Mesuré sur la même carte rejouée (autotest, 241 lignes) : 1 310 ko → ≈ 460 ko (carte 438 → 127 ko).
  Les exports demandés par l'opérateur (Exporter, copie corrigée) restent en PNG complet.

## Vérifié
* Autotest : 238/239 (nouveaux contrôles : priorité des cartes, écoute opérateur, NAVTEX, bulletin pris dans
  un trou du programme, fichiers réduits). Seul échec : « 2110 contrôles WEFAX », déjà présent en v2.14.
* Fidélité de la carte décodée inchangée (corrélation 0,973).

# Version 2.14.1 (28/11/2026) — suivi du VFO, gain RF automatique, filtre anti-brouilleur, copie Winlink

Base : v2.14 Tkinter (l'essai d'interface Qt/QML du 27/11 est abandonné : il avait cassé l'affichage).
Les améliorations de cette période ont été reprises une par une et **mesurées** avant intégration ;
deux d'entre elles, telles qu'écrites pour la version Qt, auraient dégradé la réception et ont été refaites.

## Radio (CI-V)
* **Le VFO tourné sur le poste est suivi** (`radio/controller.py`, `app/radio_link.py`) : lecture du VFO
  seul chaque seconde (une transaction, ≈ 30 ms, lecture seule). La porteuse affichée et la station
  reconnue suivent, avec le décalage USB du dernier QSY. Seuil 2 Hz (une retouche de 50 Hz est vue).
  Avant : la fréquence affichée ne bougeait pas quand l'opérateur changeait de fréquence sur le poste.
* QSY de l'application tenu sous verrou ; le polling saute son cycle pendant un QSY (pas de figeage, pas de
  faux « changement manuel »).
* Mode lu sur le poste : table des modes Icom corrigée et mode Data lu (0x1A 0x06) → « USB-D » exact.
* OVF, P.AMP, ATT et gain RF relus à chaque cycle du chien de garde (6 s).
* `set_rf_gain()` : encodage BCD correct (255 → 02 55 ; la version Qt envoyait 02 37, soit 237).

## Gain RF automatique (option, désactivée par défaut — Réglages › Radio)
* Nouveau `radio/auto_rf_gain.py`, sur le modèle du P.AMP automatique : essais par paliers de 10 % hors
  tracé de carte, **gardés seulement si le SNR ne baisse pas** (tolérance 0,5 dB) ; surcharge OVF en
  P.AMP 0 → paliers de 20 % avant l'ATT ; remontée sur fading ; jamais au-dessus du gain choisi par
  l'opérateur, jamais sous 50 % ; pause 15 min si l'opérateur touche au gain ; retour au gain de
  l'opérateur à la désactivation et au changement de station.
* L'« AGC-RF » de la version Qt n'est pas repris : il visait un niveau audio de −18 dBFS que l'AGC FAST
  du poste maintient quel que soit le gain RF ; il aurait descendu le gain jusqu'à son plancher.
* Testé : 9 scénarios de l'automate + IC-705 simulé (`sim/fake_rigs.FakeIcom705`). **Non testé sur l'air.**

## Filtre anti-brouilleur WEFAX (option, désactivée par défaut — Réglages › Image)
* Passe-bande 1250–2550 Hz, ordre 4, **après** le suppresseur d'impulsions (`dsp/wefax_demod.py`).
* Banc HF avec filtre FI du poste (corrélation carte décodée / émise, sans → avec) : brouilleur 2 kHz
  0,720 → 0,781 ; brouilleur 700 Hz 0,876 → 0,925 ; QRN (orages) 0,895 → 0,860 ; signal propre
  0,962 → 0,952. À activer contre une station voisine, à couper par temps orageux.
* Le filtre de la version Qt (ordre 6, 1400–2400 Hz, **avant** le suppresseur) a été mesuré et écarté :
  QRN 0,688, signal propre 0,942, détection START/STOP sous fading en baisse.

## Copie compacte Winlink / VARA HF (option, désactivée par défaut — Réglages › Image)
* `cartes/winlink/<carte>_winlink.png` : carte en 4 niveaux de gris + bandeau en couleurs (PNG 16
  couleurs). Mesuré : carte signée 1809×1200 ≈ 2,3 Mo → ≈ 175 ko en pleine largeur, ≈ 100 ko réduite à
  1200 px. La carte de référence `_carte.png` est inchangée (archives, comparaison, reprise intactes).
* Les chiffres annoncés par la version Qt étaient faux : le PNG « optimisé » ne gagne que ≈ 1 %, un
  JPEG de carte pèse 0,4 à 1 Mo (et non 40–80 ko) et crée des halos autour des isobares.

## Vérifié / non vérifié
* Autotest `outils/autotest.py` : 236/237, identique à la v2.14 d'origine (valeurs mesurées identiques).
  Le seul échec, « 2110 contrôles WEFAX : 8, 16, 32, 32 min », existait déjà : le test attend encore
  l'intervalle de 32 min que la 2.11.3 a ramené à 16 min.
* Réception WEFAX rejouée avec filtre et copie Winlink activés : 12/12, copie écrite (29,6 ko contre 445 ko).
* Garde-fou TX inchangé (0x1C et 0x17 bloquées) ; aucune trame d'émission vue par le poste simulé.
* **Rien n'a été testé avec le vrai IC-705** : suivi du VFO, mode Data et gain RF automatique sont à
  confirmer sur la station.

# Version 2.11.3 (25/11/2026) — correctif : cartes DWD non reçues malgré signal fort (régressions 2.11.x)

## Constaté sur la station (25/11/2026, signal S9+15 dB, qualité 79 %)
* Aucune carte DWD reçue entre 08:34 et 09:34 alors que le signal DDK3 était à S9+15 dB.
* Diagnostic : trois régressions introduites en 2.11.0 cumulaient leurs effets sur la fenêtre 08:42–09:06.

### Régression #1 — Backoff exponentiel trop agressif (`hybrid/scheduler.py`, 2.11.0)
* `RECHECK_MAX_STEPS = 2` → intervalle de recheck pouvait atteindre **32 min** (8×2×2) après 2 scans sans
  carte. Pendant cette fenêtre de 32 min, le scheduler retournait `STAY` sans émettre de décision WEFAX :
  les créneaux 08:42, 08:54, 09:00, 09:06 tombaient tous dans cette fenêtre silencieuse.

### Régression #2 — Veille initiale au démarrage déplaçant la radio (`hybrid/arbiter.py`, 2.11.0)
* `startup_survey_pending` déclenchait un scan RTTY (~1 min) dès que le poste était libre, sans vérifier si
  une carte DWD était imminente. Si un créneau DWD tombait pendant le scan, le START n'était pas vu.

### Régression #3 — `chart_drawing` jamais True si retour du RTTY juste après un START (`hybrid/arbiter.py`)
* La condition `rx_image_armed` dans `chart_drawing` nécessitait 8 lignes d'`image_evidence` pour se lever.
  Un retour du RTTY dans les 4 s suivant un START pouvait déclencher un nouveau WEFAX_RECHECK avant que
  `rx_image_armed` soit True, interrompant la carte naissante.

## Corrections
* **`RECHECK_MAX_STEPS = 1`** (`hybrid/scheduler.py`) : backoff max ramené à 16 min (8×2). Un seul
  palier supplémentaire est raisonnable ; 32 min causait des pertes sur les émissions cadencées à 12 min.
* **Veille initiale protégée** (`hybrid/arbiter.py`) : `startup_survey_pending` ne déclenche plus le scan
  RTTY si une carte de la famille courante est prévue dans les 10 prochaines minutes.
* **Grâce de 10 lignes** (`hybrid/arbiter.py`) : `chart_drawing` est True dès 10 lignes tracées même si
  `rx_image_armed` n'est pas encore levé, évitant qu'un recheck interrompe une carte naissante.

## Vérifié / non vérifié
* Les 3 corrections ne touchent pas au décodage DSP (`dsp/`, `radio/`), ni au CI-V ; le garde-fou
  des commandes 1C et 17 est intact.
* Autotests 237/237 ✓ (aucun test ne couvrait ces trois scénarios de timing → à ajouter).
* **Non vérifié en direct** (simulateur uniquement) — à valider par F4NMK sur la prochaine fenêtre DWD.

---

# Version 2.11.2 (25/11/2026) — corrections interface

## Corrections
* Flèche sous-menu masquée : `_remove_toolbar_dropdowns` limité au cadre `map_toolbar_frame`.
* Bouton orange sous le tableau de bord : `grid_remove()` sur les boutons hérités du cadre `band`.
* `btn_stations` rebranché sur `btn_freqs_cockpit` pour l'indicateur visuel du choix opérateur.

---

# Version 2.11.1 (25/11/2026) — correctif : automatisme figé après un choix au bouton « Stations »

## Constaté sur la station (journal de la nuit du 24 au 25/11, lecture seule)
* 22:22 : stations choisies au bouton « Stations », puis DDH3 gardé à 22:24. Ensuite, plus aucune ligne
  « AUTOMATISME » jusqu'au matin : ni contrôle des fréquences, ni changement de famille, ni libération après
  45 min. Le poste est resté toute la nuit sur DDH3 (3855 kHz) sans recevoir de START ni de phasage.
* Cause : le choix opérateur de la 2.11.0 utilisait l'attribut `manual_hold`, qui existait déjà pour la pause
  manuelle et le mode MANUEL et qui arrête TOUTE la décision automatique (`evaluate_hybrid_schedule`). La limite
  de 45 min, évaluée plus loin dans cette même fonction, n'était donc jamais atteinte. Défaut de la 2.11.0, non
  vu par l'autotest (il vérifiait le choix opérateur seul, pas l'automatisme pendant ce choix).

## Correction
* Choix opérateur rangé dans son propre attribut `operator_choice` (`hybrid/arbiter.py`,
  `app/reception_plan.py`) : l'automatisme continue de décider, sans changer de fréquence tant que le choix
  tient ; la limite de 45 min est évaluée à chaque tour.
* Autotest `test_2111` : décisions évaluées pendant le choix, libération à 45 min, bouton revenu à « Stations ».

## Vérifié / non vérifié
* Décodage (START, phasage, image) : aucune ligne modifiée entre 2.10.0 et 2.11.x dans `dsp/` hors
  `chart_end.py` ; le même enregistrement rejoué donne le même résultat en 2.10.0 et en 2.11.0.
* Pic à ≈ 2 320 Hz sur DWD : déjà présent les 20 et 23/11 avec la 2.10.0 (porteuse blanche DWD ±425 Hz,
  ≈ 2 325 Hz, rattrapée par l'AFC) : pas un nouveau décalage. Non vérifié sur l'écran de la station.
* Absence de cartes la nuit sur DWD : non expliquée par le code ; à confirmer en direct.

# Version 2.11.0 (24/11/2026) — bulletin synthétique, traduction, fiabilité des cartes, radio ménagée

## Constaté sur la station (journaux et archives des 20 et 23/11, lecture seule)
* Bulletin opérateur du 20/11 : 19,8 Ko, chaque zone détaillée échéance par échéance, « GOLFE DU LION » et
  « GOLFE-LION » (même lieu, deux bulletins) listés deux fois, « ⚠ NO WARNING. » affiché comme un avis, situation
  générale tirée d'un flux brouillé à 47 %, annexe de 3 000 caractères (un avis NAVTEX abîmé sans rapport).
* Traductions : « Un dépression 1014 UKRAINE MOVES A BIT TO THE NORTH WHILE WEAKENING », lignes de tableau abîmées
  fondues dans la prose, heure « 56Z » reprise telle quelle.
* 20/11 10:50 et 11:12 (DDK3) : STOP non entendu, bruit « au-dessus du squelch » : cartes enregistrées avec 2 400
  lignes, dont ≈ 1 000 de bruit.
* 20/11 07:17 (DDK3) : 6 lignes prises pour un phasage à L.1182 : une carte complète coupée en deux fichiers.
* 20/11 15:12 (DDK6) : START reçu, signal perdu après 327 lignes : rangée parmi les cartes complètes.
* 20/11 : 88 vérifications complètes du profil RF (≈ 40 échanges CI-V chacune) ; de 08:43 à 10:45 un contrôle des
  fréquences toutes les 8 min sans résultat.
* 23/11 16:38 : contrôle des fréquences 2 min après l'heure de l'analyse de 16:36 : analyse prise sans son haut.
* Logo personnalisé enregistré dans le dossier des cartes du jour : introuvable le lendemain.

## Corrections et nouveautés
* **Rapport en clair synthétique** (`weather/plain_language.py`, `detail=True` pour l'ancien texte complet) ;
  fusion des lieux en double (le plus sévère gardé à échéance égale) ; situation générale : premier paragraphe
  lisible, celui du secteur de l'opérateur d'abord ; sources résumées ; plus d'annexe brute
  (`hybrid/arbiter.py`, `app/bulletin_desk.py`) ; justification de l'indice de fiabilité sur une ligne.
* **Avis** (`weather/rtty_parse.gale_warnings`) : titres, mentions négatives et avertissements de navigation exclus ;
  traduits.
* **Traduction** (`weather/marine_translate.py`) : tables `PLACES` (≈ 70 pays et lieux) et `SYNOPTIC` (verbes,
  tournures, NAVTEX anglais / allemand) ; vents régionaux ; « vents de secteur X à Y de force N » ; accords
  féminins ; lignes abîmées signalées ; heure illisible.
* **Fin de carte par perte de structure** (`dsp/chart_end.py`, nouveau) : corrélation entre lignes lissées, médiane
  sur 100 lignes ; 1 min de bruit au-delà de 60 % de la durée normale ; queue de bruit retirée. Vérifié en rejouant
  les cartes réelles du 20/11 : fin trouvée à L.1440 et L.1297, cartes complètes non touchées.
* **Phasage en cours de carte** : 40 lignes (20 s) avec impulsion immobile (± 3 %) au lieu de 6.
* **Carte partielle** : START reçu mais moins de la moitié de la durée normale.
* **Règle de base** (`hybrid/scheduler.py`) : `LOW_RELIABILITY_PCT = 40` ; une carte en cours ne cède la place que
  sous ce seuil (mesuré sur au moins 2 min). Seuil proposé, à valider par F4NMK.
* **Radio** (`radio/rf_verify.py`) : une lecture si déjà conforme ; contrôle léger (mode, P.AMP de référence,
  surcharge, fréquence) sur une bande vérifiée depuis moins de 30 min. Contrôles WEFAX espacés 8 / 16 / 32 min ;
  pas de contrôle dans les 5 min qui suivent l'heure d'une carte.
* **Fréquences RTTY DWD** vérifiées : 147,3 / 4583 / 7646 / 10100,8 / 11039 / 14467,3 kHz conformes au programme DWD
  et à l'annonce « CQ DE DDH47 DDH9 DDH8 FREQUENCIES 147.3 11039 14467.3 KHZ ». Programme 1 (anglais) : DDK2, DDH7,
  DDK9 ; programme 2 (allemand) : DDH47, DDH9, DDH8.
* **Bouton « Stations »** (`app/layout.py`, `app/reception_plan.py`, `hybrid/arbiter.py`) : choix gardé jusqu'à la
  fin de la carte suivante ou 45 min ; « Rendre la main à l'automatique ».
* **Arborescence** (`storage/layout.py`, nouveau) : `cartes/` (carte + fiche), `cartes/partielles/`,
  `cartes/details/` (images techniques, registres), `bulletins/` (original + traduction), `bulletins/details/`,
  `mes_bulletins/`, `journaux/`, `audio/` ; anciens noms toujours lus ; brouillon dans `<opérateur>/brouillons`,
  logo avec le profil, plus de copie de `preferences.json` par jour ; `outils/reorganiser_archives.py`.
* **Aide** : rubriques « Bouton Stations » et arborescence 2.11.0.
* **Interface Qt / QML** : non faite dans cette version (réécriture complète de l'interface) ; la séparation
  cœur / interface, préalable, se poursuit (`storage/layout.py`, `dsp/chart_end.py` sont sans Tk).

# Version 2.10.0 (19/11/2026) — fiabilité, prévision 3-6 h, horloge UTC, guide illustré

## Constaté sur la station (2.9.8, 19:20 → 20:40 UTC)
* Aucune carte en 1 h 20 : à la tombée de la nuit, seule une raie à ≈ 1 900 Hz sur 7 880 et 8 040 kHz, sans
  modulation WEFAX (scans « 1900 à confirmer ») ; cartes DWD de 19:13 / 19:26 / 19:39 non vues.
* 20:01 UTC : retour sur DDK6 13 882,5 kHz (fréquence de jour) parce que c'était la dernière fréquence mesurée.
* 19:38 UTC : « Brouillon non sauvé : PermissionError(13, 'Accès refusé') » (fichier tenu par un autre programme).
* 19:23 → 20:40 UTC : la carte téléchargée sur le site de la DWD restait affichée à la place de la feuille de
  réception, sans bandeau ; un échec de téléchargement aurait affiché une carte de TEST fabriquée.
* Dossiers des versions précédentes supprimés sur le PC : chaque version gardait ses données dans son propre
  dossier ; les archives de la journée et la configuration ont disparu avec eux.

## Corrections et nouveautés
* **Racine de données commune** (`storage/portable.py`) : `<dossier parent>/StationWEFAXPro` quand le programme
  est dans un dossier `station_wefax_pro_X.Y.Z` ; reprise (copie) de la configuration, des profils et des
  réceptions d'hier et d'aujourd'hui de la version précédente, index des réceptions reconstruit, ligne au journal.
* **Écritures sous Windows** (`storage/atomic.py`) : remplacement retenté 6 fois (≈ 1 s) si le fichier est verrouillé ;
  brouillon du bulletin écrit seulement s'il a changé.
* **Choix de fréquence la nuit** (`hybrid/arbiter.py`) : sans émission reconnue ni station vue forte sur le spectre,
  fréquence adaptée à l'heure (période JOUR / NUIT, bonus de propagation) au lieu de la dernière mesurée.
* **Carte Web** (`app/weather_desk.py`) : affichée en consultation (bandeau, retour au direct), feuille radio intacte,
  rien n'est tenté si l'accès Internet est coupé, jamais de carte fabriquée en cas d'échec.
* **Situation actuelle et prévision 3-6 h** (`weather/nowcast.py`, nouveau) : faits datés (SYNOP / SHIP proches,
  observation de l'opérateur, prévision en vigueur, dernière analyse), prévision reçue pour la fenêtre (texte, GRIB,
  avis de coup de vent), estimation (évolution du vent, tendance barométrique en classes des bulletins marins),
  niveau d'attention et **indice de fiabilité** détaillé point par point (fraîcheur, distance, accord des sources,
  lisibilité ; plafonné avec une seule source ; 0 % sans donnée). Dans le rapport 1 clic, la fenêtre Météo & bulletin
  et sur le bouton « Météo & bulletin » (couleur du niveau, recalcul toutes les 10 min hors de l'interface).
* **Observation de l'opérateur** : tendance sur 3 h en classes chiffrées, direction (8 secteurs), force Beaufort,
  état de la mer (Douglas), listes non modifiables (plus de saisie libre ambiguë).
* **Fiches des cartes** : `utc_debut`, `programme_code`, `programme` (carte du programme reconnue à l'heure de début).
* **Horloge UTC** (`ui/vfo_display.py`) : 7 segments bleu pâle entre les puces et le S-mètre, HH:MM:SS ou HH:MM selon
  la place, seule redessinée chaque seconde.
* **Bandeau « Consultation »** : nom du fichier seulement ; bouton « ⟲ Revenir au direct » toujours entier.
* **Performances** (réception simulée de 340 lignes, temps de calcul cumulé) : 27,0 s → 12,7 s.
  Liste des stations : polices de mesure à part, rien recalculé sans changement (11,3 s → 0,2 s) ; bargraphes :
  redessinés seulement s'ils changent, polices en cache (4,1 → 1,5 s) ; cartouche : police et logo en cache ;
  détection START / STOP : 38 fréquences en un produit matriciel (2,0 → 0,2 s) ; GRIB : distances vectorisées.
* **Aide** : rubriques « Situation actuelle et prévision à 3-6 h », « Horloge UTC », « Où sont rangées les données » ;
  menu Aide › **Guide illustré (français / English)** (`docs/Guide_Station_WEFAX_PRO.html`, hors ligne).
* Outils : `outils/captures.py` (captures des fenêtres sans poste), `outils/construire_guide.py` (guide autonome).

## Vérifications
* Autotests 2.10.0 : toutes les commandes des menus (47 entrées), situation et prévision 3-6 h (6), racine commune,
  écritures verrouillées, fréquence de nuit, carte Web, horloge (7) ; batterie complète 195/195.
* Captures des fenêtres relues ; guide rendu dans un navigateur (français et anglais).
* Non vérifié en réel à ce stade : reprise des données sur le PC de F4NMK (sera vue au premier démarrage),
  IC-7300 et Yaesu (simulateur seulement, comme avant).

# Version 2.9.8 (19/11/2026) — une carte sans son haut n'est pas une carte complète

## Constaté sur la station (2.9.6)
* Carte GYA H+48 de 17:24 reprise en cours de route à 17:26:49 (retour du RTTY) : 1 016 lignes sans START,
  haut manquant, rangée parmi les cartes car au-dessus du seuil de 55 %.

## Correction (décision F4NMK du 19/11 : « les cartes doivent être complètes »)
* Sans START ni phasage, une carte n'est rangée parmi les cartes que si elle a au moins 92 % de la longueur d'une
  carte (≈ 1 150 lignes : START manqué par fading alors que le poste écoutait déjà). Sinon : `cartes_partielles`,
  journal « haut de carte manquant ».
* Nouveau champ `debut_recu` (START ou phasage reçu) dans le JSON de chaque carte.
* Analyse de surface dont le START vient d'arriver (aucune ligne encore tracée) : plus de départ vers un
  bulletin RTTY. Le 19/11 à 18:00:07, START de l'analyse DWD reçu à 18:00:02, départ vers l'avis de 18:00 puis
  retour à 18:00:22 (avis coupé à 85 caractères, deux changements de fréquence). La garde « analyse imminente »
  couvre maintenant jusqu'à 60 s après l'heure.
* P.AMP automatique : aucun essai de montée quand le SNR reste confortable (≥ seuil + 10 dB). Le 19/11 à 18:00:53,
  essai de P.AMP 2 à 31,4 dB de SNR sur DDK3 : −23,8 dB pendant l'essai, image marquée pour rien.

## Vérifications
* Autotest « 2.9.5 » adapté (1 016 lignes sans START → partielle ; 1 200 lignes sans START → carte) ; autotest
  « 2.9.8 » (2 vérifications) ; batterie complète 179/179.

# Version 2.9.7 (19/11/2026) — cadre Northwood, bulletin entamé, faux gain du P.AMP

## Constaté sur la station (2.9.6 lancée à 17:00 UTC)
* Report du changement de famille efficace : contrôle de GYA reporté de 17:08 à 17:10:30, arrivée sur GYA3 à
  17:10:53, carte de 17:12 reçue entière (START → STOP, 1 319 lignes, 99,8 % exploitables).
* Cette carte est complète mais **mal coupée** : ses 82 derniers px (bord droit) sont à gauche de son trait de
  cadre. La colonne 0 est du dessin, continu avec la dernière colonne. Les cartes DWD du matin commencent par une
  marge blanche : non concernées.
* À 17:23, départ vers l'avis aux navigateurs de 17:15 (DDK9, propagation mesurée 18 min plus tôt) : 3 min de
  texte surtout illisible, rien d'archivé, et le début de la carte GYA de 17:24 (prévision H+48) perdu.
* À 17:30, « P.AMP 2 gardé : SNR 0,0 → 9,6 dB » pendant la carte, alors que la référence était à 11,1 dB et que
  les essais de 17:12 et 17:19 donnaient +0,2 et +0,3 dB : c'était la fin d'un fading.
* Pente propre à Northwood : −0,06 px/ligne (DWD : 0). Les cartes sauvegardées sont redressées (trait de cadre
  vertical à 1 px près) ; seul le tracé en direct reste penché (non corrigé dans cette version).

## Corrections
* Sauvegarde d'une carte : si un trait de cadre net et vertical se trouve dans les 8 % de gauche (pente
  compensée) avec du dessin à sa gauche, la carte est tournée horizontalement pour que ce trait soit au bord
  gauche (ligne « 📐 Bord droit replié à gauche du cadre … » au journal).
* Bulletin RTTY (hors NAVTEX) commencé depuis plus de 5 min et carte non rediffusée de la station écoutée
  dans les 3 min : on reste pour la carte ; le bulletin est repris après le STOP s'il est encore dû.
* P.AMP automatique : un gain de plus de 6 dB après un essai inutile dans les 30 dernières minutes (même mode)
  n'est pas attribué au préampli. Pendant une carte, le cran reste jusqu'au STOP (pas de commutation de plus sur
  l'image) puis redescend normalement ; hors carte, retour immédiat au cran précédent.

## Vérifications
* Détecteur de cadre essayé sur les cartes réelles du 19/11 (lecture seule) : GYA3 17:12 → 82 px, carte GYA en
  cours → trouvé ; 8 cartes DWD du matin → aucun déclenchement.
* Autotest « 2.9.7 » (4 vérifications) ; batterie complète 177/177.

# Version 2.9.6 (19/11/2026) — une carte prise en cours de route cède la place à la carte DWD

## Constaté sur la station (2.9.5 lancée à 12:48 UTC)
* Au démarrage, le contrôle a retenu Northwood (carte en cours, modulation reconnue) et le poste y est arrivé
  au milieu d'une carte (aucun START) ; la règle « carte en cours jamais interrompue » l'y a gardé pendant la
  carte DWD de 12:56 (rediffusion, sans conséquence ce jour-là).

## Corrections
* Carte d'une autre famille prise sans START : elle cède la place à une carte de la famille de référence qui
  commence dans les 2 min (jamais pour une rediffusion, jamais une carte prise depuis son START). Elle est
  archivée avant le changement de fréquence (fragment ou carte selon sa longueur).

## Vérifications
* Autotest « 2.9.5 » complété (règle de cession) ; batterie complète 173/173.

# Version 2.9.5 (19/11/2026) — cartes complètes

## Constaté (remarque de F4NMK du 19/11 à 13:25 : « certaines cartes sont tronquées »)
* Les cartes DWD reçues depuis leur START (07:17, 07:43, 08:04, 08:17, 10:50…) sont **entières** : ≈ 1 300 lignes,
  marges blanches à gauche et à droite, cadre inférieur sur la dernière ligne (le traitement d'image l'affaiblit,
  d'où l'impression d'une coupe sous « © Deutscher Wetterdienst »).
* Les cartes réellement tronquées étaient des **cartes prises en cours de route**, rangées comme des cartes :
  07:04 (505 lignes : le poste était sur le NAVTEX jusqu'à 07:11) et Northwood vue à 11:57 (arrivée au milieu
  de la carte lors du passage DWD → Northwood à 11:56).
* Les captures d'écran prises pendant les contrôles montrent des cartes **en cours de tracé** (haut seulement).

## Corrections
* Fragment = carte sans START (ni phasage en début de feuille) et de moins de 55 % d'une carte (≈ 690 lignes) :
  rangé dans `cartes_partielles` (non indexé parmi les cartes), « Dernière carte » garde la dernière carte
  complète, ligne « 🧩 Carte prise en cours de route … » au journal. Une carte presque entière reste une carte.
* Un phasage reçu en tout début de feuille compte comme le début de la carte.
* Changement de famille lors du contrôle « 8 min sans carte » : reporté pour arriver 90 s avant l'heure de la
  carte suivante de la nouvelle famille (ligne « ⏳ Contrôle de … reporté »).

## Vérifications
* Autotest « 2.9.5 » (5 vérifications) ; batterie complète 172/172 ; tests de relecture « prise en cours de route » inchangés.

# Version 2.9.4 (19/11/2026) — documents officiels réels, installation sur la station

## Constaté sur la station (2.9.3 lancée à 10:01 UTC)
* Les deux documents ont été téléchargés au démarrage. **dwd.de** a renvoyé une page HTML (47 Ko) et non le PDF :
  l'adresse exige « ?__blob=publicationFile&v=1 » (adresse donnée par le document NOAA lui-même).
* **NOAA** (1,5 Mo, texte extrait par l'extracteur intégré) : la comparaison « heures au fil du texte » se
  trompait. DWD : heures de référence (00.00, 03.00, 06.00…) et plages de phonie comptées comme des cartes.
  Northwood : la suppression des « années » effaçait les heures 19:00-20:48, et la date « Jan 05, / 2022 »
  coupée sur deux lignes n'était pas reconnue. Rien n'avait été accepté : aucune conséquence sur la réception.
* Le double-clic sur `station_wefax_pro.py` lance Python 3.14, dépourvu de numpy / OpenCV : l'application
  s'arrête aussitôt. La station tourne avec Python 3.13.

## Corrections
* Lecture structurée des tableaux : DWD (« HH.MM », 120 / 576, IOC, heure de référence, intitulé ; phonie
  écartée) et Northwood (deux colonnes, intitulé puis heure, créneaux vides ignorés). Sur le document NOAA réel :
  DWD 48 cartes et Northwood 102 cartes, **conformes** au programme intégré, dates d'information reconnues.
  Sans tableau reconnu : aucune proposition de modification (ouvrir le document).
* Adresse du PDF DWD corrigée, y compris dans `sources_officielles.json` déjà écrit par la 2.9.3 ; page HTML
  reçue : le lien PDF du même site est suivi une fois.
* PDF du DWD lui-même (30 Ko, téléchargé par la station à 11:48 UTC) : cellules séparées par « x-none » et
  « 120 / 576 » d'un seul tenant, désormais reconnus ; ses 48 cartes sont conformes au programme intégré.
* Les heures proposées portent l'intitulé du document (« Carte au programme officiel : … »).
* Programme Northwood reconstruit depuis le document réel : heure de référence de chaque produit ; la première
  analyse 00Z (02:36), 06Z (09:00), 12Z (14:36) et 18Z (21:00) est prioritaire, les suivantes sont des
  rediffusions (elles ne coupent qu'un bulletin déjà reçu).
* `lancer_station_wefax_2.9.4.bat` : lancement avec Python 3.13.

## Vérifications
* Autotest « 2.9.4 » (8 vérifications) ; batterie complète 167/167 ; « 2.9.2 » adapté à la mise en page réelle ; analyse des documents réels
  téléchargés par la station : DWD et Northwood conformes.

# Version 2.9.3 (19/11/2026) — session réelle du 19/11 (2.9.1, 06:25-09:31 UTC) et enregistrement de 06:43

## Ce que montrent le journal et l'enregistrement
* **Cartes reçues, lisibles** (DDK3, fiabilité 99 %) : 07:04 température 850 hPa (prise en cours), 07:17 H+36,
  07:43 H+60, 08:04 H+84, 08:17 H+108. Intitulés conformes au programme intégré.
* **Créneaux sans START** alors que DDK3 était fort (veille spectrale +29 à +54) : 07:30 (H+48), 08:30 et
  08:42 (vagues). Non émis ou START manqué : impossible à trancher sur une matinée → relevé du programme
  observé (ci-dessous).
* **Athènes** : bascule à 08:43, « Qualité déjà optimale sur SVJ4 (79 %) — Scan évité » calculé sur l'ancienne
  station (DDK3) ; contrôles de 08:51, 09:03 et 09:11 : aucune structure WEFAX (rang 0), mais le poste est resté
  sur Athènes → cartes DWD de 08:54, 09:06, 09:30, 09:45… perdues. Après le bulletin de 09:00, retour sur SVJ4B.
* **P.AMP automatique** : changements sans aucune ligne au journal après 07:21 (liste d'événements plafonnée à
  20 : l'appelant ne voyait plus les nouveaux).
* **NAVTEX** (07:54-08:01 sur 518 kHz, 09:19-09:30 sur 490 kHz) : aucun caractère. L'enregistrement de 06:43
  (518 kHz de 06:49 à 07:00, 490 kHz de 07:00 à 07:01) ne contient que du bruit large bande parfaitement plat,
  sans aucune raie : pas même une FSK faible. S-mètre S9+8 à S9+10 en P.AMP OFF : bruit local probable en
  ondes moyennes ou antenne inadaptée à 518/490 kHz (à vérifier sur la station).
* **Enregistrement, partie WEFAX (06:43-06:49, DDK3)** : porteuse de repos à 1475 Hz (noir, accord −25 Hz),
  aucune carte (06:38 « tempêtes tropicales » non émise). Une raie à 1895 Hz entourée d'un peigne espacé
  d'environ 125 Hz y est présente, comme le 18/11 sur 8040 kHz (« porteuse de Northwood ») : la même raie
  audio sur deux fréquences différentes désigne plutôt une source côté réception (poste, PC, USB) qu'un
  émetteur. L'essai « antenne débranchée » reste le moyen de trancher.

## Corrections
* **Analyse de surface prioritaire sur tout bulletin** (décision F4NMK du 19/11) : elle interrompt aussi un avis
  RTTY et un créneau NAVTEX, et aucun bulletin n'est commencé à moins de 3 min de son heure. Un avis n'est
  interrompu par aucune autre carte.
* **Athènes conditionnelle** : contrôle forcé à l'arrivée (plus de « Scan évité » sur un indice périmé) ; rang < 2
  → retour à la famille de référence (DWD) et nouvel essai 30 min plus tard ; pas de départ vers Athènes à moins
  de 3 min d'une carte DWD ; fin du créneau : retour sur la meilleure fréquence DWD (et non plus Northwood).
  Contrôle forcé aussi au retour d'Athènes et avant une carte DWD (GO_FAMILY).
* **Journal du P.AMP automatique** : compteur total d'événements, chaque changement est de nouveau journalisé.
* **Programme observé** (`hybrid/observed_programme.py`, `configuration/programme_observe.json`) : START rattaché
  à l'heure du programme (±4 min) ; créneau « muet » si le poste écoutait la famille avec un bon signal, sans
  carte en cours, sans START dans les 4 min (ligne « 🗓️ [PROGRAMME OBSERVÉ] ») ; muet 3 jours et jamais reçu →
  « à vérifier » dans la fenêtre des sources officielles. Rien n'est retiré du programme automatiquement.
* Ligne d'écoute NAVTEX : nom de l'émetteur attendu (« NAVTEX La Maddalena (I) » au lieu de « NAVTEX-FR »).
* Autotest 2.9.0 : la règle « un avis n'est jamais interrompu » est remplacée par la décision du 19/11.

## Reste à confirmer sur la station
* Athènes : retour au DWD dans la minute qui suit un contrôle sans modulation (journal « 🏛️ Athènes non
  identifiée … »). Programme observé : premières lignes « muet » attendues à 07:30, 08:30, 08:42 si le constat
  se répète. Toutes les corrections 2.9.2 et 2.9.3 n'ont été testées qu'au simulateur.

## Vérifications
* Autotest « 2.9.3 » (9 vérifications) ; batterie complète 158/158.

# Version 2.9.2 (19/11/2026) — sources officielles sans dépendre d'Internet, stations texte en sommeil, consultation

## Analyse du 18/11 au soir et du 19/11 au matin (« je ne reçois plus de carte »)
* **Pas de régression de réception en 2.9.1** : le 19/11 (démarrage 06:25 UTC), les cartes DWD sont reçues et
  lisibles (07:04 température 850 hPa, STOP 07:15:25, nouvelle carte à 07:17). Le 18/11 au soir (2.9.0), le
  poste était resté sur Northwood (porteuse sans modulation) : corrigé en 2.9.1.
* **Cartes perdues le 19/11** : écoute NAVTEX de 06:49 à 07:11 (La Maddalena R, La Garde S : aucune FSK, Mark et
  Space au même niveau) pendant les cartes DWD de 06:51 et 07:04 → stations texte optionnelles et mise en
  sommeil (ci-dessous), La Garde désactivée par défaut.
* **Carte en réception masquée** vers 07:17-07:19 : l'écran montrait la carte précédente (« Dernière carte »)
  pendant que la nouvelle se traçait ; l'étiquette « Consultation » est masquée depuis la 2.8 → bandeau.
* **P.AMP auto** : oscillation 1 ↔ 2 toutes les 30 à 40 s pendant les cartes (gains de +2,2 dB, S9+9).
* **Retour du RTTY à 06:33** : QSY vers DDK6 (ancienne mesure) alors que DDK3 était fort sur le spectre.

## Programmes par les sources officielles, autonomie totale hors ligne
* Nouveau module `hybrid/official_sources.py` : registre modifiable `configuration/sources_officielles.json`
  (DWD broadcast_fax_102020.pdf, NOAA rfax.pdf ; https uniquement), téléchargement COMPLET dans un fil séparé
  (délai de connexion 10 s, délai total 90 s, 12 Mo au plus), conservation dans `configuration/sources`
  (date, taille, SHA-256, texte extrait), lecture du PDF (pypdf s'il est installé, sinon extracteur intégré),
  relevé des heures de chaque station et de la date « INFORMATION DATED », comparaison avec le programme
  utilisé : conforme / différences / texte peu exploitable.
* Rien n'est modifié sans l'opérateur : fenêtre « Programmes : sources officielles » (menu Bulletins et menu
  hybride) avec Accepter / Refuser / Ouvrir le document. Programme accepté conservé dans
  `configuration/programmes_acceptes.json` et utilisé ensuite hors ligne (prime sur les copies locales).
* **Hors ligne** : aucun blocage, aucune fenêtre ; une seule ligne « 📴 [SOURCES] Internet non joignable … la
  réception continue normalement, sans Internet ». L'ancien téléchargement partiel (256 Ko, document jamais lu)
  et le registre `registre_horaires_web.json` sont remplacés.
* **Programme Northwood** refait d'après la NOAA (information du 05/01/2022) : 102 cartes, une toutes les 12 min
  (l'ancienne table de 12 cartes n'était pas sourcée et est remplacée sur disque). Les analyses sans heure de
  référence publiée sont traitées comme des rediffusions (elles ne coupent pas un bulletin non reçu) ; la carte
  d'avis de coup de vent est prioritaire.
* Libellé DWD de 07:04 corrigé : température 850 hPa (et humidité 700 hPa selon la NOAA).

## Stations NAVTEX / RTTY optionnelles (`hybrid/text_station_health.py`)
* Activation par station dans Réglages › Plan de réception (La Maddalena R/I, Cabo la Nao X, La Garde W/S,
  programmes RTTY 1 et 2 du DWD), état affiché et bouton Réactiver.
* Créneau écouté jusqu'au bout sans 40 caractères = échec (créneau écourté non compté ; le texte d'un créneau
  précédent ne compte plus). 3 échecs (NAVTEX) ou 5 (RTTY) → sommeil, nouvel essai toutes les 24 h (NAVTEX) ou
  6 h (RTTY), réactivation à la première réception. La Garde W/S désactivée par défaut (OHI 2023-2024).

## Fiabilité
* **Consultation** (« Dernière carte » ou archive) : bandeau orange sur l'image avec « Revenir au direct » ;
  retour automatique au direct après 90 s sans action si une carte est en réception (et toujours au START
  d'une nouvelle carte). « Réception directe » efface aussi l'état de consultation.
* **P.AMP auto pendant une carte** : au plus un essai toutes les 3 min (après 3 mesures en fading), cran gardé
  seulement pour +3 dB, aucune descente avant la fin de la carte.
* **Retour aux cartes** : une station de la famille vue forte sur le spectre (≤ 5 min) l'emporte sur une mesure
  de propagation plus ancienne ou sans émission reconnue ; la raison est notée au journal.
* Aides mises à jour : sources officielles, fonctionnement sans Internet, stations texte, priorités, consultation,
  Winlink / VARA (réglages à faire soi-même : DATA MOD, carte son, Radio Setup, ALC / USB MOD Level / Drive).

## Reste à confirmer sur la station
* Téléchargement réel des deux PDF depuis le PC (non testable ici : l'accès à dwd.de et weather.gov est bloqué
  dans mon environnement) et qualité de l'extraction du texte sur les vrais documents : si le texte est peu
  exploitable, la fenêtre le dit et propose d'ouvrir le document, sans rien modifier.
* Programme Northwood : sa réception au Cannet reste à démontrer (le 18/11, porteuse sans modulation).
* Bandeau de consultation, P.AMP calme et mise en sommeil NAVTEX : testés au simulateur seulement.
* Réglages Winlink / VARA de l'aide : à vérifier sur le poste (ALC et puissance sous les yeux).

## Vérifications
* Autotest « 2.9.2 » (19 vérifications) ; batterie complète 149/149 : table Northwood, priorités, PDF officiel simulé (extraction, dates,
  différences), démarrage sans réseau non bloquant, coupe-circuit, téléchargement simulé, Accepter / Refuser,
  rechargement hors ligne, stations en sommeil puis réactivées, bandeau et retour au direct, P.AMP pendant une
  carte, choix de la fréquence au retour du RTTY, aides.

# Version 2.9.1 (18/11/2026) — retour au DWD selon le programme (aucune carte reçue le 18/11 au soir)

## Analyse de la soirée du 18/11 (2.9.0, 20:43-21:31 UTC) et de l'enregistrement GYA2 de 25 min
* **Logiciel** : au démarrage (20:44) le DWD était dans un trou de son programme (rien entre 19:51 et 21:00) ;
  le scan n'a trouvé aucune modulation WEFAX, et une **porteuse fixe à 1900 Hz sur 8040 kHz** (rang 1) a
  envoyé le poste sur Northwood. Les contrôles « 8 min sans carte » ne scannaient ensuite que Northwood :
  **le poste n'est jamais revenu au DWD**, cartes de 21:00, 21:15 et 21:36 manquées, alors que la veille
  spectrale voyait DDK3 « net » (+13 à +17) à plusieurs reprises. À 21:00:00, un contrôle des fréquences est
  même parti à la seconde où une carte était prévue.
* **Signal** : l'enregistrement (20:56-21:21) ne contient aucune modulation WEFAX. 4610 kHz (20:56-21:00) :
  bruit seul ; 8040 kHz (21:00-21:19) : porteuse fixe à 1895 Hz, 13 à 17 dB au-dessus du bruit, accompagnée d'un
  peigne de raies espacées d'environ 125 Hz, sans modulation (ni blanc 2300 Hz, ni noir 1500 Hz, ni START 300 Hz, ni STOP 450 Hz) ; analyse hors ligne :
  aucun START, phasage ou STOP, image de bruit. Northwood n'a donc pas été reçu, alors que son programme
  (NOAA, janvier 2022) prévoit une carte toutes les 12 min sur 4610 et 8040 kHz.
* La veille spectrale corrigée en 2.9.0 **fonctionne sur le poste réel** (premier balayage à 20:44:44).
* NAVTEX 490 kHz (21:19-21:29) : Mark et Space au même niveau (+9 dB) = bruit, pas de FSK.
* L'enregistrement était étiqueté « GYA2 » alors que le poste est passé sur GYA3 puis sur NAVTEX 490 kHz.

## Corrections
* **Famille de référence DWD** (`PREFERRED_WEFAX_FAMILY`, seul programme intégré vérifié) :
  * 2 min avant l'heure d'une carte DWD, si le poste est sur une autre famille (hors créneau d'Athènes),
    retour sur la meilleure fréquence DWD puis contrôle rapide du DWD (« GO_FAMILY ») ;
  * « 8 min sans carte » : contrôle du DWD quand une carte DWD est en cours ou prévue dans les 30 min, même
    depuis Northwood ; dans un trou du programme DWD (nuit 22:12-04:30), contrôle de Northwood ;
  * fin de scan sans aucune modulation WEFAX (rang < 2) : une simple porteuse sur une autre famille ne fait
    plus quitter le DWD quand une carte DWD est au programme (ligne « SCAN_PREFERENCE » au journal).
* **Pas de contrôle des fréquences** dans les 2 min qui suivent l'heure d'une carte prévue.
* **Enregistrement** : chaque changement de fréquence pendant l'enregistrement est noté dans le `.json`
  (`changements` : instant, station, fréquence, mode).

## Reste à confirmer sur la station
* Retour automatique au DWD avant 21:00 / 22:00 (journal : « 🗓️ Carte DWD prévue à … : retour de GYA vers DWD »).
* Northwood : porteuse fixe sur 8040 kHz = émetteur sans modulation ou perturbation locale ? Essai simple :
  débrancher l'antenne ; si la raie à 1895 Hz reste, elle est produite localement (PC, alimentation, USB).
* Programme de Northwood dans le logiciel (12 créneaux) non conforme au programme publié (une carte toutes
  les 12 min) : à refaire avec la mise à jour des programmes officiels (version suivante, en attente du Go).

## Vérifications
* Autotest « 2.9.1 » : retour au DWD à 20:58:30 (et pas à 20:50, ni sur Athènes, ni déjà sur DWD), contrôle
  reporté après l'heure d'une carte, famille contrôlée (DWD / Northwood selon le programme), porteuse fixe
  écartée en fin de scan, changement de fréquence noté dans l'enregistrement.

# Version 2.9.0 (18/11/2026) — programme DWD réel, carte prioritaire, veille spectrale réparée, affichage

## Audit de la soirée du 18/11 (journaux 2.8.8 de 18:03 à 19:30 et 2.8.9 de 19:29 à 19:46, poste réel)
* **Programme des cartes DWD faux** : la table intégrée ne correspondait pas aux émissions. Programme publié
  (NOAA, information du 24/07/2024, d'après le plan DWD 10/2020) : 18:00 analyse, 18:21, 18:34 H+36,
  18:47 H+48, 19:00 H+84, 19:13 / 19:26 / 19:39 vagues, phonie 19:55-20:35, 21:00, 21:15, 21:36, 22:00.
  Correction de l'audit 2.8.9 : la « FSXX48 de 18:30 perdue » était la prévision H+48 de **18:47**, perdue
  parce que le poste est parti à 18:49:13 sur le NAVTEX de 18:50 (il n'a repris que les 72 dernières lignes
  à 19:01) ; la carte « en cours à 19:01 » était la fin de cette H+48, et celle de 19:11-19:15 la H+84.
* **Cartes non reconnues après un scan de contrôle** : de 18:35 à 18:49 (2.8.8) puis de 19:29 à 19:46
  (2.8.9), DDK3 émettait (S9, modulation vue au scan) mais ni START (18:47, 19:39) ni carte en cours
  n'ont été détectés ; après un retour direct du RTTY la carte était reconnue en 4 s (19:01:18, 19:11:04).
  **Non reproduit au simulateur** (START, phasage et STOP détectés après un scan comme après un retour du
  RTTY) : cause encore inconnue, un enregistrement audio (⏺ REC) autour d'une carte est nécessaire.
* **NAVTEX** : aucun caractère et aucune ligne d'état de 18:49 à 19:01 (518 kHz) et de 19:02 à 19:11
  (490 kHz). Le 18/11 à 20:01 le poste affichait sur 518 kHz P.AMP OFF (réglage mémorisé par bande dans
  l'IC-705), S9+7 dB et 19 % de fiabilité. Cause encore inconnue (bruit local en ondes moyennes, antenne,
  émission absente ?) : pas d'enregistrement audio de ces créneaux.
* **Veille spectrale** : l'IC-705 envoyait bien son spectre, au format prévu (en-tête : centre 7 878,1 kHz,
  ±250 kHz, 11 trames ; 50 points par trame), mais les trames coupées entre deux lectures du port série
  étaient perdues : aucun balayage complet, puis arrêt avec un message accusant à tort le poste.
* **Régressions** : Aide › À propos invisible sur le poste multi-écran (position ramenée dans l'écran
  principal) ; bulle d'aide de « Démarrer en auto » affichée sur un autre écran ; méthode
  `_return_to_live_rx_view` appelée mais absente (branche inactive : le retour automatique à la vue en
  direct ne fonctionnait pas).
* **Affichage** (captures de F4NMK) : en NAVTEX, « SITOR-B 100 Bd · 170 Hz » chevauchait « NAVTEX-INT » ;
  la ligne « Ensuite : » revenait à la ligne au milieu d'un bulletin et ne citait pas les cartes.
* **Messages trompeurs** : « Fréquences à jour… Horaires vérifiés » alors que le document en ligne est
  seulement téléchargé ; « Flux Audio USB connecté » annoncé pour le micro du PC (19:32:38).
* **Scan** : le P.AMP mémorisé par bande (0 sur 2,6 / 3,8 / 4,5 / 4,6 MHz, 1 ailleurs) faussait la
  comparaison des fréquences.

## Corrections
* **Programme DWD** (`core/schedules.py`) refait (48 cartes) ; une copie locale d'une autre révision
  (`configuration/horaires_wefax_rtty_officiels.json`, `programmes_wefax.json` du profil) est remplacée au
  chargement pour la famille DWD, les autres familles enregistrées sont conservées.
* **Carte prioritaire contre bulletin RTTY** (règle validée par F4NMK) :
  * analyse de surface (situation présente, isobares) : interrompt une prévision RTTY ; dans les 3 min qui
    précèdent une analyse, un bulletin non urgent attend la fin de la carte ;
  * prévision de pression de surface ≤ 48 h, rediffusion d'analyse : n'interrompt une prévision que si
    celle-ci a été reçue en entier dans les 12 dernières heures (`configuration/bulletins_recus.json`) ;
  * avis (coup de vent, tempête) : jamais interrompu ; NAVTEX et écoute choisie par l'opérateur : jamais ;
  * on rejoint la carte 45 s avant son heure (START puis phasage).
* **Contrôle « 8 min sans carte »** reporté quand une carte est prévue dans les 3 min.
* **Scans : P.AMP 1** imposé pendant toutes les mesures ; la protection contre la surcharge (P.AMP 0 puis
  atténuateur) reste prioritaire.
* **Veille spectrale** : octets recollés d'une lecture à l'autre (`FrameStream`), seule une trame terminée
  par FD est analysée ; balayage entièrement à zéro écarté (on attend le suivant) ; message d'arrêt selon
  ce qui est reçu (octets mais format inattendu / aucune donnée) ; `_scope_cmd` refuse toute commande
  autre que 27 xx (garde-fou d'émission).
* **Fenêtres** : « À propos » et bulles d'aide placées par rapport à la fenêtre principale
  (`ui/placement.py`), coordonnées négatives acceptées ; « À propos » passée au premier plan.
* **Vue directe** : une archive consultée reste affichée ; dès qu'une nouvelle carte a commencé et compte
  5 lignes, retour automatique à la vue en direct.
* **Afficheur du poste** : l'indicatif commence après le texte de service ; nom de station raccourci
  avant le S-mètre. **Ligne « Ensuite »** : prochaines cartes et bulletins mêlés dans l'ordre des heures,
  éléments entiers sur deux lignes au plus (`ui/text_fit.py`).
* **Journal** : pendant une écoute texte silencieuse, une ligne par minute (« 📡 Écoute NAVTEX-INT 518.0
  kHz : aucune FSK 170 Hz reconnue (Mark … dB · Space … dB) · 0 car. · P.AMP OFF · S-mètre … ») ; entrée
  audio nommée avec son interface Windows et avertissement si ce n'est pas l'entrée du poste ; WEB_SYNC :
  « le document en ligne n'est pas lu automatiquement » (alerte si le document a changé).

## Reste à confirmer sur la station
* Veille spectrale : ligne « 🔭 Veille spectrale ±250 kHz autour de … » avec DDH7 / Northwood / Athènes.
* « À propos » et bulles d'aide sur l'écran PL2480H (cause multi-écran déduite, pas observée directement).
* Règle carte prioritaire, P.AMP 1 au scan, contrôle reporté : vérifiés au simulateur seulement.
* Programme DWD : à comparer à la carte « programme d'émission » diffusée par le DWD à 14:25 et 14:45 UTC.
* Cartes non reconnues après un scan et NAVTEX muet : causes inconnues, enregistrements nécessaires.

## Vérifications
* Autotest « 2.9.0 » : placement multi-écran, À propos, méthodes appelées toutes définies, retour à la vue
  directe, trames réelles du 18/11 coupées à toutes les positions, octets par morceaux et balayage vide,
  garde-fou 27 xx, message d'arrêt, programme DWD et mise à niveau des fichiers locaux, règle de priorité
  (analyse, prévision ≤ 48 h reçue ou non, avis, vagues, analyse imminente), contrôle reporté, bulletins
  reçus, P.AMP de référence et surcharge, entrée audio, ligne d'état NAVTEX, afficheur NAVTEX, ligne
  « Ensuite ».

# Version 2.8.9 (18/11/2026) — bascules WEFAX ⇄ RTTY fiabilisées, veille spectrale

## Audit de la soirée du 18/11 (journal de la 2.8.8 sur le poste de l'opérateur)
* 18:04 bascule en RTTY pour la « Prévision 5 jours Atlantique Est » (DDH7, 78 %) : correcte.
* 18:05:15 NNNN de la note de service qui précède le bulletin : correctement ignoré.
* 18:33:33 NNNN du bulletin (8 916 caractères, archivé) … puis l'émetteur enchaîne sans boucle RY / CQ
  sur un autre bulletin (« ZCZC 022 SMEN43 », observations SYNOP, hors plan). L'automatisme attendait
  30 s de boucle de service ou la fin d'un texte qui ne venait pas : **il est resté en RTTY**. Retour
  manuel à 18:35:43 ; la carte FSXX48 de 18:30 était perdue (bulletin plus long que son créneau).
* Le P.AMP automatique était en essai de P.AMP 2 au moment du retour : **le poste est resté en P.AMP 2
  sur les cartes** (relu à 18:44:19 sur DDK3).
* Les décisions de l'automatisme n'étaient pas écrites au journal : impossible de savoir pourquoi il
  restait.
* Suivi en direct de 18:49 à 19:02 : NAVTEX La Maddalena (518 kHz) écouté de 18:49 à 19:01, aucun
  caractère décodé (réception MF à confirmer : antenne HF sur 518 kHz) ; retour aux cartes correct
  (carte prise en cours de route, STOP 19:02:24) ; mais le créneau NAVTEX La Garde de 19:00 n'a été
  rejoint qu'à 19:02:29, en passant par les cartes.

## Corrections
* **Fin de bulletin** : 12 s après le NNNN du bulletin d'intérêt, on passe au bulletin d'intérêt suivant
  s'il est dû (même fréquence si même programme), sinon retour aux cartes — sans attendre la boucle de
  service. Un NNNN ne clôt le bulletin que s'il ferme un vrai texte (≥ 500 caractères) ou si le créneau
  a commencé depuis plus de 4 min : la note de service qui précède le bulletin ne le coupe toujours pas.
* **Créneaux NAVTEX consécutifs** (18:50 → 19:00, 06:50 → 07:00) enchaînés directement ; le message
  en cours éventuel est archivé avant le changement de station.
* **Garde-fou** : jamais plus de 6 min au-delà du créneau prévu (fin NNNN perdue, texte sans fin).
* **« Revenir aux cartes »** (téléscripteur) passe par le même chemin que le retour automatique : le
  bulletin est marqué fait (avant, s'il restait plus de 2 min de créneau, l'automatisme repartait aussitôt
  en RTTY).
* **P.AMP automatique** : à chaque changement de station, un P.AMP posé par l'automatisme (ou un essai en
  cours) est ramené au réglage de base P.AMP 1.
* **Journal** : chaque changement de décision de l'automatisme est écrit (« 🤖 AUTOMATISME [RTTY] STAY —
  Bulletin RTTY en cours ») et la raison s'affiche dans le téléscripteur.

## Veille spectrale (nouveau)
* L'IC-705 n'a qu'un récepteur, mais son spectre (±250 kHz) est lu par CI-V toutes les 2 min, dans un fil
  séparé, **sans changer de fréquence ni couper la réception** ; l'écran du poste est remis comme avant.
  Réglé sur DDK3 7880 kHz, on voit DDH7 7646 (RTTY), Northwood 8040 et Athènes 8105 ; sur 4583 kHz,
  Northwood 4610 et Athènes 4481.
* Mesure : écart de la station au bruit (échelle 0-160 du spectre) → fort / net / faible / rien. Ce n'est
  pas la qualité de décodage : le scan reste juge.
* Utilisation : colonne « Vu sur le spectre » dans la fenêtre « Fréquences » ; un bulletin RTTY dont la
  station est vue forte depuis moins de 5 min est pris directement, sans scan ; journal à chaque
  changement. Option dans Réglages › Plan de réception › Veille de propagation.
* Aucune commande d'émission. Si le poste n'envoie pas son spectre, la veille s'arrête d'elle-même après
  3 essais (message au journal avec les octets reçus, pour diagnostic). Format de trame programmé
  d'après le guide CI-V Icom : **à confirmer sur le poste réel**.

## Vérifications
* Autotest « Bascules 2.8.9 » (enchaînement NNNN → SYNOP, avis → prévision, NAVTEX → NAVTEX,
  débordement, note de service, retour manuel, P.AMP au changement de station) et « Veille spectrale » (BCD, analyse, échange CI-V avec
  un IC-705 simulé, remise en l'état de l'écran, prise directe d'un bulletin). Ensemble : 100/100.

# Version 2.8.8 (18/11/2026) — radio branchée à chaud, P.AMP automatique, Winlink et téléscripteur simplifiés

## IC-705 branché après le lancement (bug)
* Câble USB oublié au démarrage puis branché : la CAT revenait, mais l'entrée audio restait « SIMU » et le
  scan était refusé (« Scan impossible ») — seul un redémarrage du logiciel réglait le problème.
  Cause : la bibliothèque audio (PortAudio) ne relit la liste des cartes son qu'à son lancement ; le
  « USB Audio CODEC » apparu ensuite restait invisible.
* La liste des cartes son est maintenant relue à chaque recherche automatique ; après une CAT réussie
  sans audio, l'application cherche l'entrée USB du poste pendant 30 s (elle apparaît souvent après le
  port COM), puis lance le scan.
* Surveillance du câble toutes les 5 s : plus aucun son pendant 6 s (câble arraché) → passage propre en
  « attente de la radio », reconnexion seule dès que le câble revient (CAT + audio + scan), sans boîte
  d'erreur. Une reconnexion ne coupe plus un flux audio qui fonctionne.

## P.AMP automatique (RTTY et WEFAX)
* Nouveau module `radio/auto_preamp.py`, piloté par « AUTO RF (P.AMP + ATT) » (ex-« Contre-réaction auto »).
* Le préampli amplifie aussi le bruit : il n'aide que si le bruit du récepteur domine celui de la bande.
  Donc l'application **essaie et mesure** au lieu de supposer :
  * fading (SNR en chute de 4 dB sous sa valeur habituelle, ou sous le seuil du mode) → essai du cran
    supérieur ; gardé si le SNR gagne au moins 1,5 dB, sinon retour et pas de nouvel essai avant 5 min ;
  * signal revenu depuis 1 min → retour vers P.AMP 1, refusé (et bloqué 10 min) si le SNR y perd ;
  * surcharge (OVF) → descente immédiate, puis atténuateur si nécessaire ;
  * l'opérateur change lui-même le P.AMP → automatisme en pause 15 min.
* SNR mesuré : raies Mark/Space en RTTY, SNR de la porteuse en WEFAX ; rien n'est tenté sans émission
  entendue depuis 3 min. Chaque décision est écrite dans le journal (« 📶 P.AMP auto »).

## Winlink : un assistant en trois étapes (plus d'onglets)
* Une seule fenêtre : **1** choisir la passerelle (la meilleure pour l'heure est présélectionnée) ;
  **2 « CONNEXION À WINLINK »** : poste réglé et libéré, Winlink Express ouvert s'il est fermé, indicatif
  de la passerelle copié, puis les gestes à faire dans Winlink Express affichés pas à pas ;
  **3 « DÉCONNEXION · RÉCUPÉRER LE GRIB · RETOUR WEFAX / RTTY »** : GRIB reçus lus et résumés, réception
  météo reprise. Les deux boutons s'activent tour à tour.
* Si la fenêtre « Vara HF Winlink » tient encore le port de l'IC-705, l'application le dit et réessaie
  seule toutes les 15 s, sans boîte d'erreur.
* Diagnostic de l'installation, demande GRIB, fichiers reçus et premiers pas : petits boutons
  secondaires. Le menu « Winlink » ouvre directement l'assistant (ses six sous-entrées sont supprimées).

## Téléscripteur : retrouver les bulletins reçus
* Nouvelle colonne **« Bulletins reçus »** : par jour (Aujourd'hui, Hier…), heure UTC, station, nature
  du bulletin en clair (« Avis de vent fort (WODL45) », « Prévision marine (FQME10) »…), fiabilité ;
  avis en rouge ; période 24 h / 3 jours / 7 jours ; recherche par station, code ou mot du texte.
* Un clic affiche le bulletin archivé (texte reçu + lecture en français) ; le direct continue en fond,
  « Revenir au direct » y ramène. Double-clic : ouvrir le fichier. Depuis « Météo & bulletin », un
  bulletin texte s'ouvre désormais dans le téléscripteur.
* Haut de fenêtre réduit à l'essentiel : émetteur, « Chercher la meilleure fréquence », « Revenir aux
  cartes », état du signal, programme. Les commandes générales (dernier scan, horaires Internet,
  rapport, mode de réception) restent dans les menus ; le bulletin d'essai passe dans les réglages du
  décodeur.

## Menus remis en ordre
* Règle : le menu ouvre les fenêtres et porte les commandes générales ; une fenêtre ne garde que les
  actions de sa tâche. Retirés car doublés : scan RTTY (téléscripteur), vent géostrophique (Météo &
  bulletin), sous-menu Winlink ; dans Réglages › Radio, « Horaires Web » et « Scanner RTTY ».

## Vérifications
* Autotest « 2.8.8 » : radio branchée après le lancement, câble arraché puis rebranché, quatre scénarios
  de P.AMP automatique, enchaînement des boutons Winlink, menu, archive du téléscripteur et recherche.
  Ensemble : 88/88 vérifications conformes.

# Version 2.8.7 (17/11/2026) — plateforme multi-sources : SYNOP, Athènes, Winlink et GRIB

## Observations SYNOP, navires et bouées
* Nouveau décodeur (`weather/synop.py`) des relevés codés OMM que la DWD diffuse entre ses prévisions :
  stations terrestres (AAXX), navires et bouées (BBXX, position lue dans le message). Vent, mer du vent,
  houle, pression et tendance sur 3 h, temps présent, visibilité, températures de l'air et de l'eau.
* Le rapport gagne une rubrique **« Observations récentes »** (les plus proches d'abord) et une alerte en
  tête quand on **mesure** force 7 ou plus, 4 m de mer, ou une baisse de pression de 3 hPa en 3 h.
* Les messages d'observations vides (« NIL ») restent écartés.

## Cartes d'Athènes
* Station SVJ4 (8105 kHz le jour, 4481 kHz) : seules cartes centrées sur la Méditerranée. Créneau
  quotidien 08:45-10:45 UTC, écouté automatiquement (jamais au détriment d'une carte en cours), retour
  aux cartes habituelles ensuite. Option dans Réception › Plan de réception. Réception au Cannet à
  confirmer : ces fréquences sont prévues pour la Grèce.

## Winlink (nouveau menu)
* **Assistant** (`app/winlink_desk.py`, `winlink/`) : lit l'installation de Winlink Express et de VARA HF,
  sans jamais la modifier.
  * **État** : diagnostic de VARA HF pour l'IC-705 (carte son, port de commande d'émission, version
    gratuite, journal), avec la marche à suivre.
  * **Passerelles** : les meilleures passerelles HF à l'heure choisie, d'après l'indice de liaison que
    Winlink Express calcule depuis le locator ; fréquence d'affichage USB-D ; passerelles « VARA HF »
    standard d'abord pour la version gratuite ; trop proches (< 60 km) écartées.
  * **Session** : un bouton règle l'IC-705 sur la passerelle, met la réception en pause et libère le
    port CI-V et la carte son pour VARA ; « Reprendre la réception météo » reconnecte tout.
  * **Météo par Winlink** : demande GRIB Saildocs prête à copier (zone autour du QTH, taille et durée
    de transfert estimées).
  * **Fichiers reçus** : les réponses de Saildocs sont lues dans les messages Winlink (toutes les 10 min
    et à la fin de chaque session), le GRIB est copié dans le dossier de l'application.
  * **Premiers pas** : guide pas à pas en français.
* **Décodeur GRIB 1** intégré (`weather/grib.py`, sans bibliothèque externe) : vent au point le plus proche
  et maximum dans le secteur, pression, vagues ; rubrique **« Prévision numérique »** dans le rapport
  (moins de 36 h), présentée comme prévision brute de modèle à comparer aux bulletins.

## Vérifications
* Nouvelle série d'autotest « Sources 2.8.7 » : bouée et SYNOP décodés, alerte de baisse de pression,
  GRIB encodé puis relu, diagnostic VARA, classement des passerelles, réponse Saildocs lue une seule
  fois, demande Saildocs, créneau d'Athènes.

# Version 2.8.6 (17/11/2026) — bulletin rédigé sur tous les bulletins reçus, NAVTEX réel, cartes entières

Constats faits sur la nuit du 16 au 17/11 (12 cartes GYA3, 8 bulletins DDH7, écoute NAVTEX 518 kHz de
07:37 à 07:57 UTC), journal, fichiers produits et enregistrements audio à l'appui.

## Rédaction du bulletin (sécurité)
* **Le rapport se fondait sur le dernier message reçu.** Le 17/11 à 07:05 c'était une synop vide
  (« SMEN43 … NIL ») : le rapport concluait « aucune prévision à moins de 500 km » alors que la prévision
  Méditerranée de 04:14 annonçait en mer Ligure (112 km) force 7-8, rafales 10, mer 5 m. Il s'appuie
  maintenant sur un **dossier** (`weather/dossier.py`) : tous les bulletins archivés des 30 dernières
  heures, messages sans prévision écartés (synops AAXX/BBXX, NIL, informations de service), prévision la
  plus récente pour chaque zone. Même méthode dans « Météo & bulletin ».
* **Source exacte** : chaque bulletin est cité avec sa station, sa fréquence, son heure et son âge (le
  rapport indiquait « NAVTEX-FR 490 kHz », la fréquence d'écoute du moment).
* **Zones reçues mais illisibles** listées, les proches en premier (« ⚠ GOLFE-LION, à 237 km — reçu mais
  ILLISIBLE »). Sans prévision proche, le texte dit « aucune prévision reçue… cela ne signifie PAS que la
  mer est calme » au lieu de « ce bulletin ne concerne pas votre secteur ».
* **Tendance jour par jour** (pire niveau du jour dans votre secteur).
* Rapport : qualité des cartes mesurée sur les cartes archivées (pixels fiables), messages écartés comptés.
* Noms espagnols et italiens des zones NAVTEX reconnus (LEON, PROVENZA, LIGURIA, CORCEGA…).

## Lecture des bulletins RTTY
* **Réparation prudente des tableaux** (`weather/rtty_repair.py`) : lignes coupées recollées, inversion
  lettres/chiffres perdue corrigée (« 23 18. 00TC » = « WE 18. 00Z »), jour et heure déduits de la
  séquence des échéances. Une force ou une mer illisible n'est jamais devinée : la ligne est écartée.
* Un en-tête de point illisible n'attribue plus ses échéances au point précédent (le golfe du Lion était
  lu comme une suite du Skagerrak) ; en-tête abîmé rapproché d'un point connu quand c'est sûr.
* **Fiabilité = proportion de lignes réellement lisibles** : le bulletin Méditerranée au tiers illisible
  était noté 99 % [A]. La lisibilité figure dans l'en-tête de chaque fichier archivé.
* **Un nouveau ZCZC ferme le bulletin précédent** quand son NNNN a été perdu (fin du bulletin mer du Nord et
  prévision Méditerranée étaient dans un seul fichier de 39 min).
* Points nommés par leur position (« 38N 16W ») et en-têtes précédés d'un caractère parasite lus.

## NAVTEX
* **Créneaux réels** : La Maddalena R (518 kHz, 06:50 / 18:50), Cabo la Nao X (518 kHz, 07:50 / 19:50),
  La Garde W (518 kHz, 11:40 / 23:40), La Garde S (490 kHz, 07:00 / 19:00), La Maddalena I (490 kHz,
  09:20 / 21:20). Les anciens « H+50 / H+40 toutes les 4 h » ne correspondaient à aucune émission météo.
  La Garde est signalé « temporairement suspendu » par l'OHI (2023-2024) : les deux autres émetteurs
  couvrent aussi Provence, Ligure, Lion et Corse.
* **Écoute jusqu'à la fin du créneau** (10 min) : elle était abandonnée après 6 s à 1 min sans signal.
  Un choix manuel de fréquence texte ouvre un créneau de 15 min.

## Cartes WEFAX
* **Une carte n'est plus coupée par un évanouissement** : après un START, 4 min sans signal sont tolérées
  avant la durée normale de la carte (80 s auparavant), et une ligne qui garde la structure d'une carte
  compte comme du signal. Cinq cartes de la nuit avaient été coupées en deux (premier morceau jeté).
* Un bulletin DWD est ignoré quand toutes ses fréquences ont été mesurées muettes dans les 45 dernières
  minutes : la carte GYA de 03:00 avait été perdue pour un texte illisible sur DDK9 (9 %).

## Interface
* **Téléscripteur intégré** : pendant une écoute RTTY ou NAVTEX, la zone centrale affiche le texte reçu en
  direct (papier sombre, caractères ambre), la station, ce qui est attendu et l'heure de fin d'écoute,
  avec un bouton « Revenir aux cartes ». La carte revient d'elle-même au retour en WEFAX.
* **Aide › À propos** : logo F4NMK, auteur, rappel que les repères ne remplacent pas les bulletins
  officiels. 73 !
* La liste des fréquences décrit les émetteurs NAVTEX réellement écoutés.

## Vérifications
* Nouvelle série d'autotest « Nuit du 17/11 » (ligne réparée, zone illisible, synop vide ignorée, NAVTEX,
  ZCZC sans NNNN, rapport 1 clic).

# Version 2.8.5 (16/11/2026) — bulletins lus correctement, traduction réelle, menus simplifiés

Constats faits sur l'application en fonctionnement le 16/11 (DDK9 10100,8 kHz en RTTY, DDK3 7880 kHz en
WEFAX), journal, fichiers produits et enregistrement audio à l'appui.

## Lecture des bulletins (sécurité)
* **Échéances du mardi, mercredi, jeudi et dimanche ignorées** (`weather/rtty_parse.py`). Le programme 1 du
  DWD est en anglais (MO TU WE TH FR SA SU) ; seules MO, FR et SA étaient reconnues.
* **Lignes avec rafales rejetées** : la colonne rafales (« W 7  9-10  3.5 M ») n'existait pas dans le
  motif de lecture ; toute échéance comportant des rafales disparaissait. Le 16/11, la mer Ligure à
  112 km (force 7, rafales 9-10, mer 3,5 m) était résumée en « jolie brise, force 4 ».
* Les rafales entrent dans le niveau (rafales de force 9 = vent établi de force 8) et sont écrites en
  clair, avec leur vitesse.
* **« Aucune prévision à moins de 500 km »** n'est plus affiché tant que le bulletin est en cours : les
  zones arrivent l'une après l'autre. Le message devient « réception en cours », puis une conclusion
  seulement après le NNNN.
* Un point proche n'apparaît plus deux fois (les tableaux étaient relus comme un bulletin par zones, avec
  une plage de vent fausse « force 2-7 »).
* La **situation générale** du bulletin est reprise, traduite, dans « ce qu'il faut retenir ».

## Repère de niveau
* Les pastilles de couleur s'affichaient sous Windows en ronds gris de tailles différentes. Remplacées
  par une jauge : **■□□□ 1/4, ■■□□ 2/4, ■■■□ 3/4, ■■■■ 4/4 — plus il y a de cases pleines, plus le risque
  est élevé** — colorée dans la fenêtre, avec la légende en toutes lettres.

## Traduction
* Nouveau traducteur hors ligne par expressions (`weather/marine_translate.py`) : phrases réellement
  traduites, tableaux réécrits ligne à ligne (« mar. 17  12 h UTC : SO  force 6  rafales 8  mer 2,5 m »).
  Un mot inconnu reste en MAJUSCULES dans sa langue d'origine. L'ancien glossaire ne remplaçait que
  quelques mots (« ISOLATED SEVERE ORAGES WITH HEAVY PLUIE »).
* Le panneau de droite ne revient plus en haut à chaque ligne reçue.

## Archivage des bulletins
* **Un bulletin = un fichier, une seule fois** (`hybrid/window.py`, `hybrid/arbiter.py`). Le 16/11 chaque
  bulletin DDK9 a été archivé trois fois, et chaque fichier reprenait tous les bulletins précédents de la
  session. Fins de ligne RTTY normalisées (plus de ligne vide entre chaque ligne).

## Cartes
* **Netteté à la réception** (Réglages › Image) : Automatique, Détail ou Robuste. La fiche de chaque carte
  indique le réglage, le SNR estimé et le filtre utilisé.
* Enregistrement audio : la limite (15 min) arrêtait l'enregistrement en silence, bouton resté sur
  « REC ON », sans fiche. Limite portée à 25 min au moins, arrêt annoncé, bouton mis à jour.

## Interface
* **Cinq menus au lieu de six menus et deux listes** : Réception, Cartes, Bulletins, Réglages, Aide
  (`app/menus.py`). Chaque commande à un seul endroit ; les listes « Cartes ▾ » et « Réception ▾ » de la
  barre de commandes sont supprimées.
* **Profil « Membre ADRASEC »** (Réglages › Opérateur & observations) : coché, le rapport en un clic est le
  « Rapport ADRASEC » au format cellule ORSEC ; décoché, un « Rapport météo » sans mention ADRASEC. Un
  profil créé avant la 2.8.5 reste en mode ADRASEC.
* En mode bulletins, le bandeau d'étapes indique la réception du texte au lieu de « WEFAX non identifié ».
* Fenêtre téléscripteur : titres raccourcis.

## Dossiers
* Plus de dossier `StationWEFAXPro/Operateurs/` (doublon vide de `donnees/operateurs/`), ni un journal de
  démarrage de plus à chaque lancement (`configuration/demarrage/journal_demarrage.csv`, réécrit).

## Vérifications
* `outils/autotest.py` : 61 vérifications sur 61, dont 6 nouvelles sur le bulletin DWD anglais.
* Décodeur RTTY rejoué sur l'enregistrement réel de DDK9 (15 min) : 59 lignes de tableau bien formées
  sur 87 contre 54 avec le décodeur de la 2.8.2 ; en fin d'enregistrement (signal dégradé) un NNNN est
  perdu que l'ancien décodait.

## Reste à faire
* Netteté : aucun enregistrement audio d'une carte DDK n'a pu être obtenu ; le mode « Détail » n'est pas
  validé sur signal réel.
* Carte reprise en cours de route après un bulletin (pas de phasage) : le recadrage automatique laisse
  parfois une bande du bord droit à gauche.
* RTTY : après une inversion lettres / chiffres perdue, des groupes chiffrés sont rendus en lettres.

# Version 2.8.4 (16/11/2026) — cartes complètes, bulletins conservés, RTTY fiabilisé, application portable

Base : 2.8.2 telle qu'installée. Deux séries de corrections : celles tirées de la réception réelle du
15/11, et celles du rapport `AUDIT_2.8.3.md` qui ont pu être reproduites puis vérifiées par la mesure.

## Corrections retenues du rapport d'audit
* **D1 — filtres WEFAX adaptés au signal** (`dsp/wefax_demod.py`, `BW_PROFILES`). Trois largeurs
  (650/800, 900/1200, 1100/1500 Hz), choisies d'après un SNR estimé sur la fluctuation rapide de
  l'enveloppe (écart mesuré avec le SNR réel du banc : 1 dB au-dessus de 10 dB). Seuils mesurés et non
  ceux du rapport : 19 dB et 24 dB (à 14–17 dB le filtre large dégradait la carte), plus une garde de
  stabilité du niveau (sous fading l'étroit reste meilleur). Banc : PSNR 27,7 → 28,9 dB à 30 dB,
  27,7 → 28,3 dB à 20 dB, identique en dessous et sous fading. Sur vos enregistrements GYA3 du 15/11 le
  SNR estimé reste sous 19 dB : le profil étroit est conservé, les cartes sont inchangées.
* **D2 — RTTY : caractères fantômes pendant un repos sur mark** (`rtty/fsk.py`) : plancher de bruit
  commun aux deux voies.
* **D3 — RTTY : suivi de seuil sous fading** : oubli de crête en 5 bits au lieu de 16 (8 et 12 bits
  essayés sur 16 tirages, moins bons sous fading fort).
  Mesure des deux corrections ensemble, message de 170 caractères avec 3 s de repos, 8 tirages, taux
  d'erreur avant → après : bruit blanc 20 dB 5,1 → 0,0 % ; 6 dB 8,9 → 0,0 % ; fading moyen 12 dB
  8,0 → 0,2 % ; fading fort 12 dB 12,8 → 1,8 % ; fading moyen 6 dB 11,6 → 0,9 % ; parasites 12 dB
  10,2 → 0,4 %.
* **D5 — START / STOP sous fading sélectif** (`dsp/wefax_demod.py`) : second critère, amplitude ≥ 20 %
  et raie ≥ 20 fois le fond. Banc, fading moyen 12 dB : START 5,3 → 7,3 et STOP 3,7 → 5,0 sur 10.
  Aucune fausse détection sur vos deux enregistrements (2 727 lignes).
* **D6 — horloge** : seuil de couverture à 60 % (voir plus bas). La régression sur les deux fronts de
  l'impulsion n'est pas reprise.
* **D9 — `ZCZC` / `NNNN` à un caractère près** (`rtty/segmenter.py`, `find_marker`), en mot isolé
  uniquement ; en direct, le mot doit être terminé.
* Test « Bulletin lu pour la zone de la case » : il dépendait de l'heure d'exécution, corrigé.

## Corrections de l'audit NON retenues
* **D4 — détection automatique des images satellite.** Le critère proposé (plus de 35 % de gris moyens)
  classe vos cartes au trait réelles en images satellite : elles contiennent 27 à 52 % de gris moyens à
  cause du bruit. Appliqué tel quel, il aurait supprimé le traitement « carte au trait » sur les cartes
  du 15/11. À reprendre avec un critère validé sur une vraie image satellite.
* **D7 — IOC 288** : aucune station de votre plan n'émet en IOC 288 ; non vérifiable ici.
* **D8 — garde d'inversion lettres / chiffres** : elle réécrit le texte reçu d'un bulletin de sécurité
  sur une heuristique, sans signal réel pour la valider.
* Combinaison souple NAVTEX : le rapport lui-même ne mesure aucun gain.

## Corrections issues de la réception réelle du 15/11 (préparées sous le nom 2.8.3, jamais diffusées seules)

Constats faits sur la réception réelle du 15/11 (GYA3 8040 kHz, DDH7 7646 kHz), journal et
enregistrements WAV à l'appui.

### Décodage WEFAX
* **Plus aucune ligne remplacée par du gris** (`app/reception.py`). Le squelch (SNR spectral moins
  « pénalité de fading », jusqu'à 14 dB) passait sous le seuil sur un tiers des lignes d'une carte reçue
  S9 : 404 lignes sur 1250 effacées sur la carte de 19:36 UTC, 17 à 20 % sur deux autres. Le
  démodulateur les avait décodées. Le squelch ne sert plus qu'à attendre une carte et à détecter la
  perte du signal (80 s) ; la queue sans signal est alors retirée de la carte archivée.
* **Phasage reçu en cours de carte** : 6 lignes de phasage consécutives après la ligne 100 closent la
  carte en cours et ouvrent la suivante, calée sur ce phasage (STOP et START manqués pendant un fading).
* **Horloge de la carte son** (`dsp/wefax_demod.py`) : lignes de phasage retenues dès 60 % de couverture
  (85 % auparavant, jamais atteint sur signal réel : la mesure ne démarrait pas). Mesuré sur
  l'enregistrement de 19:36 : −25 ppm, pente résiduelle −0,015 px/ligne au lieu de −0,061.
* **Fiabilité d'une carte** (`weather/reliability.py`) : calculée sur toutes les lignes de la carte
  (SNR moyen, lignes exploitables, phasage, START) et non plus à l'instant de l'archivage, où le signal
  a déjà disparu (toutes les cartes étaient notées 8 % [D]). Fiche JSON : `snr_proxy_db` = moyenne de la
  carte, nouveau champ `lignes_exploitables_pct`.

### Bulletins RTTY
* **Un fichier par bulletin** (`hybrid/arbiter.py`). Tous les bulletins d'une même session RTTY portaient
  le même identifiant et s'écrasaient : le 15/11, WODL45 (avis de coup de vent), NODL41 et FEAE75
  (8983 caractères) ont été remplacés par le « NIL » reçu en dernier. Un fichier existant n'est plus
  jamais remplacé.

### Portabilité
* Plus rien dans `%LOCALAPPDATA%` (`app/main_window.py`, `storage/portable.py`) : le journal CSV de
  démarrage, `last_operator.json` et les préférences provisoires vont dans
  `StationWEFAXPro/configuration/` à côté du programme.

### Affichage et ergonomie
* **Textes illisibles** (`app/styling.py`) : le contraste texte / fond est vérifié sur toute fenêtre qui
  s'ouvre ; un texte noir ou gris sur fond sombre passe en clair (fenêtre « Analyse physique assistée »
  notamment). Conteneurs défilants et onglets au thème sombre.
* Bandeau d'étapes : « 3. APT START » et « 4. Phasage » restent validés avec l'heure pendant le tracé ;
  « 2. Signal Radio » affiche le SNR mesuré.
* Carte : le cartouche « MODE : IMAGE BRUTE » (qui masquait le titre de la carte) est supprimé ;
  l'étiquette de tracé est sous la ligne en cours ; elle n'affiche plus « TEST_BLANC » en pleine carte.
* Réglages › 3 devient « Opérateur & observations » : les commandes en double avec « Météo & bulletin »
  (Annoter, Repérer, Copier, Enregistrer) sont retirées, un bouton ouvre cette fenêtre.
* Météo & bulletin › Bulletin : barre d'outils sur deux rangées (elle débordait de la fenêtre).


## Vérifications
* `outils/autotest.py` : 55 vérifications (54 de la 2.8.2, dont une qui échouait, plus le contrôle
  « deux bulletins = deux fichiers »).
* Rejeu dans l'application des deux enregistrements GYA3 du 15/11 : 0 ligne effacée, fiabilité 78 % [B].
* `outils/banc_hf.py` : WEFAX et NAVTEX comparés à la 2.8.2 (NAVTEX inchangé à la variance du banc près).
* Limite : essais faits sous Linux avec écran virtuel, pas sur Windows ni avec l'IC-705.

## Reste à faire
* Sur un tirage simulé (fading moyen 5 dB) le nouveau suivi de seuil RTTY perd un `NNNN` final que
  l'ancien décodait ; en moyenne sur 16 tirages il fait mieux. À confirmer sur un enregistrement réel.
* La queue d'une carte dont le STOP est manqué garde encore quelques dizaines de lignes bruitées.
* Origine de ligne à vérifier (40 à 90 px du bord droit repliés à gauche sur les cartes GYA3).
* Suivi d'horloge pendant l'image, décodage SYNOP / SHIP, NAVTEX sur signal réel.

# Version 2.8.2 (15/11/2026) — la zone d'analyse est la case de l'opérateur

* La CASE placée sur la carte (Réception › Placer la zone d'analyse) est désormais LA zone d'analyse
  pour tout : lecture en clair des bulletins RTTY / NAVTEX, bulletin « Météo & bulletin », rapport ADRASEC.
* Repérage de la carte (Réception › Repérer la carte, ou Réglages › Analyse météo, ou Météo & bulletin) :
  3 clics (ou plus) sur des croisements méridien / parallèle dont on saisit les coordonnées
  (« 40N 10E », « 45 N 5 O », « 43.5, -7 »). L'écart résiduel est affiché en km. Le repérage est
  mémorisé par famille d'émetteur et type de carte (configuration/reperage_cartes.json).
* Le centre et le rayon de la case sont alors calculés automatiquement et affichés sur la case
  (« ZONE 43,6°N 7,0°E, rayon 215 km ») ; chaque bulletin indique d'où vient sa zone.
* La case dessinée est mémorisée (centre + taille) et reprise au lancement suivant.
* Tant que la carte n'est pas repérée : repli sur la position déclarée (Réglages › Plan de réception),
  signalé dans le bulletin.

# Version 2.8.1 (15/11/2026) — bulletins lisibles par tous

Constat : le rapport ADRASEC et la fenêtre RTTY recopiaient le texte reçu (« MO 16. 00Z: S-SW 4
0.5 M ») et une « traduction » identique : illisible pour un opérateur non spécialiste ou un
destinataire, et sans dire si cela concerne le secteur (l'exemple portait sur la mer du Nord).

Nouveau module `weather/plain_language.py`, utilisé par la fenêtre RTTY, le bulletin et le rapport ADRASEC :
* **Est-ce que ça me concerne ?** Chaque point ou zone est situé (mer, distance à votre position) :
  « votre côte » jusqu'à 150 km, « votre bassin » jusqu'au rayon choisi (500 km par défaut), le reste
  en une ligne. Un bulletin hors secteur le dit clairement et indique les prochains bulletins utiles.
* **Est-ce dangereux ?** Niveau 🟢 / 🟡 / 🟠 / 🔴 calculé sur le vent (Beaufort) et la mer, avec la
  conduite à tenir ; mention claire que ce n'est pas une vigilance officielle.
* **Quand ?** Jours et moments de la journée en heure de Paris.
* **En mots courants** : « jolie brise (20-28 km/h, force 4) ; mer peu agitée (1 m) », avec un encadré
  « Comment lire ».
* Bulletins par zones en anglais / allemand (golfe du Lion, Provence, Ligure, Corse, Baléares…) et
  avis de coup de vent reconnus.
* Rapport ADRASEC réorganisé : ce qu'il faut retenir, puis cartes, qualité de réception expliquée en
  mots, et le texte original en annexe seulement (retours à la ligne doublés du RTTY supprimés).
* Réglages › Plan de réception : votre position (Le Cannet par défaut) et le rayon d'intérêt.

# Version 2.8.0 (15/11/2026) — plan de réception, Yaesu, image, interface et bulletin

Analyse du journal de 08:54-10:06 UTC et des données du 15/11 (GYA4, DDK6, DDH9).

## Ce que montrait la journée
* 08:59 → 09:28 : 29 min sans rien faire après le STOP de GYA4 ; à 09:28, scan avant une carte
  « ICE/BALT » qui n'a jamais été émise, puis 11 min d'attente ; le scan RTTY a dû être lancé à la main.
* 09:42 : fin du bulletin DDH9 (NNNN), puis 8 min de boucle « RYRY / CQ » enregistrées dans le bulletin.
* 09:50 → 10:02 : carte « Sea Surface Temperatures » coupée à L.1496 par le filet « porteuse blanche »
  alors que son cartouche arrivait ; le reste (271 lignes) a été jeté au STOP ; recadrage à −524 px faux.

## Plan de réception (nouveau, `hybrid/scheduler.py`)
* Programmes RTTY réels du DWD (P1 anglais : DDK2, DDH7, DDK9 ; P2 allemand : DDH47, DDH9, DDH8) et
  créneaux météo NAVTEX de La Garde (518 kHz W : 11h40 / 23h40 ; 490 kHz S : 07h00 / 19h00).
* Réglages › 4 · Plan de réception : catégories voulues (avis, Méditerranée, NAVTEX, Atlantique…),
  programmes, veille. Par défaut : avis, Méditerranée, NAVTEX, Atlantique, programme 1.
* Règles : une carte en cours n'est jamais interrompue ; le bulletin est pris à son heure ou juste
  après le STOP ; retour aux cartes sur NNNN, 30 s de boucle de service, 60 s sans signal ou fin du
  créneau ; bulletin archivé sans la boucle de service.
* Plus de « Pré-carte » sur des horaires WEFAX inventés : sans carte depuis 8 min, contrôle des autres
  fréquences de la même famille.
* Au démarrage, après le scan WEFAX, mesure des fréquences RTTY (dès que le poste est libre).

## Table de propagation et veille légère
* Chaque fréquence garde sa dernière qualité mesurée, son heure et sa source (scan, veille, réception).
* Veille au plus toutes les 30 min (45 min la nuit), uniquement dans le temps mort après un STOP,
  ≤ 4 fréquences de 3 s, retour sur la fréquence de départ : ≤ 8 changements de fréquence par heure.
* La bascule RTTY va directement sur la meilleure fréquence si sa mesure a moins de 30 min.
* Fenêtre « 📋 Fréquences » (barre de commandes, menu Bulletins, Réglages, téléscripteur) : toutes les
  stations avec leur dernier résultat ; double-clic = accorder sans rescanner ; « Mesurer la sélection ».

## Yaesu (nouveau, `radio/yaesu.py`)
* CAT ASCII : FT-991/991A, FT-891, FT-710, FTDX10, FTDX101D/MP, FT-450D, FT-950, FT-2000, FTDX3000/5000
  (modèle identifié par « ID ») : DATA-USB, AGC FAST, NR et notch auto coupés, fréquence relue.
* CAT 5 octets : FT-817/818, FT-857, FT-897 : mode DIG, fréquence relue, S-mètre.
* Modèle « AUTO (Icom puis Yaesu) » par défaut ; garde-fou : aucune commande d'émission envoyée.
* Le scan WEFAX fonctionne avec les Yaesu (il sautait toutes les stations hors Icom).
* Testé sur postes simulés (pas de Yaesu disponible) : à valider sur un vrai poste.

## Image
* Fin de carte : plus de coupure sur une zone blanche interne. Fin sur STOP, ou 2 min de porteuse
  uniforme, ou 80 s sans signal ; hauteur maximale 2400 lignes.
* Lignes uniformes retirées en tête et en queue à l'archivage (jamais une ligne avec du dessin).
* Recadrage : coupe au milieu de la bande blanche verticale (vote par blocs de 50 lignes) ; rien si la
  bande n'est pas nette (carte partielle). Avec phasage reçu, rien n'est déplacé.
* Restauration guidée par la carte de confiance : pixels peu fiables réparés à partir des lignes
  voisines, stries supprimées, fond blanc, netteté renforcée à l'horizontale ; un pixel bien reçu n'est
  jamais modifié par la réparation (pointillés et petits caractères préservés).
* Indicateurs de début / preuve de carte conservés lors de l'initialisation de la feuille (une carte
  prise en cours de route n'est plus refusée à l'archivage).

## Interface
* Afficheur façon façade de poste : fréquence en 7 segments, indicatif, puces (VFO, mode, filtre, AGC,
  préampli), S-mètre à segments, fiabilité ; remplace la ligne « station · fréquence » et le bandeau
  orange ; se compacte sur petit écran.
* Barre de commandes allégée : « Rapport ADRASEC » (menu Bulletins, fenêtre Météo & bulletin),
  « Réseau » (menu Automatisation), « Aide qualité » (menu Aide) ; ajout de « 📋 Fréquences ».
* Menu Automatisation : mode d'exploitation (cartes + bulletins, cartes seules, bulletins seuls,
  manuel) et accès Internet.
* Ligne « Ensuite » : prochains bulletins réellement planifiés (plus de texte tronqué).

## Météo & bulletin (nouveau, `app/bulletin_desk.py`)
* Réceptions 24 h (cartes et bulletins, fiabilité, ouverture du fichier, choix pour le bulletin).
* Bulletin compilé et modifiable : cartes reçues, bulletins texte analysés (prévisions ponctuelles
  lues et résumées en français : vent dominant, force maximale et échéance, mer, phénomènes ;
  avertissements repérés), observations et évolution de l'opérateur, qualité de réception.
* Statistiques par station et table de propagation.

## Tests
* Autotest : zone blanche interne et recadrage, plan de réception (décisions, veille, bascule et retour),
  Yaesu FT-991A / FT-817 simulés. Rejeu des trois enregistrements DDK6 : cartes complètes, droites.

# Version 2.7.1 (15/11/2026) — corrections issues du premier essai terrain et interface adaptative

Analyse du journal et des cartes du 15/11/2026 (DDK3 7880 kHz, DDK6 13882,5 kHz).

## Démarrage et radio
* Au lancement, la connexion CAT est suivie du **scan complet des fréquences** (meilleure carte retenue),
  comme « Démarrer en auto ».
* **Radio éteinte au démarrage** : plus de boîte d'erreur bloquante. L'application l'indique dans la barre
  d'état et réessaie toutes les 15 s ; dès que l'IC-705 répond, connexion puis scan automatiques.
* Contrôle de liaison CAT : 3 essais (la première trame après ouverture du port est parfois perdue).

## Réception WEFAX
* **Porteuse de repos du DWD** (blanc continu entre deux cartes) : elle n'est plus tracée. Rien n'est
  dessiné tant qu'aucune carte n'est identifiée (START, phasage ou 8 lignes ayant la structure d'une
  carte). Cause de la feuille blanche de 1492 lignes archivée à 07:40.
* STOP reçu sur une feuille quasi vide (≤ 100 lignes) : feuille abandonnée, attente du START suivant.
* Porteuse non modulée pendant 60 s : fin de carte (archivée seulement si ≥ 200 lignes).
* Une feuille sans contenu WEFAX identifiable n'est plus archivée (fragment de 41 lignes de bruit DDK3
  archivé à 07:27 lors de la relance).
* La fin de la salve START n'est plus tracée en haut de carte (bande hachurée sur la carte de 07:54).
* L'enregistrement automatique démarre bien au START (il était arrêté par l'archivage précédent).
* **Correction de pente** mesurée sur la carte entière à l'archivage, et seulement si elle dépasse
  0,008 px/ligne (≈ 10 px sur une carte). L'estimation précoce (lignes 120-300) inclinait à tort une carte
  droite : 0,035 px/ligne estimés sur l'enregistrement DDK6 de 08:04 pour < 0,005 réels.
* Relecture d'un enregistrement : la carte archivée porte la station et la fréquence du WAV (et non
  plus celles du poste).

Mesures sur les trois enregistrements DDK6 du 15/11 (07:43, 08:04, 08:17, 683 s chacun) :
START, phasage et STOP détectés sur les trois ; horloge de la carte son de l'IC-705 < 2 ppm (aucune
correction nécessaire) ; écart d'accord constant de −7 à −9 Hz corrigé par l'AFC ; 91 à 95 % de
pixels fiables.

## Interface — adaptée à toutes les tailles d'écran (1024×600 à 4K)
* Barre de commandes « en flux » : les boutons passent à la ligne au lieu d'être coupés.
* Tableau de bord sur 3 colonnes (largeur ≥ 1180 px) ou empilé en dessous ; bandeau des étapes compacté
  sur les écrans bas (détail affiché dans la barre d'état au survol).
* Bouton « ▴ Tableau de bord » et touche **F9** pour le replier (carte agrandie) ; **F11** plein écran ;
  menu **Affichage**. Sur un écran de 600 px de haut, le tableau de bord est replié d'office.
* Barre d'état toujours visible en bas ; la carte est redessinée à chaque redimensionnement et le
  repérage souris/zoom suit la taille réelle.
* La zone « ZONE MANUELLE » n'est plus superposée à la carte hors de l'outil de sélection.
* Panneau de qualité redessiné (RF brut, bande, pic, qualité WEFAX, qualité RTTY) lisible à toute taille.

# Version 2.7.0 (15/11/2026) — chaîne de décodage alignée sur les spécifications, pour la HF perturbée

Références appliquées : caractéristiques OMM des émissions fac-similé HF (porteuse 1900 Hz, ±400 Hz
— ±425 Hz pour le DWD —, IOC 576, 120 lignes/min, START 5 s à 300 Hz, phasage 60 lignes de « 25 ms
blanc + 475 ms noir », marge blanche de 25 ms en tête de chaque ligne, STOP 5 s à 450 Hz puis 10 s de
noir) ; ITA2 (RTTY DWD 50 Bd, shift 450 Hz, 85 Hz sur DDH47) ; CCIR 476 / ITU-R M.476-M.625
(NAVTEX SITOR-B, 100 Bd, shift 170 Hz, contrôle 4B/3Y, répétition DX/RX).

## WEFAX — nouveau démodulateur continu (`dsp/wefax_demod.py`)

* Traitement en flux, sans rupture d'une ligne à l'autre (l'ancien démodulait chaque bloc de 0,5 s isolément).
* Suppresseur d'impulsions (QRN) adapté à un signal à enveloppe constante.
* Canal en bande de base 1250–2550 Hz, discriminateur continu, **confiance par échantillon** :
  les creux de fading et les parasites ne pèsent plus sur l'image ; les trous courts sont comblés par
  leurs voisins, les trous longs sont signalés.
* **Carte de confiance** archivée avec chaque carte (`_confiance.png`) et proportion de pixels fiables
  dans le JSON : on sait quelles zones de la carte sont mesurées et lesquelles sont reconstituées.
* START / STOP détectés par l'amplitude cohérente de la tonalité de commutation (pleine excursion
  noir/blanc) : un brouilleur ou un battement ne déclenche plus de faux STOP. START IOC 288 (675 Hz) reconnu.
* Phasage : impulsion blanche de 5 % (spécification), position mesurée à l'échantillon près ; l'origine
  de ligne est calée sur le **front** de l'impulsion (début de ligne), plus sur son milieu.
* **Horloge de la carte son mesurée** pendant le phasage (dérive de l'impulsion ligne à ligne, pente
  robuste, correction seulement si elle est statistiquement sûre) puis appliquée au découpage des lignes :
  la carte sort droite, sans slant. La valeur est mémorisée par périphérique audio
  (`configuration/horloge_audio.json`).
* **AFC** sur des références normalisées (fond noir du phasage, marge blanche des lignes), sélectionnées
  par position et non par valeur (aucun biais) : corrige une erreur d'accord jusqu'à ±100 Hz.
* Plus aucune perte d'audio quand l'interface est momentanément occupée (sauvegarde d'une carte…) :
  l'ancien code jetait l'audio au-delà de 1,1 s de retard, ce qui décalait les lignes suivantes.

Mesures au banc (carte de test, 3 tirages, démodulateur seul ; corrélation avec la carte émise) :

| Condition | Ancien | Nouveau | START (sur 10 lignes) ancien → nouveau | STOP ancien → nouveau |
|---|---|---|---|---|
| Propre | 0,979 | 0,981 | 10 → 10 | 10 → 10 |
| SNR 10 dB | 0,934 | **0,955** | 10 → 10 | 10 → 10 |
| SNR 3 dB | 0,795 | **0,819** | 10 → 10 | 10 → 10 |
| Fading moyen, 12 dB | 0,789 | **0,873** | 3,7 → 5,3 | 2,7 → 3,7 |
| Fading fort, 10 dB | 0,680 | **0,760** | 4,3 → 6,0 | 8,0 → 8,7 |
| Flutter, 15 dB | 0,894 | 0,885 | 10 → 10 | 9 → 10 |
| Parasites QRN, 15 dB | 0,867 | **0,962** | 10 → 10 | 10 → 10 |
| Erreur d'accord +40 Hz | 0,968 | 0,968 | 10 → 10 | 10 → 10 |
| Horloge carte son +120 ppm | 0,772* | **0,980** | 10 → 10 | 10 → 10 |
| Brouilleur 2 kHz | 0,909 | 0,918 | 10 → 10 | **16 (faux) → 10** |

\* avant la correction de slant de fin de carte, qui rattrapait en partie l'erreur dans l'ancienne version.
Phasage reconnu sous QRN : ancien 1 ligne sur 60, nouveau 61. Coût : ≈ 11 ms par ligne (500 ms disponibles).

## RTTY et NAVTEX — nouvelle chaîne (`rtty/fsk.py`, `rtty/ita2_async.py`, `rtty/sitorb.py`)

* L'ancien décodeur ne restituait aucun texte, même sur un signal parfait au banc : il ne gardait que
  les deux dernières trames de chaque bloc audio, et son filtre « lexical » rejetait le reste.
  De plus, la boucle RTTY tronquait l'audio à 1,5 s.
* **NAVTEX ne pouvait pas fonctionner** : le poste est accordé 1,9 kHz sous la fréquence publiée (les
  tonalités arrivent donc autour de 1900 Hz), mais le décodeur les attendait autour de 1700 Hz.
  La table CCIR 476 inversait aussi CR et LF et prenait le signal RQ pour le signal de phasage β.
* Démodulateur FSK : deux filtres adaptés (intégration sur une durée de bit), **ATC** (seuil suivi
  séparément pour chaque tonalité : le fading sélectif éteint souvent une seule des deux), AFC par
  barycentre de puissance des tonalités.
* RTTY : trames vérifiées (start + stop), polarité automatique, pas d'« unshift on space » (norme ITA2 ;
  les groupes chiffrés SYNOP/SHIP du DWD sont restitués).
* NAVTEX : horloge bit synchrone (boucle avance/retard), alignement des mots par contrôle 4B/3Y (avec
  levée de l'ambiguïté du phasage α/β), **combinaison des copies DX et RX**, correction d'un bit sur
  décision souple, caractère d'erreur « * », messages ZCZC B1B2B3B4 … NNNN avec taux d'erreur et
  élimination des doublons (≤ 4 %). Chaque message est journalisé.
* Squelch : validité des trames + contraste marche/arrêt des tonalités (bruit seul ≈ 9 dB, signal
  ≥ 12 dB même à 0 dB de SNR) : **zéro caractère parasite sur du bruit**, sans filtre lexical.

| Condition (CER, 3 tirages) | RTTY ancien | RTTY nouveau | NAVTEX ancien | NAVTEX nouveau |
|---|---|---|---|---|
| Propre | 100 % | 0,8 % | 100 % | 0 % |
| SNR 5 dB | 100 % | 1,8 % | 100 % | 0 % |
| SNR 2 dB | 100 % | 2,6 % | 100 % | 0 % |
| Fading moyen, 15 dB | 100 % | 0,8 % | 100 % | 0 % |
| Fading fort, 12 dB | 100 % | 8,6 % | 100 % | 8,8 % |
| QRN, 12 dB | 100 % | 2,3 % | 100 % | 0,8 % |
| Accord +30 Hz | 100 % | 0,8 % | 100 % | 0 % |
| Horloge +200 ppm | 100 % | 1,0 % | 100 % | 0 % |

(Les ~1 % résiduels en RTTY correspondent surtout au caractère décodé avant la synchronisation.)
Le flutter (étalement Doppler de 10 Hz, propagation aurorale) reste hors de portée à 50 et 100 Bd.

## Scan

* Niveau 3 « structure WEFAX reconnue » : continuité verticale des lignes à 120 lignes/min, START /
  STOP / phasage, sur les 4 dernières secondes (`dsp/wefax_signature.py`). Une raie fixe (cas GYA3 /
  1896 Hz du journal du 14/11) est classée « porteuse fixe » et ne passe plus devant une vraie carte,
  même si elle est plus forte. Vérifié par l'autotest.
* L'ancien reclassement « 2300 Hz », qui ne s'exécutait jamais, est remplacé par ce critère.

## Réglages radio (`radio/profiles.py`)

* Profil unique et documenté pour WEFAX / RTTY / NAVTEX : USB-D, filtre 3 kHz, AGC FAST, **NR OFF,
  notch automatique OFF, notch manuel OFF** (le notch automatique pouvait supprimer la porteuse blanche
  2300 Hz ou une tonalité FSK), NB laissé au choix de l'opérateur.
* Les deux profils de l'ancienne version se contredisaient (l'un forçait NB ON, l'autre le conservait).
* Bande passante audio réelle mesurée sur le bruit après chaque changement de fréquence et journalisée
  (`PASSBANDE …`), avec alerte si la bande utile du mode n'est pas couverte.
* Filtre plus étroit pour RTTY/NAVTEX : volontairement non automatisé (position du filtre étroit en
  USB-D non garantie sur l'IC-705) ; à décider après mesure sur le poste.

## Enregistrement, relecture, outils

* Enregistreur WAV (bouton ⏺ REC, menu Enregistrements, mode automatique par carte), relecture d'un
  enregistrement dans la chaîne, `outils/analyse_wav.py`, `outils/banc_hf.py`.
* Sauvegarde de sécurité rétablie : `reception_en_cours.png` toutes les 60 s pendant une carte
  (écriture atomique), supprimée à l'archivage. L'archivage forcé en fragment après une perte de signal
  n'a **pas** été rétabli, pour ne pas scinder une carte pendant un fading.

## Vérifications

`outils/autotest.py` : 26 vérifications de bout en bout, toutes conformes. Une émission WEFAX
conforme OMM dégradée (SNR 15 dB, QRN, accord +25 Hz, horloge +80 ppm) est rejouée : START, phasage et
STOP sont reconnus, l'horloge est mesurée à +82 ppm, l'AFC corrige 21 Hz et la carte décodée corrèle à
0,97 avec la carte émise. Un message NAVTEX à 4 dB avec fading et un bulletin RTTY DWD à 5 dB avec
fading sont restitués sans erreur, et le scan préfère une vraie carte à une raie fixe plus forte.

Limites : tout cela est mesuré sur signaux simulés. Le réglage final se fera sur vos enregistrements
de terrain (menu Enregistrements).

---

# Refonte modulaire — version 2.6.0 (14/11/2026)

## Ce qui a été fait

L'ancienne version était un empilement de couches : une classe de base (2.0) puis quatre
sous-classes successives (2.1, 2.3, 2.4, 2.5), auxquelles s'ajoutaient trois séries de patchs
appliqués au démarrage (`part10`, `install_reception_banner`, `install_hf_bulletins_and_portable_core`).
Une même méthode pouvait être redéfinie jusqu'à 7 fois ; il fallait lire 6 fichiers pour savoir
ce qui s'exécutait réellement.

* Chaque méthode effectivement exécutée a été extraite de l'ancien programme assemblé, puis
  rangée **une seule fois** dans le module de son domaine. Le texte des méthodes est celui de
  la version précédente (reformaté de façon uniforme) ; seules les liaisons entre couches
  (`super()`, `orig_…`) ont été remplacées par des appels explicites à des méthodes nommées.
* Plus aucun patch dynamique, plus de script d'assemblage : chaque module importe explicitement
  ce qu'il utilise.
* Les quatre constructeurs successifs sont devenus des **phases d'initialisation nommées**
  (`main_window.py`), exécutées dans l'ordre exact de l'ancienne cascade.
* Mécanisme de **validation terrain** par module (empreintes SHA-256, contrôle au démarrage).
* **Autotest** de non-régression livré (`outils/autotest.py`).

## Code mort supprimé (≈ 1 400 lignes)

Ces éléments n'étaient jamais exécutés dans la version précédente :

* 49 anciennes versions de méthodes entièrement remplacées par une couche plus récente
  (ex. 5 versions de `_build_permanent_top_bar`, 3 de `_scan_next`, 2 superviseurs…).
* 5 correctifs de `hf_bulletins_and_portable_core` qui ne s'installaient jamais, car ils visaient
  des méthodes inexistantes : `_draw_selection_overlay`, `_refresh_canvas_image`,
  `_rf_verify_step`, `_scan_finish`, `_scan_finish_station`.
* Méthodes jamais appelées : `_auto_save_received_png_to_archive`, `_carrier_scan_worker`,
  `_checkpoint`, `_create_default_emblem_logo`, `_help_for_label`, `_diag_scan_next`.
* Reclassement « 2300 Hz » du scan (`_re_rank_last_scan_result_with_2300hz_intelligence`) :
  voir le point 2 ci-dessous.

## Corrections

1. **Démarrage sans PortAudio** : si la bibliothèque audio est absente, `sounddevice` lève
   `OSError` (et non `ImportError`) ; l'ancien programme s'arrêtait. Le démarrage se fait
   désormais avec l'audio désactivé.
2. **Journal tournant** : un message émis depuis un thread (connexion CAT, préparation RF)
   était écrit deux fois dans le journal tournant. Il n'est plus écrit qu'une fois.
3. **Chemins** : l'espace portable et le bouton « Compiler le .exe » se basent sur le dossier
   du lanceur (même emplacement qu'avant, sans dépendre du nom `wefax_modules`).

## Vérifications effectuées

Comparaison automatique ancienne / nouvelle version, sous Linux sans écran (Xvfb) :

* Démarrage : titre, géométrie, arbre complet des widgets, menus, fichiers créés et journal
  de démarrage **identiques**.
* Réception d'une carte synthétique complète (START, phasage, 240 lignes, STOP) :
  PNG décodé, traité et signé **identiques au pixel près**, métadonnées identiques
  (hors horodatages), journal identique.
* Scan des 7 fréquences avec IC-705 simulé : mêmes QSY, mêmes classements, même fréquence
  retenue, même séquence de journal.
* Ouverture des fenêtres et actionnement de 40 commandes : aucun écart, aucune exception.

Non vérifiable ici : liaison série réelle avec l'IC-705, carte son USB, rendu sous Windows.
Un premier essai sur le poste est nécessaire avant de valider les modules.

## Points constatés, conservés tels quels — à décider

Le comportement a été conservé à l'identique ; ces points méritent une décision :

1. **Superviseur neutralisé** : le socle hybride remplace `_supervisor` par une version vide.
   Avec lui ont disparu : la sauvegarde de sécurité `reception_en_cours.png` toutes les 60 s,
   l'archivage d'un fragment après 90 s de perte de signal, et la ligne `TELEMETRIE` du journal.
2. **Reclassement 2300 Hz inactif** : l'en-tête de `hf_bulletins_and_portable_core` annonce que
   GYA2 (vraie porteuse 2300 Hz) est préféré à GYA3 (raie fixe 1896 Hz). Ce code ne s'exécutait
   jamais (il attendait des variables `scan_current` / `scan_samples` jamais renseignées et un
   format de résultats différent). La sélection actuelle repose sur `assess_scan_audio`
   (`dsp/scan_diagnostics.py`). La méthode `evaluate_wefax_scan_candidate`
   (`weather/reliability.py`) reste disponible pour une intégration propre dans `app/scanner.py`.
3. **Bandeau supérieur construit deux fois** : la version 2.5 construit le bandeau 2.4 puis en
   détruit une partie pour le réorganiser (`_build_permanent_top_bar`, `_build_right_map_area`).
   Fonctionnel, mais une réécriture directe allégerait le démarrage.
4. L'en-tête du module hybride parle d'un blocage anti-scission dès la ligne 3 ; le code
   bloque à partir de la ligne 15.
