"""
Pit Wall Strategy : calibration du modèle sur un vrai Grand Prix (données FastF1).

Ce script télécharge une course réelle, puis mesure :
  - le rythme de base de la voiture, sans carburant ;
  - l'effet du carburant (combiné avec l'évolution de la piste) ;
  - l'écart de rythme entre Soft, Medium et Hard, et leur usure par tour ;
  - la durée de vie observée de chaque pneu ;
  - la mise en température d'un pneu neuf ;
  - le temps perdu dans l'air sale, à moins d'une seconde d'une autre voiture ;
  - le temps réellement perdu lors d'un arrêt aux stands ;
  - les neutralisations (safety car, VSC, drapeau rouge) ;
  - les stratégies réellement utilisées par le top 10.

Il écrit un fichier .json à importer dans l'application (bouton « Importer un Grand Prix réel »),
et un fichier .csv avec tous les tours utilisés, pour les curieux.

Méthode : une régression linéaire régularisée (avec des valeurs « a priori » typiques d'une F1,
dont les données s'écartent dès qu'elles sont assez claires) sur les tours « propres » (drapeau vert, sans arrêt, hors tour 1,
pas en train de prendre un tour, pas dans l'air sale) :
    temps du tour = niveau du pilote + écart du pneu + usure du pneu × âge du pneu
                    + tendance(numéro du tour) + mise en température × (premier tour lancé du relais)

La tendance (carburant qui brûle + piste qui se gomme) est une ligne brisée à 3 segments, cassée aux
tours 10 et 20 : en début de course, la piste s'améliore beaucoup plus vite. Sans cela, un pneu utilisé
surtout en début de course paraîtrait s'user moins qu'en réalité.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ICI = Path(__file__).resolve().parent
DOSSIER_SORTIE = ICI / "calibrations"
DOSSIER_CACHE = ICI / "cache"

LETTRE = {"SOFT": "S", "MEDIUM": "M", "HARD": "H", "INTERMEDIATE": "I", "WET": "W"}
CARBURANT_DEPART_KG = 100.0  # même hypothèse que l'application
AIR_SALE_S = 1.0  # à moins d'1 s de la voiture de devant, le tour est perturbé
CASSURES_TENDANCE = (10, 20)  # tours où la pente de la tendance peut changer
VERSION = 5
TOURS_MIN_PAR_PNEU = 30  # en dessous, le pneu n'est pas mesuré : l'application garde ses valeurs par défaut

# Valeurs « a priori » : ce qu'on sait d'une F1 typique, avec la marge d'incertitude admise.
# La régression s'en écarte dès que les données de la course sont assez claires ; elles évitent
# des résultats absurdes quand tous les pilotes ont fait la même stratégie.
BRUIT_TOUR_S = 0.4  # dispersion typique d'un tour propre
A_PRIORI = {
    "ecart": {"S": 0.0, "M": 0.5, "H": 0.9}, "ecart_sigma": 0.35,          # s, par rapport au Soft
    "usure": {"S": 0.08, "M": 0.05, "H": 0.03},                             # s par tour de vie
    "usure_sigma": {"S": 0.05, "M": 0.035, "H": 0.025},
    "carburant": 0.03, "carburant_sigma": 0.012,                            # s par kg
    "chauffe": 0.4, "chauffe_sigma": 0.4,                                   # s au premier tour lancé
}


# ---------- Contexte de chaque tour ----------
def contexte(laps: pd.DataFrame) -> pd.DataFrame:
    """Ajoute à chaque tour : l'écart avec la voiture de devant, s'il est en train de prendre un tour,
    et sa place dans le relais (0 = tour de sortie des stands)."""
    d = laps.copy()
    d = d.sort_values(["LapNumber", "Time"])
    d["ecart_devant"] = d.groupby("LapNumber")["Time"].diff().dt.total_seconds()
    fins_leader = np.sort(d.groupby("LapNumber")["Time"].min().dropna().to_numpy())
    tours_leader = np.searchsorted(fins_leader, d["Time"].to_numpy(), side="right")
    d["double"] = d["Time"].notna().to_numpy() & (tours_leader > d["LapNumber"].to_numpy())  # drapeaux bleus
    d = d.sort_values(["Driver", "LapNumber"])
    d["k_relais"] = d.groupby(["Driver", "Stint"]).cumcount()
    return d


def fin_piste_humide(laps: pd.DataFrame) -> int:
    """Dernier tour où la piste est encore humide : au moins 20 % des voitures en Intermédiaires ou Pluie,
    plus 5 tours de séchage. 0 si la course était sèche."""
    pluie = laps["Compound"].isin(["INTERMEDIATE", "WET"])
    part = pluie.groupby(laps["LapNumber"]).mean()
    humides = part[part >= 0.2].index
    return int(humides.max()) + 5 if len(humides) else 0


def tours_propres(laps: pd.DataFrame, pilotes: list[str]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Tours sous drapeau vert, sans passage aux stands, hors tour 1, pneus secs, temps cohérents.
    Renvoie (tours propres en air libre, tours propres dans l'air sale)."""
    d = contexte(laps)
    fin_humide = fin_piste_humide(laps)
    if fin_humide:
        d = d[d["LapNumber"] > fin_humide]  # slicks sur piste encore humide : la piste sèche, les temps chutent
    d = d[d["Driver"].isin(pilotes)]
    d = d[d["LapTime"].notna() & d["TyreLife"].notna() & d["Compound"].isin(["SOFT", "MEDIUM", "HARD"])]
    d = d[d["PitInTime"].isna() & d["PitOutTime"].isna()]
    d = d[d["LapNumber"] > 1]
    d = d[d["TrackStatus"].astype(str).str.fullmatch(r"1+")]  # vert pendant tout le tour
    d = d[~d["double"]]
    if "IsAccurate" in d.columns:
        d = d[d["IsAccurate"].fillna(False).astype(bool)]
    d = d.copy()
    d["t"] = d["LapTime"].dt.total_seconds()
    med = d.groupby("Driver")["t"].transform("median")
    d = d[d["t"] < med * 1.07].copy()  # erreurs, tours de rentrée lents
    d["age"] = d["TyreLife"] - 1  # dans l'application, un pneu neuf a l'âge 0
    d["c"] = d["Compound"].map(LETTRE)
    d["chauffe"] = (d["k_relais"] == 1).astype(float)  # premier tour lancé sur ce train de pneus
    sale = d["ecart_devant"].notna() & (d["ecart_devant"] < AIR_SALE_S)
    return d[~sale], d[sale]


