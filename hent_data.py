"""
Strømprosjekt – datainnsamling
==============================
Henter daglig snitt-temperatur og snitt-vindstyrke fra Frost API (MET),
og spotpris per region fra hvakosterstrommen.no.
Lagrer alt i en lokal SQLite-database.

Bruk:
    python hent_data.py --fra 2024-01-01 --til 2024-12-31

Krav:
    pip install requests pandas
    Sett miljøvariabelen FROST_CLIENT_ID med din API-nøkkel fra frost.met.no
"""

import os
import sqlite3
import requests
import pandas as pd
import argparse
import logging
from datetime import date, timedelta
from time import sleep

# ─── Logging ─────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)

# ─── Konfigurasjon ────────────────────────────────────────────────────────────

# Sett din Frost API-nøkkel som miljøvariabel: export FROST_CLIENT_ID="din-nøkkel"
# Registrer deg gratis på: https://frost.met.no/auth/requestCredentials.html
FROST_CLIENT_ID = os.environ.get("FROST_CLIENT_ID", "DIN_FROST_CLIENT_ID_HER")

FROST_BASE = "https://frost.met.no"
STROM_BASE = "https://www.hvakosterstrommen.no/api/v1/prices"

# Norske prisregioner med tilhørende fylker og representative stasjoner
# Vi velger stasjoner med lang og god datadekning
REGIONER = {
    "NO1": {
        "navn": "Østlandet",
        "stasjoner": [
            "SN18700",  # Blindern (Oslo)
            "SN12680",  # Gardermoen
            "SN27500",  # Hamar
            "SN17150",  # Rygge
            "SN24890",  # Kongsvinger
        ],
    },
    "NO2": {
        "navn": "Sørlandet",
        "stasjoner": [
            "SN39040",  # Kristiansand
            "SN38140",  # Stavanger/Sola
            "SN36200",  # Farsund
            "SN37230",  # Lista fyr
        ],
    },
    "NO3": {
        "navn": "Midt-Norge",
        "stasjoner": [
            "SN68860",  # Trondheim/Voll
            "SN63705",  # Molde
            "SN65940",  # Ålesund
            "SN69100",  # Steinkjer
        ],
    },
    "NO4": {
        "navn": "Nord-Norge",
        "stasjoner": [
            "SN90450",  # Tromsø
            "SN82290",  # Bodø
            "SN98550",  # Vardø
            "SN87110",  # Narvik
        ],
    },
    "NO5": {
        "navn": "Vestlandet",
        "stasjoner": [
            "SN50540",  # Bergen/Florida
            "SN53101",  # Sogndal
            "SN55700",  # Leikanger
            "SN57770",  # Førde
        ],
    },
}

DB_FIL = "strom_data.db"

# ─── Database ─────────────────────────────────────────────────────────────────

