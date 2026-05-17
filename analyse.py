"""
Strømprosjekt – analyse
=======================
Leser daglig_snitt fra strom_data.db og produserer:
  1. Korrelasjonsmatrise (temperatur, vind, spotpris) per region
  2. Scatter plots: temperatur vs spotpris og vind vs spotpris per region
  3. Tidsserieplot: alle tre variabler over tid
  4. Sesongvis korrelasjonsanalyse (vinter/vår/sommer/høst)

Krav:
    pip install matplotlib seaborn scipy pandas

Bruk:
    python analyse.py                        # bruker strom_data.db i samme mappe
    python analyse.py --db annen_fil.db
    python analyse.py --region NO1           # kun én region
"""

import sqlite3
import argparse
import os
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.gridspec as gridspec
import seaborn as sns
from scipy import stats

# ─── Konfigurasjon ────────────────────────────────────────────────────────────

REGIONER_NAVN = {
    "NO1": "NO1 – Østlandet",
    "NO2": "NO2 – Sørlandet",
    "NO3": "NO3 – Midt-Norge",
    "NO4": "NO4 – Nord-Norge",
    "NO5": "NO5 – Vestlandet",
}

SESONGER = {
    "Vinter": [12, 1, 2],
    "Vår":    [3, 4, 5],
    "Sommer": [6, 7, 8],
    "Høst":   [9, 10, 11],
}

OUTPUT_MAPPE = "analyse_output"

# Farger per region
REGION_FARGER = {
    "NO1": "#2196F3",
    "NO2": "#FF9800",
    "NO3": "#4CAF50",
    "NO4": "#9C27B0",
    "NO5": "#F44336",
}

# ─── Stil ─────────────────────────────────────────────────────────────────────

def sett_stil():
    sns.set_theme(style="whitegrid", font_scale=1.05)
    plt.rcParams.update({
        "figure.dpi":        150,
        "savefig.dpi":       150,
        "savefig.bbox":      "tight",
        "axes.spines.top":   False,
        "axes.spines.right": False,
        "font.family":       "sans-serif",
    })

# ─── Data ─────────────────────────────────────────────────────────────────────

def last_data(db_fil: str, region: "str | None" = None) -> pd.DataFrame:
    if not os.path.exists(db_fil):
        raise FileNotFoundError(
            f"Finner ikke {db_fil}. Kjør hent_data.py først."
        )

    conn = sqlite3.connect(db_fil)
    query = """
        SELECT dato, region, snitt_temp, snitt_vind, snitt_spotpris
        FROM daglig_snitt
        WHERE snitt_spotpris IS NOT NULL
          AND snitt_temp     IS NOT NULL
          AND snitt_vind     IS NOT NULL
    """
    if region:
        query += f" AND region = '{region}'"
    query += " ORDER BY dato, region"

    df = pd.read_sql_query(query, conn)
    conn.close()

    df["dato"]   = pd.to_datetime(df["dato"])
    df["måned"]  = df["dato"].dt.month
    df["år"]     = df["dato"].dt.year

    def sesong(måned):
        for navn, måneder in SESONGER.items():
            if måned in måneder:
                return navn
        return "Ukjent"

    df["sesong"] = df["måned"].apply(sesong)
    return df


def pearson(x: pd.Series, y: pd.Series) -> tuple[float, float]:
    """Returnerer (r, p-verdi)."""
    if len(x) < 3:
        return float("nan"), float("nan")
    r, p = stats.pearsonr(x, y)
    return round(r, 3), round(p, 4)

# ─── Plot 1: Korrelasjonsmatriser ────────────────────────────────────────────