def regression(d: pd.DataFrame, L: int):
    """Moindres carrés régularisés (a priori ci-dessus), en deux passes : la seconde enlève les tours aberrants."""
    comptes = d["c"].value_counts()
    trop_peu = [c for c in ["S", "M", "H"] if 0 < comptes.get(c, 0) < TOURS_MIN_PAR_PNEU]
    d = d[~d["c"].isin(trop_peu)]
    pilotes = sorted(d["Driver"].unique())
    composes = [c for c in ["S", "M", "H"] if (d["c"] == c).any()]
    ref = composes[0]  # le pneu le plus tendre utilisé sert de référence
    avec_chauffe = d["chauffe"].sum() >= 5
    cassures = [k for k in CASSURES_TENDANCE if k < L - 10]

    def matrice(x):
        cols = [(x["Driver"] == p).astype(float).to_numpy() for p in pilotes]  # niveau de chaque pilote
        cols += [(x["c"] == c).astype(float).to_numpy() for c in composes if c != ref]  # écart des pneus
        cols += [((x["c"] == c) * x["age"]).astype(float).to_numpy() for c in composes]  # usure par pneu
        tour = x["LapNumber"].astype(float).to_numpy()
        cols.append(tour)  # carburant + évolution de piste…
        cols += [np.maximum(0.0, tour - k) for k in cassures]  # …avec une pente qui change en début de course
        if avec_chauffe:
            cols.append(x["chauffe"].to_numpy())  # mise en température
        return np.column_stack(cols)

    # Lignes « a priori » : une pseudo-observation par paramètre, pondérée par BRUIT_TOUR_S / sigma
    k, autres = len(pilotes), [c for c in composes if c != ref]
    n_t = 1 + len(cassures)
    n_par = k + len(autres) + len(composes) + n_t + (1 if avec_chauffe else 0)
    lignes, cibles = [], []

    def a_priori(j, moyenne, sigma):
        ligne = np.zeros(n_par)
        ligne[j] = BRUIT_TOUR_S / sigma  # j peut être une liste : l'a priori porte alors sur la somme
        lignes.append(ligne)
        cibles.append(moyenne * BRUIT_TOUR_S / sigma)

    for i, c in enumerate(autres):
        a_priori(k + i, A_PRIORI["ecart"][c] - A_PRIORI["ecart"][ref], A_PRIORI["ecart_sigma"])
    for i, c in enumerate(composes):
        a_priori(k + len(autres) + i, A_PRIORI["usure"][c], A_PRIORI["usure_sigma"][c])
    j_pente = k + len(autres) + len(composes)
    # a priori sur la pente de fin de course (la somme des pentes), là où il ne reste que l'effet carburant
    a_priori(list(range(j_pente, j_pente + n_t)), -A_PRIORI["carburant"] * CARBURANT_DEPART_KG / L,
             A_PRIORI["carburant_sigma"] * CARBURANT_DEPART_KG / L)
    if avec_chauffe:
        a_priori(j_pente + n_t, A_PRIORI["chauffe"], A_PRIORI["chauffe_sigma"])
    P, q = np.array(lignes), np.array(cibles)

    garde = d
    for passe in range(2):
        X, y = matrice(garde), garde["t"].to_numpy()
        coef, *_ = np.linalg.lstsq(np.vstack([X, P]), np.concatenate([y, q]), rcond=None)
        res = y - X @ coef
        if passe == 0:
            mad = np.median(np.abs(res - np.median(res))) * 1.4826 or 0.3
            garde = garde[np.abs(res) < 3 * mad]
    rmse = float(np.sqrt(np.mean(res ** 2)))

    i = k
    ecarts = {ref: 0.0, **dict(zip(autres, coef[i:i + len(autres)]))}
    i += len(autres)
    usures = dict(zip(composes, coef[i:i + len(composes)]))
    i += len(composes)
    pentes = coef[i:i + n_t]
    chauffe = float(coef[i + n_t]) if avec_chauffe else None
    # Tendance tour par tour, puis sa meilleure droite : c'est ce que l'application sait représenter
    tours_course = np.arange(1, L + 1, dtype=float)
    tendance = pentes[0] * tours_course + sum(p * np.maximum(0.0, tours_course - c) for p, c in zip(pentes[1:], cassures))
    pente, ordonnee = np.polyfit(tours_course, tendance, 1)

    def prevoir(x):
        return matrice(x) @ coef

    return dict(ref=ref, niveaux=dict(zip(pilotes, coef[:k])), ecarts=ecarts, usures=usures, pente=float(pente),
                ordonnee=float(ordonnee), gain_debut=float(tendance[0] - tendance[min(10, L) - 1] + 9 * pente),
                chauffe=chauffe, rmse=rmse, nb={c: int((garde["c"] == c).sum()) for c in composes}, trop_peu=trop_peu,
                tours=garde, prevoir=prevoir)


