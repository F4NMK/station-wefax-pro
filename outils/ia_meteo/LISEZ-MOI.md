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