def plot_korrelasjonsmatriser(df: pd.DataFrame, regioner: list[str]) -> str:
    n = len(regioner)
    cols = min(n, 3)
    rows = (n + cols - 1) // cols

    fig, akser = plt.subplots(rows, cols, figsize=(6 * cols, 5 * rows))
    akser = np.array(akser).flatten()

    for i, region in enumerate(regioner):
        sub = df[df["region"] == region][["snitt_temp", "snitt_vind", "snitt_spotpris"]].copy()
        sub.columns = ["Temperatur (°C)", "Vindstyrke (m/s)", "Spotpris (øre/kWh)"]

        korr = sub.corr()
        mask = np.triu(np.ones_like(korr, dtype=bool), k=1)

        sns.heatmap(
            korr,
            ax=akser[i],
            annot=True,
            fmt=".2f",
            cmap="RdYlGn",
            vmin=-1, vmax=1,
            linewidths=0.5,
            square=True,
            cbar=i == 0,
        )
        akser[i].set_title(REGIONER_NAVN.get(region, region), fontweight="bold", pad=10)
        akser[i].tick_params(axis="x", rotation=30)
        akser[i].tick_params(axis="y", rotation=0)

    # Skjul tomme subplots
    for j in range(i + 1, len(akser)):
        akser[j].set_visible(False)

    fig.suptitle("Korrelasjonsmatriser per region", fontsize=14, fontweight="bold", y=1.01)
    fig.tight_layout()

    filnavn = os.path.join(OUTPUT_MAPPE, "1_korrelasjonsmatriser.png")
    fig.savefig(filnavn)
    plt.close(fig)
    print(f"  Lagret: {filnavn}")
    return filnavn

# ─── Plot 2: Scatter – temperatur vs spotpris ─────────────────────────────────

def plot_scatter_temp(df: pd.DataFrame, regioner: list[str]) -> str:
    n = len(regioner)
    cols = min(n, 3)
    rows = (n + cols - 1) // cols

    fig, akser = plt.subplots(rows, cols, figsize=(6 * cols, 5 * rows))
    akser = np.array(akser).flatten()

    for i, region in enumerate(regioner):
        sub = df[df["region"] == region].dropna(subset=["snitt_temp", "snitt_spotpris"])
        farge = REGION_FARGER.get(region, "#555")

        akser[i].scatter(
            sub["snitt_temp"], sub["snitt_spotpris"],
            alpha=0.4, s=18, color=farge, linewidths=0,
        )

        # Regresjonslinje
        if len(sub) >= 3:
            m, b, r, p, _ = stats.linregress(sub["snitt_temp"], sub["snitt_spotpris"])
            x_linje = np.linspace(sub["snitt_temp"].min(), sub["snitt_temp"].max(), 100)
            akser[i].plot(x_linje, m * x_linje + b, color="black", linewidth=1.5, linestyle="--")
            p_tekst = "< 0.001" if p < 0.001 else f"= {p:.3f}"
            akser[i].annotate(
                f"r = {r:.2f}  (p {p_tekst})\nn = {len(sub)}",
                xy=(0.05, 0.92), xycoords="axes fraction",
                fontsize=9, va="top",
                bbox=dict(boxstyle="round,pad=0.3", fc="white", alpha=0.7),
            )

        akser[i].set_title(REGIONER_NAVN.get(region, region), fontweight="bold")
        akser[i].set_xlabel("Snitt-temperatur (°C)")
        akser[i].set_ylabel("Snitt-spotpris (øre/kWh)")

    for j in range(i + 1, len(akser)):
        akser[j].set_visible(False)

    fig.suptitle("Temperatur vs. spotpris per region", fontsize=14, fontweight="bold", y=1.01)
    fig.tight_layout()

    filnavn = os.path.join(OUTPUT_MAPPE, "2_scatter_temperatur.png")
    fig.savefig(filnavn)
    plt.close(fig)
    print(f"  Lagret: {filnavn}")
    return filnavn

# ─── Plot 3: Scatter – vind vs spotpris ──────────────────────────────────────

def plot_scatter_vind(df: pd.DataFrame, regioner: list[str]) -> str:
    n = len(regioner)
    cols = min(n, 3)
    rows = (n + cols - 1) // cols

    fig, akser = plt.subplots(rows, cols, figsize=(6 * cols, 5 * rows))
    akser = np.array(akser).flatten()

    for i, region in enumerate(regioner):
        sub = df[df["region"] == region].dropna(subset=["snitt_vind", "snitt_spotpris"])
        farge = REGION_FARGER.get(region, "#555")

        akser[i].scatter(
            sub["snitt_vind"], sub["snitt_spotpris"],
            alpha=0.4, s=18, color=farge, linewidths=0,
        )

        if len(sub) >= 3:
            m, b, r, p, _ = stats.linregress(sub["snitt_vind"], sub["snitt_spotpris"])
            x_linje = np.linspace(sub["snitt_vind"].min(), sub["snitt_vind"].max(), 100)
            akser[i].plot(x_linje, m * x_linje + b, color="black", linewidth=1.5, linestyle="--")
            p_tekst = "< 0.001" if p < 0.001 else f"= {p:.3f}"
            akser[i].annotate(
                f"r = {r:.2f}  (p {p_tekst})\nn = {len(sub)}",
                xy=(0.05, 0.92), xycoords="axes fraction",
                fontsize=9, va="top",
                bbox=dict(boxstyle="round,pad=0.3", fc="white", alpha=0.7),
            )

        akser[i].set_title(REGIONER_NAVN.get(region, region), fontweight="bold")
        akser[i].set_xlabel("Snitt-vindstyrke (m/s)")
        akser[i].set_ylabel("Snitt-spotpris (øre/kWh)")

    for j in range(i + 1, len(akser)):
        akser[j].set_visible(False)

    fig.suptitle("Vindstyrke vs. spotpris per region", fontsize=14, fontweight="bold", y=1.01)
    fig.tight_layout()

    filnavn = os.path.join(OUTPUT_MAPPE, "3_scatter_vind.png")
    fig.savefig(filnavn)
    plt.close(fig)
    print(f"  Lagret: {filnavn}")
    return filnavn