# ---------- Temps perdu aux stands ----------
def perte_aux_stands(laps: pd.DataFrame, pilotes: list[str]) -> float | None:
    """(tour d'entrée + tour de sortie) − 2 × tour normal du pilote, sous drapeau vert."""
    pertes = []
    for p in pilotes:
        lp = laps[laps["Driver"] == p].sort_values("LapNumber")
        t = lp["LapTime"].dt.total_seconds()
        normal = t[lp["PitInTime"].isna() & lp["PitOutTime"].isna() & (lp["LapNumber"] > 1)].median()
        if pd.isna(normal):
            continue
        for _, entree in lp[lp["PitInTime"].notna()].iterrows():
            sortie = lp[lp["LapNumber"] == entree["LapNumber"] + 1]
            if sortie.empty or pd.isna(sortie.iloc[0]["PitOutTime"]):
                continue
            s = sortie.iloc[0]
            if str(entree["TrackStatus"]).strip("1") or str(s["TrackStatus"]).strip("1"):
                continue  # arrêt sous neutralisation : pas représentatif
            if pd.isna(entree["LapTime"]) or pd.isna(s["LapTime"]):
                continue
            pertes.append(entree["LapTime"].total_seconds() + s["LapTime"].total_seconds() - 2 * normal)
    pertes = [x for x in pertes if 8 < x < 45]
    return float(np.median(pertes)) if pertes else None


# ---------- Neutralisations, stratégies, météo ----------
def neutralisations(laps: pd.DataFrame, vainqueur: str) -> dict:
    st = laps[laps["Driver"] == vainqueur].sort_values("LapNumber")["TrackStatus"].astype(str)

    def code(x):  # un caractère par tour : N normal, S safety car, V VSC, R drapeau rouge
        return "R" if "5" in x else "S" if "4" in x else "V" if ("6" in x or "7" in x) else "N"

    return {
        "tours_safety_car": int(st.str.contains("4").sum()),
        "tours_vsc": int(st.str.contains("6|7").sum()),
        "drapeau_rouge": bool(st.str.contains("5").any()),
        "par_tour": "".join(code(x) for x in st),
    }


