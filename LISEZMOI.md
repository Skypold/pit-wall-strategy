# Pit Wall Strategy

Simulateur de stratégie de course de Formule 1, calibré sur de vraies courses grâce à la librairie Python FastF1.

Projet personnel de Paul-Émile Ducatel. Démo en ligne : [skypold.github.io/pit-wall-strategy](https://skypold.github.io/pit-wall-strategy/). L'application tourne entièrement dans le navigateur, sans serveur. Le script de calibration tourne en local sur le PC.

## Ce que fait l'application

- Cherche la stratégie optimale à 1 ou 2 arrêts (usure des pneus, carburant, temps aux stands).
- Prend en compte le trafic et la fenêtre d'arrêt, la safety car, la VSC et le drapeau rouge (Monte-Carlo sur 1 000 courses).
- Simule l'undercut et l'overcut, les dégâts d'aileron avant, les pénalités, la pluie, deux voitures d'une même écurie, les modes attaque ou économie et les trains de pneus disponibles.
- Propose une analyse de sensibilité, un replay tour par tour et la sauvegarde de scénarios.
- **Importe un vrai Grand Prix** et compare le modèle aux stratégies réellement utilisées par le top 10.

## Installation (Windows, une seule fois)

1. Installe Python 3.10 ou plus récent depuis https://www.python.org/downloads/
   Pendant l'installation, coche **« Add python.exe to PATH »**.
2. Double-clique sur **`1_installer.bat`**.
   Il crée un environnement Python propre au projet (dossier `.venv`) et installe FastF1. Il faut une connexion internet.

## Utilisation

1. Double-clique sur **`2_calibrer_une_course.bat`**.
   Tape une saison (ex. `2025`), puis le numéro de la manche dans la liste affichée.
   La première fois, le téléchargement prend une à deux minutes ; ensuite, la course reste en cache dans `donnees\cache`.
   Tu peux aussi passer la saison et la manche directement : `2_calibrer_une_course.bat 2025 9`
   Pour calibrer d'un coup toutes les courses déjà courues d'une saison, utilise plutôt **`4_calibrer_toute_la_saison.bat`**. Les courses déjà calibrées sont sautées, et un bilan (`bilan_2026.csv`) donne la précision de chaque course et la fréquence des safety cars, VSC et drapeaux rouges.
   Les fichiers sont rangés par saison et par course : `donnees\calibrations\2026\01. Australian\`.
2. Double-clique sur **`3_ouvrir_l_application.bat`**.
3. Dans la section **Course**, clique sur **« Importer un Grand Prix réel »** et choisis le fichier `.json` créé dans `donnees\calibrations`.
   Tous les réglages et le modèle de pneus prennent les valeurs mesurées, et la section **« Le modèle face à la réalité »** apparaît.

## Ce que mesure le script

Le script garde les tours « propres » : drapeau vert, sans arrêt, hors tour 1, sans tours anormalement lents, sans les pilotes en train de prendre un tour (drapeaux bleus) et sans les tours passés à moins d'une seconde d'une autre voiture. Sur ces tours, une régression linéaire estime :

```
temps du tour = niveau du pilote + écart du pneu + usure du pneu × âge du pneu
                + tendance(numéro du tour) + mise en température × (premier tour lancé du relais)
```

- **Tendance** : carburant qui brûle et piste qui se gomme. C'est une ligne brisée, cassée aux tours 10 et 20, parce que la piste s'améliore beaucoup plus vite en début de course. Sans elle, un pneu surtout utilisé en début de course paraît s'user moins qu'en réalité.
- **Usure par pneu** et **écart entre pneus** (à pneus neufs), pour Soft, Medium et Hard.
- **Durée de vie observée** : l'âge le plus élevé atteint en course. L'application ne fait pas tomber le pneu de la « falaise » avant cet âge.
- **Effet carburant** : la pente moyenne de la tendance, convertie en secondes par kilo (avec 100 kg au départ).
- **Mise en température** : le temps perdu au premier tour lancé sur un train neuf.
- **Air sale** : de combien un tour à moins d'une seconde d'une autre voiture est plus lent que prévu.
- **Temps perdu aux stands** : tour d'entrée + tour de sortie − 2 × tour normal, médiane des arrêts sous drapeau vert.
- **Neutralisations tour par tour** (safety car, VSC, drapeau rouge), pour rejouer la vraie course.
- **Précision (RMSE)** : écart moyen entre les temps prédits et réels, en secondes par tour.

Deux garde-fous évitent les résultats absurdes :
- un pneu avec moins de 30 tours propres n'est pas mesuré, et l'application ne l'utilise pas pour cette course ;
- des valeurs « a priori » typiques d'une F1 (écarts et usures des pneus, effet carburant) guident la régression quand les données sont ambiguës. Elles pèsent peu dès que la course apporte assez d'information.

Le fichier `_tours.csv` contient tous les tours utilisés, avec le temps prédit par le modèle et l'écart, pour vérifier ou tracer les données soi-même.

## Validation sur la saison 2026

Les 22 courses de la saison ont été calibrées avec `4_calibrer_toute_la_saison.bat`. Le détail est dans `donnees\calibrations\2026\bilan_2026.csv`.

| | Résultat |
|---|---|
| Courses calibrées | 21 sur 22 (São Paulo, course sous la pluie, n'a pas assez de tours secs) |
| Calibrations fiables | 19 (Monaco et Bahreïn sont signalées douteuses : effet carburant aberrant) |
| Précision moyenne par tour | **±0,33 s** (de ±0,25 à ±0,48 s selon les courses) |
| Effet carburant mesuré | 0,023 à 0,045 s/kg sur les courses fiables, autour de 0,03 s/kg |
| Meilleure stratégie réelle du top 10 à moins d'1 s de l'optimum du modèle | **8 courses sur 16** (sans drapeau rouge) |
| … à moins de 2 s | **11 courses sur 16** |
| Courses avec safety car / VSC / drapeau rouge | 52 % / 71 % / 19 % |

Comment lire la validation : chaque stratégie réelle du top 10 est rejouée dans le modèle calibré, sans trafic. Si la meilleure d'entre elles est proche de l'optimum calculé par le modèle, c'est que le modèle de pneus et de carburant décrit bien la course. Les courses avec drapeau rouge sont mises à part : le changement de pneus gratuit rend les stratégies réelles impossibles à comparer.

Les plus gros écarts (Azerbaïdjan, Qatar, Barcelone, Grande-Bretagne) sont des pistes pour améliorer le modèle : usure non linéaire, règles particulières, ou course très perturbée.

Historique des versions du script, sur Singapour :
- v1 : ±0,81 s par tour ; tous les tours étaient utilisés, y compris dans l'air sale et sous drapeaux bleus.
- v2 : ±0,39 s ; ces tours sont écartés, la mise en température et la durée de vie des pneus sont mesurées.
- v3 : garde-fous ajoutés (pneus avec trop peu de tours, valeurs a priori) après une calibration de l'Australie où le Hard paraissait plus rapide que le Medium.
- v4 : ±0,37 s ; tendance en ligne brisée. Sur l'Australie, le Hard redevient plus lent et moins usé que le Medium, ce qui est physiquement cohérent.
- v5 : calibration de toute la saison, gestion des courses sous la pluie, alertes de fiabilité et validation automatique dans le bilan.

## Limites connues

- Si presque tous les pilotes ont fait la même stratégie, l'usure des pneus et l'effet carburant restent difficiles à séparer : les deux évoluent avec les tours. Les valeurs a priori limitent le problème, mais les courses avec des stratégies variées donnent de meilleurs résultats.
- Une course très perturbée (pluie, nombreuses neutralisations) laisse peu de tours propres : le script le signale.
- L'usure est supposée linéaire. Sur Singapour 2026, les Soft de plus de 30 tours perdent un peu plus que prévu : une « falaise » mesurée serait une bonne amélioration.
- Un pneu peu ou pas utilisé en course (le Hard à Singapour, le Soft en Australie) n'est pas mesuré : l'application ne le propose pas pour cette course.
- Le rythme propre à chaque pilote est mesuré mais n'est pas utilisé : l'application simule une voiture « moyenne » du top 5.
- Le trafic du modèle est volontairement simple : une voiture lente bloque tant que l'écart de rythme ne suffit pas pour dépasser.

## Données

Données de chronométrage via [FastF1](https://github.com/theOehrly/Fast-F1). Ce projet n'est ni affilié à la Formule 1, ni à la FIA, ni à une écurie.