# ─── Plot 4: Tidsserie ────────────────────────────────────────────────────────

def plot_tidsserie(df: pd.DataFrame, regioner: list[str]) -> str:
    for region in regioner:
        sub = df[df["region"] == region].sort_values("dato")
        if sub.empty:
            continue

        fig = plt.figure(figsize=(14, 8))
        gs  = gridspec.GridSpec(3, 1, hspace=0.08)

        ax1 = fig.add_subplot(gs[0])
        ax2 = fig.add_subplot(gs[1], sharex=ax1)
        ax3 = fig.add_subplot(gs[2], sharex=ax1)

        farge = REGION_FARGER.get(region, "#555")

        ax1.plot(sub["dato"], sub["snitt_spotpris"], color=farge, linewidth=1, alpha=0.9)
        ax1.fill_between(sub["dato"], sub["snitt_spotpris"], alpha=0.15, color=farge)
        ax1.set_ylabel("Spotpris\n(øre/kWh)", fontsize=9)
        ax1.tick_params(labelbottom=False)

        ax2.plot(sub["dato"], sub["snitt_temp"], color="#E53935", linewidth=1, alpha=0.9)
        ax2.axhline(0, color="#E53935", linewidth=0.5, linestyle="--", alpha=0.4)
        ax2.set_ylabel("Temperatur\n(°C)", fontsize=9)
        ax2.tick_params(labelbottom=False)

        ax3.plot(sub["dato"], sub["snitt_vind"], color="#1976D2", linewidth=1, alpha=0.9)
        ax3.set_ylabel("Vind\n(m/s)", fontsize=9)
        ax3.set_xlabel("Dato")

        fig.suptitle(
            f"Tidsserie – {REGIONER_NAVN.get(region, region)}",
            fontsize=13, fontweight="bold"
        )

        filnavn = os.path.join(OUTPUT_MAPPE, f"4_tidsserie_{region}.png")
        fig.savefig(filnavn)
        plt.close(fig)
        print(f"  Lagret: {filnavn}")

    return OUTPUT_MAPPE

# ─── Plot 5: Sesongvis korrelasjon ────────────────────────────────────────────

def plot_sesong_korrelasjon(df: pd.DataFrame, regioner: list[str]) -> str:
    sesonger = ["Vinter", "Vår", "Sommer", "Høst"]
    variabler = [
        ("snitt_temp", "Temp vs pris"),
        ("snitt_vind", "Vind vs pris"),
    ]

    fig, akser = plt.subplots(
        len(variabler), len(regioner),
        figsize=(4 * len(regioner), 4 * len(variabler)),
        sharey="row",
    )
    if len(regioner) == 1:
        akser = akser.reshape(-1, 1)

    sesong_farger = {
        "Vinter": "#5C8BCC",
        "Vår":    "#66BB6A",
        "Sommer": "#FFA726",
        "Høst":   "#A1887F",
    }

    for rad, (variabel, etikett) in enumerate(variabler):
        for kol, region in enumerate(regioner):
            ax = akser[rad][kol]
            sub = df[df["region"] == region]

            r_verdier = []
            farger    = []
            for sesong in sesonger:
                s = sub[sub["sesong"] == sesong].dropna(subset=[variabel, "snitt_spotpris"])
                if len(s) >= 3:
                    r, _ = pearson(s[variabel], s["snitt_spotpris"])
                else:
                    r = 0.0
                r_verdier.append(r)
                farger.append(sesong_farger[sesong])

            bars = ax.bar(sesonger, r_verdier, color=farger, edgecolor="white", linewidth=0.5)
            ax.axhline(0, color="black", linewidth=0.7)
            ax.set_ylim(-1, 1)
            ax.set_ylabel("Pearson r" if kol == 0 else "")

            for bar, r in zip(bars, r_verdier):
                if not np.isnan(r):
                    ax.text(
                        bar.get_x() + bar.get_width() / 2,
                        r + (0.04 if r >= 0 else -0.08),
                        f"{r:.2f}",
                        ha="center", va="bottom", fontsize=8,
                    )

            if rad == 0:
                ax.set_title(REGIONER_NAVN.get(region, region), fontweight="bold", fontsize=9)
            if rad == len(variabler) - 1:
                ax.tick_params(axis="x", rotation=30)
            else:
                ax.tick_params(labelbottom=False)

            ax.set_xlabel(etikett if rad == len(variabler) - 1 else "")

    fig.suptitle("Sesongvis Pearson-korrelasjon med spotpris", fontsize=13, fontweight="bold", y=1.01)
    fig.tight_layout()

    filnavn = os.path.join(OUTPUT_MAPPE, "5_sesong_korrelasjon.png")
    fig.savefig(filnavn)
    plt.close(fig)
    print(f"  Lagret: {filnavn}")
    return filnavn