def strategies(laps: pd.DataFrame, resultats: pd.DataFrame) -> list[dict]:
    out = []
    for _, r in resultats.iterrows():
        p = r["Abbreviation"]
        lp = laps[laps["Driver"] == p].sort_values("LapNumber")
        if lp.empty:
            continue
        relais = []
        for _, g in lp.groupby("Stint", sort=True):
            relais.append({"c": LETTRE.get(str(g["Compound"].iloc[0]), "?"), "len": int(len(g))})
        out.append({"pilote": p, "position": int(r["Position"]) if pd.notna(r["Position"]) else None,
                    "equipe": str(r.get("TeamName", "")), "relais": relais})
    return out


def meteo(session) -> dict:
    w = getattr(session, "weather_data", None)
    if w is None or len(w) == 0:
        return {}
    laps = session.laps
    debut, fin = laps["LapStartTime"].min(), laps["Time"].max()
    if pd.notna(debut) and pd.notna(fin):
        w = w[(w["Time"] >= debut) & (w["Time"] <= fin)]  # pendant la course seulement
    if len(w) == 0:
        return {}
    return {"air": round(float(w["AirTemp"].mean()), 1), "piste": round(float(w["TrackTemp"].mean()), 1),
            "pluie": bool(w["Rainfall"].astype(bool).any()) or bool(laps["Compound"].isin(["INTERMEDIATE", "WET"]).any())}


# ---------- Validation : le même calcul que la section « Le modèle face à la réalité » de l'application ----------
# Modèle de l'application, sans trafic ni neutralisation : pneus par défaut, remplacés par les valeurs mesurées.
PNEUS_APPLI = {"S": (0.0, 0.085, 18), "M": (0.55, 0.05, 30), "H": (0.95, 0.03, 44)}  # écart, usure, durée de vie


FACTEUR_TOUR = {"S": 1.4, "V": 1.35}  # temps d'un tour neutralisé, en multiple du rythme de base (comme l'application)
FACTEUR_ARRET = {"S": 0.5, "V": 0.6}  # part du temps d'arrêt perdue sous safety car / VSC


