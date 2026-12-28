# IA de prévision locale : méthode, scores, limites

Fichier produit : `wefax_station/assets/ia_meteo.npz` (156 Ko). Code embarqué : `weather/local_model.py` (réseau en numpy)
et `weather/local_forecast.py` (questions, données, mémoire du lieu). Rien de ce dossier n'est nécessaire à l'usage.

## Données

Observations SYNOP de **Météo-France**, 2012-2024, toutes les 3 h (**Licence Ouverte Etalab** ; copie CSV du dépôt public
`EDF-Lab/force`). Apprentissage : 39 stations de métropole sous 500 m, 2012-2022. Contrôle : 2023-2024.

## Modèle

- Deux couches de 96 neurones, 20 201 paramètres, une seule passe pour toutes les sorties : pluie (0-3, 3-6, 6-12 h ;
  0,2 mm et plus), 10 mm en 12 h, orage, rafales de 60 km/h, brouillard, vent (médiane et intervalle), température, ciel.
- Entrées : saison, hauteur du soleil, climat du lieu, et 14 groupes facultatifs (pression, vent, ciel, pluie…). Pendant
  l'apprentissage, des groupes sont masqués au hasard et les valeurs dégradées comme les donnerait un opérateur.
- Le climat du lieu vient des 4 stations voisines. Il est **varié au hasard** (distance de 0 à 60 km, stations retirées) :
  sans cela le réseau reconnaît chaque ville à son climat et se trompe entre deux stations.
- Choix des questions : baisse moyenne du doute sur 1 200 situations réelles, pondérées par leur ressemblance.
- Orage : risque rapproché du climat (0,6), réglage choisi sur 2022.

## Scores (années jamais apprises, 2023-2024, 39 villes, 228 000 prévisions)

Annoncé / constaté, en %, aux échéances +3, +6 et +12 h (pluie : 0-3, 3-6, 6-12 h) :

| Informations données | Pluie ou temps sec | Vent à une force près | Température à 2 °C près |
| --- | --- | --- | --- |
| aucune (climat) | 85/84 · 85/84 · 78/77 | 83/81 · 83/81 · 83/81 | 44/43 · 44/43 · 44/43 |
| ciel, pluie, vent | 88/88 · 84/85 · 77/78 | 91/91 · 89/88 · 86/85 | 50/48 · 49/48 · 49/47 |
| + pression, tendance, température, visibilité, orage | 88/89 · 85/85 · 79/80 | 92/92 · 90/89 · 87/86 | 80/81 · 71/70 · 62/60 |
| toutes | 88/89 · 85/86 · 79/80 | 93/93 · 91/90 · 88/87 | 82/82 · 73/72 · 65/64 |

Modèle d'essai, 7 villes **et** années jamais apprises : écart de température et fiabilités voisins (2 à 4 points de moins
pour le vent). Un modèle LightGBM ne fait pas mieux : la limite vient des informations, pas de la taille du modèle.

## Limites

- Métropole, sous 500 m ; pas de prévision à plus de 300 km d'une station de référence.
- Rafales : relevées seulement aux heures synoptiques, le vrai maximum entre deux relevés peut manquer.
- Orages rares et mal vus ; quantité de pluie non prévue.
- Contrôlé sur des observations passées, pas encore avec de vrais opérateurs.

## Refaire l'apprentissage

`pip install numpy polars jax optax`, puis dans ce dossier : `python preparer.py`, `python apprendre.py essai`,
`python apprendre.py final`, `python evaluer.py`, `python exporter.py`, `python rejouer.py 07690,07110 5`.
Dossier de travail : `~/ia_meteo_travail` ou la variable `IA_METEO_DIR`. Une quinzaine de minutes sur un PC ordinaire.

## Second réseau : hors de France (2.47.0)

`assets/ia_meteo_monde.npz` (84 Ko), classe `WorldModel`. Même forme, mêmes entrées, plus une entrée « climat inconnu ». Appris sur
58 stations SYNOP de Météo-France sous 500 m (39 de métropole, 19 d'outre-mer : océan Indien, Antilles, Guyane, Saint-Pierre),
2012-2022. Le climat du lieu est remplacé, dans 8 tirages sur 20, par un climat moyen (latitude, saison, heure solaire) volontairement
bruité. Hémisphère sud ramené au nord : saison décalée de six mois, nord et sud échangés pour le vent et le gradient.

Contrôle sur 2022-2024, lieux **écartés de l'apprentissage**, climat inconnu, informations pression, tendance, vent, température,
humidité, pluie. « Après 40 contrôles » : correction bornée apprise sur 40 comparaisons précédentes (biais de température et de vent).

| Lieux | Pluie 3-6 h : juste | Gain sur le climat du lieu | Vent à une force près, puis après 40 contrôles | Température à 6 h, puis après 40 contrôles |
| --- | --- | --- | --- | --- |
| Côte méditerranéenne (modèle appris sans elle) | 93 % | +4 % | 84 → 85 % | 2,09 → 1,92 °C |
| Saint-Pierre-et-Miquelon | 82 % | +13 % | 68 → 78 % | 2,19 → 1,74 °C |
| Amsterdam, Crozet, Kerguelen | 73 % | +5 % | 55 → 69 % | 2,42 → 1,76 °C |
| Réunion, Mayotte, Guadeloupe, Guyane | 82 % | +3 % | 82 → 85 % | 1,21 → 1,05 °C |

À comparer : « la température ne change pas » donne 1,73 °C à Saint-Pierre, 1,74 °C dans l'océan Indien sud. Les premiers jours, le modèle
y fait donc moins bien que cette règle simple. Fiabilités annoncées réduites en conséquence (vent × 0,8, température × 0,75), puis
remplacées peu à peu par la réussite constatée sur place. Le modèle livré, qui a aussi appris ces lieux, n'a pas pu être contrôlé
ailleurs. Rien d'appris entre 22° et 38°, ni au-dessus de 51°.

Refaire : `python preparer_monde.py`, `python apprendre_monde.py essai | sud | final`, `MODE=sud python evaluer_monde.py`,
`python exporter_monde.py <sortie.npz>`, avec `IA_METEO_DIR` (`modele_final.pkl` du premier réseau dans le même dossier).