def init_database(db_fil: str) -> sqlite3.Connection:
    """Oppretter databasen og tabellene hvis de ikke finnes."""
    conn = sqlite3.connect(db_fil)
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS vaerdata (
            dato        TEXT NOT NULL,
            region      TEXT NOT NULL,
            stasjon_id  TEXT NOT NULL,
            temperatur  REAL,
            vindstyrke  REAL,
            PRIMARY KEY (dato, region, stasjon_id)
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS spotpris (
            dato        TEXT NOT NULL,
            region      TEXT NOT NULL,
            pris_ore    REAL,
            PRIMARY KEY (dato, region)
        )
    """)

    # Aggregert tabell – dette er den vi bruker til analyse
    cur.execute("""
        CREATE TABLE IF NOT EXISTS daglig_snitt (
            dato            TEXT NOT NULL,
            region          TEXT NOT NULL,
            snitt_temp      REAL,
            snitt_vind      REAL,
            snitt_spotpris  REAL,
            antall_stasjoner INTEGER,
            PRIMARY KEY (dato, region)
        )
    """)

    conn.commit()
    log.info("Database klar: %s", db_fil)
    return conn


# ─── Frost API – værdata ──────────────────────────────────────────────────────

def hent_vaer_for_stasjon(
    stasjon_id: str, fra_dato: str, til_dato: str
) -> pd.DataFrame:
    """
    Henter daglig snitt-temperatur og vindstyrke for én stasjon fra Frost.

    Viktige detaljer fra Frost-dokumentasjonen:
    - sources: stasjon-ID på formen SN18700 (store bokstaver, ingen kolon)
    - elements: mean(air_temperature P1D) og mean(wind_speed P1D)
    - referencetime: ISO-8601 intervall, f.eks. 2024-01-01/2024-12-31
    - timeoffsets=default og levels=default reduserer antall duplikate tidsserier
    - Responsen kan inneholde FLERE observasjoner per dag per element
      (ulike timeOffset: PT0H, PT6H, PT18H osv.) – vi filtrerer på PT0H
    - qualityCode er et heltall; 0 = beste kvalitet, 1-4 også OK, ≥ 5 = tvilsomt
    - Selve verdiene ligger i data[i]['observations'][j]['value']

    Returnerer DataFrame med kolonner: dato, temperatur, vindstyrke
    """
    url = f"{FROST_BASE}/observations/v0.jsonld"
    params = {
        "sources":       stasjon_id,
        "elements":      "mean(air_temperature P1D),mean(wind_speed P1D)",
        "referencetime": f"{fra_dato}/{til_dato}",
        "timeoffsets":   "default",
        "levels":        "default",
    }

    try:
        resp = requests.get(
            url,
            params=params,
            auth=(FROST_CLIENT_ID, ""),
            timeout=30,
        )
    except requests.RequestException as e:
        log.warning("Nettverksfeil for stasjon %s: %s", stasjon_id, e)
        return pd.DataFrame()

    if resp.status_code == 404:
        log.warning("Ingen data for stasjon %s i perioden", stasjon_id)
        return pd.DataFrame()

    if resp.status_code != 200:
        json_body = resp.json() if resp.content else {}
        feil = json_body.get("error", {})
        log.warning(
            "Frost API feil for %s: HTTP %s – %s – %s",
            stasjon_id,
            resp.status_code,
            feil.get("message", "ukjent feil"),
            feil.get("reason", ""),
        )
        return pd.DataFrame()

    data = resp.json().get("data", [])
    if not data:
        log.debug("Tom respons for stasjon %s", stasjon_id)
        return pd.DataFrame()

    # Bygg DataFrame direkte fra responsen slik dokumentasjonen viser:
    # Hvert element i data[] har referenceTime og en liste observations[].
    # observations[] kan ha flere rader per dag (ulike timeOffset).
    # Vi bygger én stor DataFrame og filtrerer etterpå.
    rader = []
    for obs_gruppe in data:
        dato = obs_gruppe["referenceTime"][:10]  # "2024-01-01T00:00:00.000Z" → "2024-01-01"
        for obs in obs_gruppe.get("observations", []):
            rader.append({
                "dato":          dato,
                "elementId":     obs.get("elementId", ""),
                "value":         obs.get("value"),
                "qualityCode":   obs.get("qualityCode"),
                "timeOffset":    obs.get("timeOffset", ""),
                "timeSeriesId":  obs.get("timeSeriesId", 0),
            })

    if not rader:
        return pd.DataFrame()

    df = pd.DataFrame(rader)

    # Filtrer:
    # 1. Kun timeOffset PT0H – dette er "midnatt" P1D-verdien (den offisielle dagsverdien)
    # 2. Kvalitetskode 0–4 er akseptable ifølge MET sin dokumentasjon
    # 3. timeSeriesId 0 = den offisielle tidsserien (sensor 0)
    df = df[df["qualityCode"].notna()].copy()
    df["qualityCode"] = df["qualityCode"].astype(int)

    df = df[
        (df["timeOffset"] == "PT0H") &
        (df["qualityCode"] <= 4) &
        (df["timeSeriesId"] == 0)
    ].copy()

    # Skill ut temperatur og vindstyrke i separate kolonner
    temp_df = df[df["elementId"] == "mean(air_temperature P1D)"][["dato", "value"]].rename(columns={"value": "temperatur"})
    vind_df = df[df["elementId"] == "mean(wind_speed P1D)"][["dato", "value"]].rename(columns={"value": "vindstyrke"})

    # Slå sammen på dato (outer join – behold dager der bare én av dem finnes)
    resultat = pd.merge(temp_df, vind_df, on="dato", how="outer").drop_duplicates("dato")
    return resultat


def hent_vaer_for_region(
    region: str, fra_dato: str, til_dato: str, conn: sqlite3.Connection
) -> None:
    """Henter værobservasjoner for alle stasjoner i en region og lagrer i DB."""
    stasjoner = REGIONER[region]["stasjoner"]
    log.info(
        "Henter vær for %s (%s) – %d stasjoner",
        region, REGIONER[region]["navn"], len(stasjoner)
    )

    for stasjon_id in stasjoner:
        df = hent_vaer_for_stasjon(stasjon_id, fra_dato, til_dato)
        if df.empty:
            log.info("  Ingen brukbare data for %s", stasjon_id)
            continue

        cur = conn.cursor()
        lagret = 0
        for _, rad in df.iterrows():
            # Hopp over rader der begge verdier mangler
            if pd.isna(rad.get("temperatur")) and pd.isna(rad.get("vindstyrke")):
                continue
            cur.execute("""
                INSERT OR REPLACE INTO vaerdata (dato, region, stasjon_id, temperatur, vindstyrke)
                VALUES (?, ?, ?, ?, ?)
            """, (
                rad["dato"],
                region,
                stasjon_id,
                None if pd.isna(rad.get("temperatur")) else float(rad["temperatur"]),
                None if pd.isna(rad.get("vindstyrke")) else float(rad["vindstyrke"]),
            ))
            lagret += 1
        conn.commit()
        log.info("  Lagret %d dager med data for %s", lagret, stasjon_id)
        sleep(0.5)  # Vær snill mot APIet


# ─── hvakosterstrommen.no – spotpris ─────────────────────────────────────────

def hent_spotpris_for_dag(dag: date, region: str) -> "float | None":
    """
    Henter spotpris fra hvakosterstrommen.no for én dag og én region.
    Returnerer snittpris i øre/kWh, eller None hvis data mangler.

    API-format: /api/v1/prices/{år}/{måned}-{dag}_{region}.json
    Kilde: https://www.hvakosterstrommen.no/strompris-api
    """
    url = f"{STROM_BASE}/{dag.year}/{dag.month:02d}-{dag.day:02d}_{region}.json"

    try:
        resp = requests.get(url, timeout=15)
    except requests.RequestException as e:
        log.warning("Nettverksfeil spotpris %s %s: %s", dag, region, e)
        return None

    if resp.status_code != 200:
        log.debug("Ingen spotpris for %s %s (HTTP %s)", dag, region, resp.status_code)
        return None

    data = resp.json()
    if not data:
        return None

    # Dataene er time-for-time. Vi tar snittet over alle 24 timene.
    priser = [
        time["NOK_per_kWh"] * 100  # konverterer til øre/kWh
        for time in data
        if time.get("NOK_per_kWh") is not None
    ]

    return round(sum(priser) / len(priser), 2) if priser else None


def hent_spotpris_for_periode(
    fra_dato: str, til_dato: str, conn: sqlite3.Connection
) -> None:
    """Henter spotpris for alle regioner og alle dager i perioden."""
    fra = date.fromisoformat(fra_dato)
    til = date.fromisoformat(til_dato)
    total_dager = (til - fra).days + 1

    log.info("Henter spotpriser for %d dager × 5 regioner...", total_dager)

    dag = fra
    while dag <= til:
        for region in REGIONER:
            # Hopp over om vi allerede har denne
            cur = conn.cursor()
            cur.execute(
                "SELECT 1 FROM spotpris WHERE dato=? AND region=?",
                (str(dag), region)
            )
            if cur.fetchone():
                dag_str = str(dag)
                # Allerede i DB, hopp over
                continue

            pris = hent_spotpris_for_dag(dag, region)
            if pris is not None:
                cur.execute("""
                    INSERT OR REPLACE INTO spotpris (dato, region, pris_ore)
                    VALUES (?, ?, ?)
                """, (str(dag), region, pris))
                conn.commit()

        if dag.day == 1:
            log.info("  Behandler %s...", dag.strftime("%Y-%m"))
        dag += timedelta(days=1)
        sleep(0.1)

    log.info("Spotpriser hentet og lagret.")


# ─── Aggregering – daglig snitt per region ────────────────────────────────────

def bygg_daglig_snitt(conn: sqlite3.Connection) -> None:
    """
    Kombinerer værdata og spotpris til en aggregert analyseklar tabell.
    Beregner snitt-temp og snitt-vind over alle stasjoner per region per dag.
    """
    log.info("Bygger daglig_snitt-tabell...")

    cur = conn.cursor()

    # Aggreger vær per dag og region
    cur.execute("""
        INSERT OR REPLACE INTO daglig_snitt
            (dato, region, snitt_temp, snitt_vind, antall_stasjoner)
        SELECT
            dato,
            region,
            ROUND(AVG(temperatur), 2)  AS snitt_temp,
            ROUND(AVG(vindstyrke), 2)  AS snitt_vind,
            COUNT(DISTINCT stasjon_id) AS antall_stasjoner
        FROM vaerdata
        WHERE temperatur IS NOT NULL OR vindstyrke IS NOT NULL
        GROUP BY dato, region
    """)

    # Legg til spotpris
    cur.execute("""
        UPDATE daglig_snitt
        SET snitt_spotpris = (
            SELECT pris_ore
            FROM spotpris
            WHERE spotpris.dato = daglig_snitt.dato
              AND spotpris.region = daglig_snitt.region
        )
    """)

    conn.commit()

    # Vis en liten forhåndsvisning
    cur.execute("""
        SELECT dato, region, snitt_temp, snitt_vind, snitt_spotpris, antall_stasjoner
        FROM daglig_snitt
        WHERE snitt_spotpris IS NOT NULL
        ORDER BY dato DESC
        LIMIT 10
    """)
    rader = cur.fetchall()
    if rader:
        print("\n──── Siste 10 rader i daglig_snitt ─────────────────────────────────")
        print(f"{'Dato':<12} {'Region':<6} {'Temp':>8} {'Vind':>8} {'Pris':>12} {'Stat.':>6}")
        print("─" * 60)
        for r in rader:
            dato, reg, temp, vind, pris, ant = r
            print(f"{dato:<12} {reg:<6} {temp:>7.1f}° {vind:>6.1f}m/s {pris:>10.1f}øre {ant:>5}")
        print()

    log.info("daglig_snitt klar.")


# ─── Eksporter til CSV ────────────────────────────────────────────────────────

def eksporter_csv(conn: sqlite3.Connection, filnavn: str = "analyse_data.csv") -> None:
    """Eksporterer daglig_snitt til CSV for bruk i f.eks. Excel eller Jupyter."""
    df = pd.read_sql_query("""
        SELECT dato, region, snitt_temp, snitt_vind, snitt_spotpris, antall_stasjoner
        FROM daglig_snitt
        WHERE snitt_spotpris IS NOT NULL
          AND snitt_temp IS NOT NULL
        ORDER BY dato, region
    """, conn)

    df.to_csv(filnavn, index=False, sep=";", encoding="utf-8-sig")
    log.info("Eksportert %d rader til %s", len(df), filnavn)


# ─── Enkel korrelasjonssjekk ──────────────────────────────────────────────────

def vis_korrelasjon(conn: sqlite3.Connection) -> None:
    """Skriver ut Pearson-korrelasjon mellom vær og spotpris per region."""
    df = pd.read_sql_query("""
        SELECT dato, region, snitt_temp, snitt_vind, snitt_spotpris
        FROM daglig_snitt
        WHERE snitt_spotpris IS NOT NULL
          AND snitt_temp IS NOT NULL
          AND snitt_vind IS NOT NULL
    """, conn)

    if df.empty:
        log.warning("Ingen data tilgjengelig for korrelasjonsanalyse ennå.")
        return

    print("\n──── Pearson-korrelasjon med spotpris ───────────────────────────────")
    print(f"{'Region':<6} {'Temp↔Pris':>12} {'Vind↔Pris':>12} {'n':>8}")
    print("─" * 44)

    for region in sorted(df["region"].unique()):
        sub = df[df["region"] == region]
        if len(sub) < 5:
            continue
        r_temp = sub["snitt_temp"].corr(sub["snitt_spotpris"])
        r_vind = sub["snitt_vind"].corr(sub["snitt_spotpris"])
        print(f"{region:<6} {r_temp:>+11.3f} {r_vind:>+11.3f} {len(sub):>8}")

    print()


# ─── Hovedprogram ─────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Hent strømpris og værdata for korrelasjonsstudie"
    )
    parser.add_argument(
        "--fra", default="2024-01-01", help="Startdato YYYY-MM-DD (standard: 2024-01-01)"
    )
    parser.add_argument(
        "--til",
        default=str(date.today() - timedelta(days=1)),
        help="Sluttdato YYYY-MM-DD (standard: i går)",
    )
    parser.add_argument(
        "--kun-aggreger",
        action="store_true",
        help="Hopp over nedlasting, bare bygg daglig_snitt på nytt",
    )
    parser.add_argument(
        "--eksporter",
        action="store_true",
        help="Eksporter til analyse_data.csv etter nedlasting",
    )
    args = parser.parse_args()

    if FROST_CLIENT_ID == "DIN_FROST_CLIENT_ID_HER":
        log.warning(
            "OBS: Frost API-nøkkel ikke satt!\n"
            "Sett miljøvariabelen: export FROST_CLIENT_ID='din-nøkkel'\n"
            "Registrer deg gratis på: https://frost.met.no/auth/requestCredentials.html"
        )

    conn = init_database(DB_FIL)

    if not args.kun_aggreger:
        # 1. Hent værobservasjoner for alle regioner
        for region in REGIONER:
            hent_vaer_for_region(region, args.fra, args.til, conn)

        # 2. Hent spotpriser
        hent_spotpris_for_periode(args.fra, args.til, conn)

    # 3. Bygg aggregert tabell
    bygg_daglig_snitt(conn)

    # 4. Vis korrelasjon
    vis_korrelasjon(conn)

    # 5. Eksporter til CSV (valgfritt)
    if args.eksporter:
        eksporter_csv(conn)

    conn.close()
    log.info("Ferdig!")


if __name__ == "__main__":
    main()