def valider(r: dict) -> dict | None:
    """Rejoue les stratégies réelles du top 10 dans le modèle calibré (sans trafic) et les compare à l'optimum
    du modèle : d'abord en course verte, puis avec les vraies neutralisations (hors drapeau rouge)."""
    L, ref = r["tours"], r["pneu_reference"]
    composes = [c for c in "SMH" if c in r["pneus"]]
    if len(composes) < 2:
        return None
    off0 = PNEUS_APPLI[ref][0]
    base, carb, pit = r["base"] - off0, r["carburant_s_par_kg"], r["perte_stands"] or 22.0
    carburant = carb * CARBURANT_DEPART_KG * (1 - np.arange(L) / L)
    usure = {}
    for c in composes:
        v = r["pneus"][c]
        o, u, vie = off0 + v["ecart_vs_reference"], v["usure_par_tour"], max(PNEUS_APPLI[c][2], v["vie_observee_tours"])
        age = np.arange(L)
        usure[c] = o + u * age + np.where(age > vie, 0.18 * (age - vie), 0.0)  # « falaise » au-delà de la durée de vie

    def evaluer(statut: str):
        """Renvoie (optimum, fonction qui chronomètre une stratégie) pour un profil de neutralisations."""
        neutre = np.array([statut[i] in "SV" if i < len(statut) else False for i in range(L)])
        const = np.array([base * FACTEUR_TOUR.get(statut[i], 1) if i < len(statut) else 0 for i in range(L)])
        # relais[c][debut, n] : temps d'un relais de n tours commençant au tour d'indice debut
        relais = {}
        for c in composes:
            m = np.full((L, L + 1), np.nan)
            for i in range(L):
                n = L - i
                t = np.where(neutre[i:], const[i:], base + carburant[i:] + usure[c][:n])
                m[i, 1:n + 1] = np.cumsum(t)
            relais[c] = m
        cout_arret = np.array([pit * FACTEUR_ARRET.get(statut[i], 1) if i < len(statut) else pit for i in range(L)])

        def chrono(st):
            t, i = 0.0, 0
            for k, (c, n) in enumerate(st):
                t += relais[c][i, n] + (cout_arret[i] if k else 0)
                i += n
            return t

        meilleur = None
        for a in composes:
            for b in composes:
                if a != b:
                    for p in range(3, L - 2):
                        t = relais[a][0, p] + cout_arret[p] + relais[b][p, L - p]
                        if meilleur is None or t < meilleur[0]:
                            meilleur = (t, [(a, p), (b, L - p)])
        for a in composes:
            for b in composes:
                for c in composes:
                    if len({a, b, c}) < 2:
                        continue
                    for p1 in range(3, L - 5):
                        p2 = np.arange(p1 + 3, L - 2)
                        t = (relais[a][0, p1] + cout_arret[p1] + relais[b][p1, p2 - p1] + cout_arret[p2]
                             + relais[c][p2, L - p2])
                        j = int(np.argmin(t))
                        if t[j] < meilleur[0]:
                            meilleur = (float(t[j]), [(a, p1), (b, int(p2[j]) - p1), (c, L - int(p2[j]))])
        return meilleur, chrono

    reels = []
    for s_ in r["strategies"]:
        st = [(x["c"], x["len"]) for x in s_["relais"] if x["len"] > 0]
        if not st or any(c not in usure for c, _ in st):
            continue
        st[-1] = (st[-1][0], st[-1][1] + L - sum(n for _, n in st))  # pilotes doublés : on complète la distance
        if st[-1][1] >= 1:
            reels.append((s_, st))
    if not reels:
        return None

    def resume(meilleur, chrono, suffixe=""):
        ecarts = [{"pilote": s_["pilote"], "position": s_["position"], "ecart_s": round(chrono(st) - meilleur[0], 2)}
                  for s_, st in reels]
        v = next((x for x in ecarts if x["position"] == 1), ecarts[0])
        top = min(ecarts, key=lambda x: x["ecart_s"])
        return {f"optimum{suffixe}": "-".join(c for c, _ in meilleur[1]),
                f"optimum_tours{suffixe}": [int(x) for x in np.cumsum([n for _, n in meilleur[1]])[:-1]],
                f"ecart_vainqueur_s{suffixe}": v["ecart_s"],
                f"meilleure_strategie_reelle{suffixe}": top["pilote"], f"ecart_meilleure_reelle_s{suffixe}": top["ecart_s"],
                f"rang_vainqueur{suffixe}": 1 + sum(1 for x in ecarts if x["ecart_s"] < v["ecart_s"] - 0.05)}

    out = {"vainqueur": next((s_["pilote"] for s_, _ in reels if s_["position"] == 1), reels[0][0]["pilote"]),
           "strategies_comparees": len(reels)}
    out.update(resume(*evaluer("N" * L)))
    statut = (r.get("neutralisations") or {}).get("par_tour", "")
    if "R" in statut:
        out["avec_neutralisations"] = "non calculé : drapeau rouge (changement de pneus gratuit)"
    elif any(ch in "SV" for ch in statut):
        out.update(resume(*evaluer(statut), suffixe="_neutralisations"))
    return out


# ---------- Fiabilité ----------
def alertes(r: dict) -> tuple[list[str], list[str]]:
    """(alertes, remarques) : une alerte rend la calibration douteuse, une remarque est une simple information."""
    a, rem = [], []
    if not (0.01 <= r["carburant_s_par_kg"] <= 0.06):
        a.append(f"effet carburant hors des valeurs habituelles ({r['carburant_s_par_kg']:.3f} s/kg, attendu 0,01 à 0,06)")
    if len(r["pneus"]) < 2:
        a.append("un seul type de pneu sec mesuré")
    if r["precision_rmse_s"] > 0.5:
        a.append(f"précision faible (±{r['precision_rmse_s']:.2f} s par tour)")
    if r["tours_utilises"] < 250:
        a.append(f"peu de tours propres ({r['tours_utilises']})")
    if r.get("fin_piste_humide"):
        rem.append(f"piste humide jusqu'au tour {r['fin_piste_humide']} environ : ces tours sont écartés")
    if r["perte_stands"] is None:
        rem.append("temps perdu aux stands non mesuré (aucun arrêt sous drapeau vert) : valeur par défaut")
    return a, rem


