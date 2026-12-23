# Pit Wall Strategy

[![live demo](https://img.shields.io/badge/live-demo-e10600?style=flat-square)](https://skypold.github.io/pit-wall-strategy/) ![MIT](https://img.shields.io/badge/licence-MIT-blue?style=flat-square) ![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white) [![FastF1](https://img.shields.io/badge/data-FastF1-ff8000?style=flat-square)](https://github.com/theOehrly/Fast-F1) ![No build](https://img.shields.io/badge/HTML-single%20file%2C%20no%20build-555?style=flat-square)

**An F1 race strategy simulator, calibrated on every race of the 2026 season with real timing data.**

Personal project by Paul-Émile Ducatel, industrial engineer (EILCO). The app is in French; this page summarises the method and results in English. Version française : [LISEZMOI.md](LISEZMOI.md).

**Live demo:** [skypold.github.io/pit-wall-strategy](https://skypold.github.io/pit-wall-strategy/) (pick a 2026 race in the *Course* section).

![Home screen](docs/accueil.png)

## Results on the 2026 season

| | |
|---|---|
| Races calibrated | 21 of 22 (São Paulo was run in the wet) |
| Reliable calibrations | 19 (Monaco and Bahrain are flagged) |
| Mean lap-time error (RMSE) | **±0.33 s per lap** (0.25 to 0.48 s) |
| Fuel effect measured | ~0.03 s/kg, in line with published F1 figures |
| Best real top-10 strategy within 1 s of the model optimum | **8 of 16 races** (excluding red-flag races) |
| … within 2 s | **11 of 16 races** |
| Races with Safety Car / VSC / red flag | 52 % / 71 % / 19 % |

Per-race details: [`donnees/calibrations/2026/bilan_2026.csv`](donnees/calibrations/2026/bilan_2026.csv).

![Model vs reality, Singapore 2026](docs/modele-vs-realite.png)

## How it works

### 1. Calibration on real races (`donnees/calibrer.py`, Python + FastF1)

For each race, the script downloads timing data with [FastF1](https://github.com/theOehrly/Fast-F1), keeps only clean laps (green flag, no pit stop, not being lapped, not in dirty air, dry track) and fits a regularised linear model:

```
lap time = driver level + compound offset + compound wear × tyre age
           + track trend(lap) + warm-up × (first flying lap on new tyres)
```

- The **track trend** (fuel burn + track rubbering in) is piecewise linear with breaks at laps 10 and 20: the track improves much faster early in the race. Without it, a compound used mostly early looks like it barely wears.
- **Weak priors** (typical F1 values) stabilise the fit when every driver ran the same strategy; they have little weight when the race is informative.
- Also measured: dirty-air loss, pit-stop loss, observed tyre life, and lap-by-lap neutralisations.
- Each calibration is checked for plausibility (fuel effect, number of clean laps, compounds measured) and flagged if doubtful.

**Validation.** Every real top-10 strategy is replayed in the calibrated model (no traffic) and compared with the model's optimal strategy. A good model ranks the strategies that actually worked near the top.

### 2. The simulator (`app/index.html`, a single HTML/JavaScript file, no server)

- Optimal 1- and 2-stop strategy search, with traffic and pit-window effects.
- Monte-Carlo simulation (1,000 races) of Safety Car, VSC and red-flag risk.
- Undercut / overcut duel with a lap-by-lap replay, front-wing damage, penalties, rain and crossover points.
- Two-car team (double stack, team orders), driving modes, tyre allocation, sensitivity analysis, saved scenarios.
- **Import of a real race**: every setting takes the measured values, and the *Model vs reality* section shows the validation.

![Optimal strategy](docs/strategie-optimale.png)

## Run it locally (Windows)

1. Install Python 3.10+ from python.org (tick *Add python.exe to PATH*).
2. `1_installer.bat` creates a virtual environment and installs FastF1.
3. `2_calibrer_une_course.bat` calibrates one race; `4_calibrer_toute_la_saison.bat` calibrates a whole season and writes the summary.
4. `3_ouvrir_l_application.bat` opens the app; import a `.json` file from `donnees/calibrations`.

## Version history of the calibration

| Version | Change | Singapore 2026 error |
|---|---|---|
| v1 | All laps used | ±0.81 s |
| v2 | Dirty-air and blue-flag laps removed; warm-up and tyre life measured | ±0.39 s |
| v3 | Minimum laps per compound, weak priors | ±0.39 s |
| v4 | Piecewise track trend | ±0.37 s |
| v5 | Whole season, wet races, reliability flags, automatic validation | ±0.37 s |

## Known limitations

- Tyre wear is linear up to the observed tyre life; a measured "cliff" would improve races such as Azerbaijan or Qatar.
- Traffic is simple: a slower car holds you up until the pace difference is large enough to pass.
- The simulator models an average top-5 car; driver-specific pace is measured but not used.

## Data and licence

Timing data via FastF1. This project is not affiliated with Formula 1, the FIA or any team. Code under the MIT licence.

<!-- portfolio -->
## Other F1 projects

- [Race Engineer](https://github.com/Skypold/f1-race-engineer) · 2026 session replay, pit stops, strategy and analyst
- [Prediction from free practice](https://github.com/Skypold/f1-prediction-essais-libres) · qualifying and race prediction from FP1–FP3 (in French)
- [Braking Lab](https://github.com/Skypold/f1-braking-lab) · two drivers' braking compared corner by corner
- [Twin Garage](https://github.com/Skypold/f1-twin-garage) · 3D garage for an F1 2026 digital twin
- [Ride Height vs Plank Wear](https://github.com/Skypold/f1-ride-height-plank) · ground effect, ride height and plank wear model
- [PU Thermal Efficiency](https://github.com/Skypold/f1-pu-thermal-efficiency) · what one point of ICE efficiency is worth
- [Le Muret](https://github.com/Skypold/le-muret-releases) · simracing telemetry and strategy app (formerly Pit Wall Télémétrie) for AC EVO, F1 25, Forza Horizon 6 and F1 Manager 2024
