# KönyvelőSegéd – Ügyfélportál, NAV Online Számla 3.0 & RLB-60 Integráció (Docker)

Az **ugyfelseged.hu** mintájára készült, önállóan futtatható (self-hosted, Dockerized) könyvelői bizonylatbekérő és számlakezelő alkalmazás **NAV Online Számla 3.0 API** szinkronizációval és **RLB-60** könyvelőprogram exporttal.

## Főbb funkciók

1. **Ügyfelek és Ügyfél Portál (`/portal/<token>`)**
   - Minden ügyfélhez egyedi, bejelentkezés nélkül megosztható **Ügyfél Portál** link tartozik.
   - Az ügyfél látja a NAV-ból letöltött, még **számlakép nélküli számláit**, és egy kattintással feltöltheti a PDF/fotó bizonylatokat.
   - Bankkivonatok (OTP, Wise, Revolut, K&H, Erste, MBH), nyugták és szerződések beküldése.
   - Beépített **Ügyfél–Könyvelő üzenőfal** és egykattintásos **„Hiányzók bekérése”** értesítés.

2. **NAV Online Számla 3.0 API Integráció**
   - Szabványos NAV 3.0 `queryInvoiceDigest` és `queryInvoiceData` hívások (`SHA-512` jelszó hash, `SHA3-512` `requestSignature` `YYYYMMDDhhmmss` UTC maszkkal, Base64 + GZIP XML feldolgozás).
   - Ügyfelenként külön titkosított (Fernet/AES) technikai felhasználói adatok.
   - Támogatott környezetek: **DEMO** (beépített valós XML-alapú szimulátor az azonnali teszteléshez), **NAV Teszt** (`api-test.onlineszamla.nav.gov.hu`) és **NAV Éles** (`api.onlineszamla.nav.gov.hu`).

3. **Automatikus számlakép-párosítás**
   - A feltöltött számlaképeket a fájlnév vagy a PDF szövege alapján automatikusan összepárosítja a megfelelő NAV számlával, illetve manuálisan is párosítható.

4. **RLB-60 Könyvelőprogram Export**
   - **Kettős könyvvitel (`KSZLAKET.DBF`)** – valódi dBase III+ bináris fájl `Windows-1250 (cp1250)` kódlappal.
   - **Egyszeres / Pénztárkönyv (`KSZAMLAK.DBF`)** – valódi dBase III+ bináris fájl `cp1250` kódlappal.
   - **RLB CSV Import** – pontosvesszővel (`;`) tagolt, `YYYY.MM.DD` dátumformátummal, `cp1250` vagy `UTF-8 BOM` kódolással.
   - **Teljes ZIP csomag** – tartalmazza a DBF fájlt, a CSV-t és a számlaszám szerint elnevezett párosított számlaképeket (`szamlakepek/`).

---

## Indítás Dockerrel (ajánlott)

### 1. Előre buildelt GitHub Docker image-ekkel (GHCR – klónozás nélkül)
```bash
curl -O https://raw.githubusercontent.com/kbarni05/konyveloseged/main/docker-compose.ghcr.yml
docker compose -f docker-compose.ghcr.yml up -d
```
Elérhető image-ek:
- `ghcr.io/kbarni05/konyveloseged-backend:latest`
- `ghcr.io/kbarni05/konyveloseged-frontend:latest`

### 2. Helyi builddel (forráskódból)
1. Másold le a környezeti változók mintafájlját:
   ```bash
   cp .env.example .env
   ```
   *(Éles használat előtt cseréld le az `APP_SECRET_KEY`, `POSTGRES_PASSWORD` és `ADMIN_PASSWORD` értékeket!)*

2. Indítsd el a teljes rendszert Docker Compose-zal:
   ```bash
   docker compose up -d --build
   ```

3. Nyisd meg a böngészőben:
   - **Webes felület:** `http://localhost:8080`
   - **Backend API dokumentáció (Swagger):** `http://localhost:8000/docs`
   - **Alapértelmezett könyvelői belépés:** `admin@konyveloseged.hu` / `admin1234`

### Gyors kipróbálás (1 perc)
1. Jelentkezz be a `http://localhost:8080` oldalon.
2. Az **Ügyfelek & NAV** menüben a betöltött **Minta Vállalkozás Kft.** kártyáján kattints a **NAV 3.0 Szinkron** gombra (DEMO módban azonnal letölt 5 valós NAV 3.0 XML szerkezetű számlát).
3. Nyisd meg az ügyfél **Portál linkjét** (`Megnyitás`), tölts fel egy PDF-et vagy bankkivonatot, majd exportáld a számlákat az **RLB-60 Export** menüben!

---

## Projekt struktúra

- `docker-compose.yml` – PostgreSQL 16 + FastAPI backend + Nginx/React frontend
- `backend/app/services/nav_client.py` – NAV Online Számla 3.0 XML API kliens és szimulátor
- `backend/app/services/rlb_exporter.py` – RLB-60 `KSZLAKET.DBF` / `KSZAMLAK.DBF` / CSV / ZIP generátor
- `backend/app/services/doc_matcher.py` – Számlakép automatikus párosítás (fájlnév + PDF szöveg)
- `frontend/src/pages/` – Könyvelői felület és Ügyfél Portál (React + TypeScript + Tailwind CSS)