# ---------- Calibration complète ----------
def calibrer(session) -> tuple[dict, pd.DataFrame]:
    laps, res = session.laps, session.results.copy()
    res = res[pd.to_numeric(res["Position"], errors="coerce").notna()].sort_values("Position")
    tous = res["Abbreviation"].tolist()
    top10 = res.head(10)
    L = int(getattr(session, "total_laps", None) or laps["LapNumber"].max())

    d, sale = tours_propres(laps, tous)
    if len(d) < 50:
        raise RuntimeError("Pas assez de tours propres dans cette course (pluie, neutralisations ?). Essaie une autre course.")
    r = regression(d, L)

    # Air sale : de combien les tours à moins d'1 s d'une autre voiture sont plus lents que prévu
    sale = sale[sale["Driver"].isin(r["niveaux"]) & sale["c"].isin(r["usures"])].copy()
    air_sale = float(np.median(sale["t"].to_numpy() - r["prevoir"](sale))) if len(sale) >= 20 else None

    # Conversion vers le modèle de l'application :
    #   temps = base + carburant × kg_restants + écart_pneu + usure × âge
    #   kg_restants = 100 × (1 − tour / L), donc la pente par tour vaut −carburant × 100 / L
    carburant = -r["pente"] * L / CARBURANT_DEPART_KG
    ref_pilotes = [p for p in top10["Abbreviation"].head(5) if p in r["niveaux"]] or list(r["niveaux"])[:5]
    niveau = float(np.mean([r["niveaux"][p] for p in ref_pilotes]))
    base = niveau + r["ordonnee"] + r["pente"] * L  # temps au tour réservoir vide, sur le pneu de référence

    # Durée de vie observée : l'âge le plus élevé atteint en course sur des tours propres.
    vie = r["tours"].groupby("c")["age"].max()
    composes = {c: {"ecart_vs_reference": round(float(r["ecarts"][c]), 3),
                    "usure_par_tour": round(max(0.005, float(r["usures"][c])), 4),
                    "vie_observee_tours": int(vie.get(c, 0)) + 1,
                    "tours_mesures": r["nb"][c]} for c in r["ecarts"]}
    pit = perte_aux_stands(laps, tous)
    ev = session.event
    resultat = {
        "source": "FastF1",
        "version": VERSION,
        "annee": int(pd.Timestamp(ev["EventDate"]).year) if "EventDate" in ev else None,
        "grand_prix": str(ev["EventName"]),
        "lieu": str(ev.get("Location", "")),
        "tours": L,
        "base": round(base, 3),
        "carburant_s_par_kg": round(carburant, 4),
        "pneu_reference": r["ref"],
        "pneus": composes,
        "pneus_trop_peu_de_tours": r["trop_peu"],
        "mise_en_temperature_s": round(r["chauffe"], 3) if r["chauffe"] is not None else None,
        "gain_piste_10_premiers_tours_s": round(r["gain_debut"], 2),
        "air_sale_s": round(air_sale, 3) if air_sale is not None else None,
        "perte_stands": round(pit, 2) if pit is not None else None,
        "precision_rmse_s": round(r["rmse"], 3),
        "tours_utilises": int(len(r["tours"])),
        "tours_air_sale": int(len(sale)),
        "pilotes_reference": ref_pilotes,
        "neutralisations": neutralisations(laps, top10["Abbreviation"].iloc[0]),
        "strategies": strategies(laps, top10),
        "meteo": meteo(session),
    }
    resultat["fin_piste_humide"] = fin_piste_humide(laps)
    resultat["alertes"], resultat["remarques"] = alertes(resultat)
    resultat["fiable"] = not resultat["alertes"]
    resultat["validation"] = valider(resultat)
    t = r["tours"]
    tours = pd.DataFrame({"pilote": t["Driver"], "tour": t["LapNumber"].astype(int), "pneu": t["c"],
                          "age_pneu": t["age"].astype(int), "temps_s": t["t"].round(3),
                          "temps_modele_s": r["prevoir"](t).round(3)})
    tours["ecart_s"] = (tours["temps_s"] - tours["temps_modele_s"]).round(3)
    return resultat, tours


# ---------- Programme interactif ----------
def demander_course():
    import fastf1
    annee = input("Saison (ex. 2025) : ").strip()
    if not annee.isdigit():
        sys.exit("Saison invalide.")
    annee = int(annee)
    cal = fastf1.get_event_schedule(annee, include_testing=False)
    print()
    for _, e in cal.iterrows():
        print(f"  {int(e['RoundNumber']):>2}. {e['EventName']} ({e['Location']})")
    choix = input("\nNuméro de la manche : ").strip()
    if not choix.isdigit():
        sys.exit("Numéro invalide.")
    return annee, int(choix)


def dossier_course(annee: int, manche: int, grand_prix: str) -> Path:
    """donnees/calibrations/2026/01. Australian : un dossier par course, rangé par saison."""
    court = grand_prix.replace(" Grand Prix", "").strip() or grand_prix
    court = "".join(ch for ch in court if ch not in '<>:"/\\|?*')
    return DOSSIER_SORTIE / str(annee) / f"{manche:02d}. {court}"


