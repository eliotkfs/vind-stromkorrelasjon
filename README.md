# Strømprosjekt – datainnsamling og korrelasjonsanalyse

## Problemstilling
> I hvilken grad korrelerer temperatur og vindstyrke med spotprisen på strøm i ulike regioner i Norge?

---

## Oppsett

### 1. Installer avhengigheter
```bash
pip install requests pandas
```

### 2. Skaff Frost API-nøkkel (gratis)
Gå til https://frost.met.no/auth/requestCredentials.html og registrer deg.
Du får en Client ID på e-post.

### 3. Sett API-nøkkelen som miljøvariabel
```bash
# Mac/Linux
export FROST_CLIENT_ID="din-nøkkel-her"

# Windows (cmd)
set FROST_CLIENT_ID=din-nøkkel-her
```

---

## Bruk

### Hent data for 2024
```bash
python hent_data.py --fra 2024-01-01 --til 2024-12-31
```

### Hent data og eksporter til CSV
```bash
python hent_data.py --fra 2024-01-01 --til 2024-12-31 --eksporter
```

### Bare rebuild aggregert tabell (hvis du allerede har data)
```bash
python hent_data.py --kun-aggreger
```

---

## Datakilder

| Kilde | Type | Tilgang | Eier |
|---|---|---|---|
| Frost API (frost.met.no) | Temperatur, vindstyrke | Gratis, krever registrering | Meteorologisk institutt |
| hvakosterstrommen.no | Spotpris per region | Gratis, åpent API | Privat aktør |

### Lisens og etikk
- **MET/Frost**: Data er utgitt under [Norsk lisens for offentlige data (NLOD)](https://data.norge.no/nlod/no/2.0). Fri å bruke og videredistribuere med kildeangivelse.
- **hvakosterstrommen.no**: Privat tjeneste. Sjekk [brukervilkårene](https://www.hvakosterstrommen.no/) ved publisering. Til akademisk bruk er dette normalt uproblematisk.
- **Ingen persondata** behandles i dette prosjektet.

---

## Databasestruktur (SQLite: strom_data.db)

```
vaerdata
  dato, region, stasjon_id, temperatur, vindstyrke

spotpris
  dato, region, pris_ore

daglig_snitt  ← brukes til analyse
  dato, region, snitt_temp, snitt_vind, snitt_spotpris, antall_stasjoner
```

---

## Norske prisregioner

| Kode | Navn | Eksempel stasjoner |
|---|---|---|
| NO1 | Østlandet | Blindern, Gardermoen |
| NO2 | Sørlandet | Kristiansand, Stavanger |
| NO3 | Midt-Norge | Trondheim, Molde |
| NO4 | Nord-Norge | Tromsø, Bodø |
| NO5 | Vestlandet | Bergen, Sogndal |

---

## Eksempel på output (analyse_data.csv)

```
dato;region;snitt_temp;snitt_vind;snitt_spotpris;antall_stasjoner
2024-01-01;NO1;-3.2;4.1;89.4;5
2024-01-01;NO5;2.1;8.7;62.1;4
```