# ─── Tekstlig oppsummering ────────────────────────────────────────────────────

def skriv_oppsummering(df: pd.DataFrame, regioner: list[str]) -> None:
    print("\n" + "═" * 62)
    print("  KORRELASJONSOPPSUMMERING")
    print("═" * 62)
    print(f"  {'Region':<22} {'Temp↔Pris':>10} {'Vind↔Pris':>10} {'n':>6}")
    print("  " + "─" * 52)

    for region in regioner:
        sub = df[df["region"] == region]
        r_t, p_t = pearson(sub["snitt_temp"],  sub["snitt_spotpris"])
        r_v, p_v = pearson(sub["snitt_vind"],  sub["snitt_spotpris"])
        navn = REGIONER_NAVN.get(region, region)
        stjerne_t = "*" if p_t < 0.05 else " "
        stjerne_v = "*" if p_v < 0.05 else " "
        print(f"  {navn:<22} {r_t:>+8.3f}{stjerne_t} {r_v:>+8.3f}{stjerne_v} {len(sub):>6}")

    print("\n  * = statistisk signifikant (p < 0.05)")

    print("\n  Sesongvis breakdown:")
    print(f"  {'Region':<10} {'Sesong':<10} {'Temp↔Pris':>10} {'Vind↔Pris':>10} {'n':>6}")
    print("  " + "─" * 52)
    for region in regioner:
        for sesong in ["Vinter", "Vår", "Sommer", "Høst"]:
            sub = df[(df["region"] == region) & (df["sesong"] == sesong)]
            r_t, _ = pearson(sub["snitt_temp"], sub["snitt_spotpris"])
            r_v, _ = pearson(sub["snitt_vind"], sub["snitt_spotpris"])
            print(f"  {region:<10} {sesong:<10} {r_t:>+10.3f} {r_v:>+10.3f} {len(sub):>6}")

    print("═" * 62 + "\n")

# ─── Hovedprogram ─────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Analyser strømpris og værdata")
    parser.add_argument("--db",     default="strom_data.db", help="Sti til SQLite-database")
    parser.add_argument("--region", default=None, help="Filtrer på én region, f.eks. NO1")
    args = parser.parse_args()

    os.makedirs(OUTPUT_MAPPE, exist_ok=True)
    sett_stil()

    print(f"Laster data fra {args.db}...")
    df = last_data(args.db, args.region)

    if df.empty:
        print("Ingen data funnet. Sjekk at hent_data.py har kjørt og at databasen inneholder data.")
        return

    regioner = sorted(df["region"].unique())
    print(f"Fant {len(df)} rader fordelt på regioner: {', '.join(regioner)}\n")

    print("Genererer plott...")
    plot_korrelasjonsmatriser(df, regioner)
    plot_scatter_temp(df, regioner)
    plot_scatter_vind(df, regioner)
    plot_tidsserie(df, regioner)
    plot_sesong_korrelasjon(df, regioner)

    skriv_oppsummering(df, regioner)
    print(f"Alle plott lagret i mappen '{OUTPUT_MAPPE}/'")


if __name__ == "__main__":
    main()