def calibrer_une_course(annee: int, manche: int, afficher: bool = True) -> dict:
    import fastf1
    s = fastf1.get_session(annee, manche, "R")
    s.load(laps=True, telemetry=False, weather=True, messages=True)
    resultat, tours = calibrer(s)
    dossier = dossier_course(annee, manche, resultat["grand_prix"])
    dossier.mkdir(parents=True, exist_ok=True)
    nom = f"{annee}_{manche:02d}_{resultat['grand_prix'].replace(' ', '_')}"
    (dossier / f"{nom}.json").write_text(json.dumps(resultat, ensure_ascii=False, indent=2), encoding="utf-8")
    tours.to_csv(dossier / f"{nom}_tours.csv", index=False, encoding="utf-8")
    if afficher:
        afficher_resultat(resultat, annee)
        print(f"\nFichier à importer dans l'application : {dossier.relative_to(ICI.parent)}\\{nom}.json")
    return resultat


def afficher_resultat(resultat: dict, annee: int):
    print(f"\n{resultat['grand_prix']} {annee} : {resultat['tours']} tours")
    print(f"  Rythme de base (réservoir vide) : {resultat['base']:.3f} s")
    print(f"  Effet carburant : {resultat['carburant_s_par_kg']:.4f} s/kg")
    for c, v in resultat["pneus"].items():
        print(f"  Pneu {c} : écart {v['ecart_vs_reference']:+.3f} s, usure {v['usure_par_tour']:.4f} s/tour, "
              f"vie observée {v['vie_observee_tours']} tours ({v['tours_mesures']} tours mesurés)")
    if resultat["pneus_trop_peu_de_tours"]:
        print(f"  Pas assez de tours propres pour mesurer : {', '.join(resultat['pneus_trop_peu_de_tours'])}")
    if resultat["mise_en_temperature_s"] is not None:
        print(f"  Mise en température d'un pneu neuf : {resultat['mise_en_temperature_s']:+.3f} s")
    if resultat["air_sale_s"] is not None:
        print(f"  Air sale (à moins d'1 s) : {resultat['air_sale_s']:+.3f} s par tour")
    print(f"  Piste qui se gomme : {resultat['gain_piste_10_premiers_tours_s']:+.2f} s gagnées en plus sur les 10 premiers tours")
    print(f"  Temps perdu aux stands : {resultat['perte_stands']} s")
    print(f"  Précision du modèle : ±{resultat['precision_rmse_s']:.3f} s par tour (RMSE)")


