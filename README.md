# SaharaWatch Europe

Automatizált szinoptikus meteorológiai és szaharai por-monitoring Európára, Észak-Afrikára és a Kárpát-medencére.

## Napi adatfolyam

- [Aktuális, strukturált jelentésadatok](latest/summary.json), séma 3.
- [GitHub Actions – napi adatgyűjtés](https://github.com/eoliandust-max/-saharawatch-europe/actions/workflows/daily-evidence.yml), 04:15 UTC körüli indítás (05:15 téli, 06:15 nyári magyar idő).
- [BDRC regressziós teszt](https://github.com/eoliandust-max/-saharawatch-europe/actions/workflows/bsc-smoke.yml).
- A JSON minden esetben tartalmazza a közzététel idejét és az adatgyűjtő futás azonosítóját. A hiányzó mező nem nulla.

## Por: két egymást kiegészítő produktum

1. **SDS-WAS multimodell-medián DOD (550 nm):** a [nyilvános BDRC dashboard](https://dust.aemet.es/daily_dashboard/) ténylegesen betöltött GeoJSON-rétegeinek földrajzi metszései. A H+00, H+24, H+48, H+72 címkéket és a betöltött fájlokat a böngészőben együtt ellenőrizzük. A fájl előtagja háromórás index: 00, 08, 16, 24. A H+12/04 párost külön korábbi teszt igazolta. A névleges bázisidő nem az egyes ensemble-tagok futáskezdete. Az osztályok nem pontos területi átlagok.
2. **MONARCH vertikális porkoncentráció:** két pont (Budapest és Kaposvár környezetében, a térképen igazolt koordinátákon). A nyilvánosan megjelenített profilábra koncentrációosztályai, 3 órás időlépcsőkkel és a diagramon ténylegesen elérhető magasságokkal, legfeljebb 12 km-ig. A profil címében szereplő koordináták és a felugró felszíni érték azonos időpontú chart-értéke keresztellenőrzött; a nem ellenőrzött pont nem használható.

A `bsc_profiles.points` mezőben a `height_m` a mátrix sorainak, a `valid_utc` az oszlopoknak a kulcsa. A `class_lower_ug_m3_by_height_time` értékei µg/m³-ben az osztály alsó határai, nem pontos koncentrációk; határok: 0, 5, 20, 50, 200, 500, 2000, 5000, 20000. A legfelső osztály >20000. A null hiányzó vagy maszkolt adat, nem pormentesség. A 0 a 0–5 µg/m³ osztályt jelenti. A diagram magassági referenciája (MSL/AGL) nincs egyértelműen igazolva; a pontprofilok nem reprezentálnak országos átlagot, és osztályokból UT/MT tömegarány nem számítandó.

Forrás: WMO Barcelona Dust Regional Center és SDS-WAS NAMEE partnerek. [BDRC felhasználói útmutató](https://dust.aemet.es/products/user-guide).

## Meteorológia

Nyilvános GFS 0,25° modelladatok és HungaroMet előrejelzési szöveg; az ECMWF, DWD, CAMS térképek csak akkor jelölhetők ellenőrzöttnek, ha ténylegesen értelmezhető produktum hozzáférhető. A GFS RH és jégre vonatkozó RHi elkülönítendő. A nedves szállítószalag diagnosztikai proxy nem pályaszámítással igazolt WCB. A cirrus- és PV-hatások hipotézisként értékelendők, nem közvetlen modellmegfigyelésként.

Regisztráció és saját API-kulcs nem szükséges. A porprofilokhoz nincs szükség numerikus por-modellfájlok letöltésére.