def calibrer_saison(annee: int, refaire: bool = False):
    """Calibre toutes les courses déjà courues de la saison, puis écrit un bilan."""
    import fastf1
    cal = fastf1.get_event_schedule(annee, include_testing=False)
    hier = pd.Timestamp.now(tz="UTC").tz_localize(None) - pd.Timedelta(days=1)
    courses = [(int(e["RoundNumber"]), str(e["EventName"])) for _, e in cal.iterrows()
               if pd.notna(e.get("Session5DateUtc")) and pd.Timestamp(e["Session5DateUtc"]) < hier]
    print(f"{len(courses)} courses déjà courues en {annee}.\n")
    bilan, echecs = [], []
    for i, (manche, nom) in enumerate(courses, 1):
        dossier = dossier_course(annee, manche, nom)
        fichier = dossier / f"{annee}_{manche:02d}_{nom.replace(' ', '_')}.json"
        etiquette = f"[{i}/{len(courses)}] {manche:02d}. {nom}"
        try:
            if fichier.exists() and not refaire:
                r = json.loads(fichier.read_text(encoding="utf-8"))
                if r.get("version", 0) < VERSION:
                    raise FileNotFoundError  # ancienne version du script : on recalcule
                print(f"{etiquette} : déjà calibrée")
            else:
                raise FileNotFoundError
        except (FileNotFoundError, json.JSONDecodeError):
            print(f"{etiquette} : téléchargement et calibration…", flush=True)
            try:
                r = calibrer_une_course(annee, manche, afficher=False)
                print(f"    précision ±{r['precision_rmse_s']:.2f} s par tour")
            except Exception as e:
                print(f"    impossible : {e}")
                echecs.append({"manche": manche, "grand_prix": nom, "raison": str(e)})
                continue
        n = r.get("neutralisations", {})
        v = r.get("validation") or {}
        bilan.append({
            "manche": manche, "grand_prix": r["grand_prix"], "tours": r["tours"],
            "precision_rmse_s": r["precision_rmse_s"], "tours_utilises": r["tours_utilises"],
            "carburant_s_par_kg": r["carburant_s_par_kg"], "perte_stands": r["perte_stands"],
            "air_sale_s": r["air_sale_s"], "mise_en_temperature_s": r["mise_en_temperature_s"],
            "pneus_mesures": "".join(r["pneus"].keys()),
            "safety_car": n.get("tours_safety_car", 0) > 0, "vsc": n.get("tours_vsc", 0) > 0,
            "drapeau_rouge": bool(n.get("drapeau_rouge")), "pluie": bool(r.get("meteo", {}).get("pluie")),
            "fiable": r.get("fiable", True), "alertes": " ; ".join(r.get("alertes", [])),
            "optimum_modele": v.get("optimum"), "optimum_tours": " ".join(map(str, v.get("optimum_tours", []))),
            "vainqueur": v.get("vainqueur"), "ecart_vainqueur_s": v.get("ecart_vainqueur_s"),
            "rang_vainqueur": v.get("rang_vainqueur"), "meilleure_strategie_reelle": v.get("meilleure_strategie_reelle"),
            "ecart_meilleure_reelle_s": v.get("ecart_meilleure_reelle_s"),
            "ecart_vainqueur_neutralisations_s": v.get("ecart_vainqueur_s_neutralisations"),
            "meilleure_reelle_neutralisations": v.get("meilleure_strategie_reelle_neutralisations"),
            "ecart_meilleure_reelle_neutralisations_s": v.get("ecart_meilleure_reelle_s_neutralisations"),
        })
    if bilan:
        b = pd.DataFrame(bilan)
        b.to_csv(DOSSIER_SORTIE / str(annee) / f"bilan_{annee}.csv", index=False, encoding="utf-8")
        (DOSSIER_SORTIE / str(annee) / f"bilan_{annee}.json").write_text(
            json.dumps({"courses": bilan, "echecs": echecs}, ensure_ascii=False, indent=2), encoding="utf-8")
        f = b[b["fiable"]]
        print(f"\n=== Bilan {annee} : {len(b)} courses calibrées, dont {len(f)} fiables ; {len(echecs)} impossibles ===")
        print(f"  Précision moyenne (courses fiables) : ±{f['precision_rmse_s'].mean():.2f} s par tour "
              f"(de {f['precision_rmse_s'].min():.2f} à {f['precision_rmse_s'].max():.2f})")
        ev = f["ecart_meilleure_reelle_s"].dropna()
        if len(ev):
            print(f"  Meilleure stratégie réelle à moins d'1 s de l'optimum du modèle : {(ev < 1).sum()} courses sur {len(ev)}")
        for _, x in b[~b["fiable"]].iterrows():
            print(f"  Douteuse : {x['manche']:02d}. {x['grand_prix']} ({x['alertes']})")
        print(f"  Safety car dans {b['safety_car'].mean():.0%} des courses, VSC dans {b['vsc'].mean():.0%}, "
              f"drapeau rouge dans {b['drapeau_rouge'].mean():.0%}")
        print(f"\nBilan écrit dans donnees\\calibrations\\{annee}\\bilan_{annee}.csv")
    for e in echecs:
        print(f"  Non calibrée : {e['manche']:02d}. {e['grand_prix']} ({e['raison']})")


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    import fastf1
    import logging
    logging.getLogger("fastf1").setLevel(logging.ERROR)  # moins de messages techniques
    DOSSIER_CACHE.mkdir(exist_ok=True)
    DOSSIER_SORTIE.mkdir(exist_ok=True)
    fastf1.Cache.enable_cache(str(DOSSIER_CACHE))
    if len(sys.argv) >= 3 and sys.argv[1] == "--saison":
        print("=== Pit Wall Strategy : calibration de toute une saison ===\n")
        calibrer_saison(int(sys.argv[2]), refaire="--refaire" in sys.argv)
        return
    print("=== Pit Wall Strategy : calibration sur une vraie course ===\n")
    if len(sys.argv) >= 3:
        annee, manche = int(sys.argv[1]), int(sys.argv[2])
    else:
        annee, manche = demander_course()
    print("\nTéléchargement de la course (la première fois, cela peut prendre une minute)…")
    calibrer_une_course(annee, manche)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nArrêté.")
    except Exception as e:  # message clair pour un débutant
        print(f"\nErreur : {e}")
        print("Vérifie ta connexion internet, et que la course a bien eu lieu (les données arrivent quelques heures après).")
        sys.exit(1)
