# Material Coverage & Demand Automation Hub

React + FastAPI + MongoDB rebuild of the single-file "Live Multi-Level MRP" page, with the same screens and the
same netting logic, plus real-time shipment tracking. **No data is bundled** — the hub starts empty and is
filled from QAD Excel/CSV exports.

```
frontend/   React 18 + Vite + Tailwind 3 (same palette/classes as the original), Chart.js, Leaflet
backend/    FastAPI, MongoDB (pymongo), PyJWT, openpyxl (read) / xlsxwriter + reportlab (Excel/PDF out)
```

## What was kept, what moved

| Original (browser) | Now |
|---|---|
| 5 tabs, header, filter bar, tables, KPIs, charts | Same layout and Tailwind classes, as React components |
| Multi-level netting engine (`runMultiLevelMRP`) | Ported 1:1 to `backend/app/services/mrp_engine.py`, runs on the server |
| Excel parsing in the browser (SheetJS) | `ingest.py` / `excel_io.py` (same column aliases, alt-BOM / scrap-credit rules, EUR/INR conversion, `max(0, ordered − invoiced)`) |
| Embedded 1.8 MB dataset | Removed. Data lives in MongoDB and is replaced by uploads |
| Client-side `XLSX.writeFile` exports | Server-side Excel **and PDF** (small PDF button beside each export) |
| Single user | JWT auth, roles, SSO, audit log, live multi-user refresh over WebSocket |
| — | New tab **Shipment Tracking** |

Verified parity: the Python engine was run against the original JavaScript engine on the original dataset
(2,656 components, two different scope/horizon/site/FG-netting settings) — all values and row order identical.

## Run it (development)

```bash
# API  (no MongoDB needed with DB_BACKEND=memory; use MONGO_URI=mongodb://localhost:27017 for the real thing)
cd backend && python -m venv .venv && . .venv/bin/activate && pip install -r requirements-dev.txt
DB_BACKEND=memory uvicorn app.main:app --reload
pytest                                                                      # 28 tests
# UI
cd frontend && npm install && npm run dev                                   # http://localhost:5173 (proxies /api)
npm test                                                                    # filter / formatting tests
```
Open the UI: the first visit offers one-time **Create administrator** (or set `ADMIN_EMAIL`/`ADMIN_PASSWORD`).
Then *Live Auto-Ingest Hub* → upload Master BOM, Plan, Inventory, Purchase exports (`.xlsx` or `.csv`; "Download
Template" gives the expected headers). **Production install: see "Production deployment" below.**

## Access control and the Admin Console

Sign in as an administrator and open **Admin Console** (visible to anyone holding a `console:*` permission).

| Section | What it does |
|---|---|
| **Users** | Create / edit / disable users, reset passwords, choose a role, restrict the **data scope** (sites and/or HPLs), and add per-user **Allow / Deny** overrides for any feature. |
| **Roles & Feature Permissions** | Feature × role matrix. Built-in roles (admin, planner, logistics, viewer) can be edited; custom roles can be created and deleted. Administrator is locked to every feature so the console cannot lock itself out. |
| **Rules & Thresholds** | Numeric rules that drive the calculations, plus alert rules (below). Saved rules apply to every user immediately (live refresh over WebSocket) and are written to the audit log. |
| **Audit Log** | Sign-ins, user/role/settings changes, uploads (including forced ones), shipment edits. |

**Feature permissions** (effective permission = role permissions + user *Allow* − user *Deny*):
`mrp:view`, `shipments:view`, `shipments:write`, `ingest:bom`, `ingest:plan`, `ingest:inventory`, `ingest:po`, `export`,
`console:users`, `console:settings`, `console:audit`. The UI hides tabs a user cannot use, and **the API enforces the same
permissions** (a hidden tab is not the only protection).

**Data scope.** A user limited to site `49540` or HPL `147` sees only that slice everywhere: BOM Explorer, Shortage Radar,
Where-Used, analytics, exports, and the shortage flags on shipments. Empty scope = everything.

**Rules & thresholds** (defaults reproduce the original hub exactly: 0 / 0 / 0):

| Rule | Effect |
|---|---|
| Safety buffer % | Net requirement is inflated by this % before comparing with supply |
| Shortage tolerance % / minimum qty | Shortages at or below these are treated as covered |
| CRITICAL when shortage ≥ % | Rows get a red *CRITICAL SHORTAGE* badge; counted separately |
| Arriving-soon window, late grace, medium-risk window (days) | Shipment KPIs and risk logic |
| Row-count guard % | An upload with that % fewer rows than the loaded feed is blocked (admin can override; override is audited) |
| Max upload size, stale-after days | Upload limit; amber banner when the oldest feed is older than the limit |
| **Alert rules** | e.g. *Components in shortage > 100*, *Overdue shipments ≥ 1*, *Days since refresh > 7*; shown in the bell for every user |

SSO users are mapped to a role through `SSO_ROLE_MAP` (any role id, built-in or custom).

## Authentication & SSO

* Local accounts: scrypt password hashes, 30-min access JWT + 7-day rotating refresh JWT (revocable on logout), lock-out after 5 failures.
* **OIDC** (Entra ID, Okta, Keycloak, Google…): set `OIDC_ISSUER/CLIENT_ID/CLIENT_SECRET`; redirect URI is `<PUBLIC_URL>/api/auth/oidc/callback`.
  Authorization-code flow with PKCE + nonce, ID token verified against the IdP's JWKS, users are created on first login.
* **SAML 2.0**: `pip install python3-saml` (needs `libxmlsec1`), set the `SAML_*` variables; SP metadata at `/api/auth/saml/metadata`, ACS at `/api/auth/saml/acs`.
* IdP groups → roles through `SSO_ROLE_MAP`; restrict e-mail domains with `SSO_ALLOWED_DOMAINS`; set `ALLOW_LOCAL_LOGIN=false` for SSO-only.
* Tokens never travel in URLs: the SSO callback hands the browser a 2-minute single-use code that is exchanged for tokens.

## Shipment tracking

* Table + live map + per-shipment timeline, KPIs (active, in transit, delayed, arriving ≤ 7 d, on-time %), charts, Excel/PDF export.
* **Linked to MRP:** every shipment line is checked against the current shortage list; shipments carrying items in shortage are flagged, and risk turns *high* when ETA is later than the need-by date or overdue.
* Live: any create/update/event is pushed to every open browser over `/api/ws` (green **LIVE** badge).
* Feeds: manual entry, Excel/CSV import (template button), or carrier/TMS push:

```bash
curl -X POST https://hub.example.com/api/integrations/carrier-events \
  -H "X-API-Key: <value from CARRIER_API_KEYS>" -H "Content-Type: application/json" \
  -d '{"events":[{"shipmentNo":"SHP-1001","status":"customs","location":"JNPT Nhava Sheva","lat":18.95,"lng":72.95,"ts":"2026-12-30T08:15:00Z","eta":"2027-01-06"}]}'
```
Statuses: planned, in_transit, at_port, customs, out_for_delivery, delivered, delayed, exception, cancelled.
Out-of-order events are stored but do not move the shipment backwards. The map needs coordinates (lat/lng) — the hub does not geocode.

## Integrations

Ingest is source-agnostic (`services/ingest.py` takes rows keyed by QAD column header). `services/integrations.py`
contains a read-only ODBC view adapter skeleton (`OdbcViewSource`, SELECT on named views only) and the `RowSource`
interface for a future REST connector; neither is wired to a route yet.

## Notes & limits

* **Exports** use xlsxwriter (Excel) and reportlab (PDF) on the Python side — the equivalent of ExcelJS/PDF rendering in the Node stack. PDF shows up to 600 rows; Excel has them all.
* `.xls` (legacy binary) is rejected with a message — re-save the QAD export as `.xlsx`/`.csv`.
* Scale-out: the live-update hub and login throttle are in-process, so run **one API worker** (default). For several replicas add Redis pub/sub in `services/realtime.py` and move the throttle to the gateway.
* Browser sessions keep tokens in `sessionStorage`; for stricter deployments move the refresh token to an `HttpOnly` cookie behind your reverse proxy.


## Production deployment (4 vCPU · 8 GB RAM · 100 GB SSD · 30 daily backups)

Target host: Ubuntu 22.04/24.04 or RHEL 9, Docker, a DNS name pointing at the server, a TLS certificate, ports 80 and 443
open to users. MongoDB Community 7 runs as a container of the stack (the `mongo:7` image) on its own private network.

### Sizing (how the stack fits the box)

| Container | Memory limit | CPU limit | Notes |
|---|---:|---:|---|
| mongo | 3.0 GB | 1.5 | WiredTiger cache capped at 2 GB (default would be ~3.5 GB), zstd compression, auth on, no published port |
| api | 2.0 GB | 2.0 | one uvicorn worker (live-update hub is in-process), Mongo pool 30, read-only filesystem |
| web (nginx) | 0.25 GB | 0.5 | TLS, static UI, reverse proxy, rate limiting |
| backup | 0.25 GB | 0.5 | `mongodump` once a day |
| **Total** | **5.5 GB** | | leaves ~2.5 GB for the OS, Docker and page cache |

Disk: images ≈ 2 GB, MongoDB data and logs are small (container logs are capped at 3 × 10 MB per container), so the 100 GB SSD
has a very large margin. Backups: each compressed archive is roughly the size of the live dataset; 30 copies stay far below
the 50–100 GB volume for MRP data of this size, and the job refuses to run (and keeps old copies) if free space drops below
`BACKUP_MIN_FREE_GB`. Check real numbers after a week with `docker compose run --rm backup list`.

### Install

```bash
# 1. Docker (Ubuntu: https://docs.docker.com/engine/install/ubuntu/ | RHEL 9: https://docs.docker.com/engine/install/rhel/)
sudo systemctl enable --now docker

# 2. Host tuning recommended for MongoDB
echo 'vm.swappiness=1' | sudo tee /etc/sysctl.d/90-mathub.conf && sudo sysctl --system
sudo bash -c 'echo never > /sys/kernel/mm/transparent_hugepage/enabled'   # persist with a systemd unit or tuned profile

# 3. Firewall (only 80/443 from users; SSH from your admin network)
sudo ufw allow 80,443/tcp                                              # Ubuntu
sudo firewall-cmd --permanent --add-service={http,https} && sudo firewall-cmd --reload   # RHEL 9

# 4. Code, configuration, certificate, backup volume
sudo mkdir -p /srv/mat-hub/backups /etc/mat-hub/certs                  # mount the backup disk on /srv/mat-hub/backups
cp .env.example .env && chmod 600 .env                                 # set DOMAIN, passwords, JWT_SECRET, TLS_DIR, BACKUP_DIR
sudo cp fullchain.pem privkey.pem /etc/mat-hub/certs/                  # from your CA / Let's Encrypt (test: ./scripts/make-selfsigned.sh hub.example.com)

# 5. Check, start
./scripts/preflight.sh
docker compose up -d --build
docker compose ps                                                      # all four should become "healthy"
```
Browse to `https://<DOMAIN>`, create the administrator, then create users in **Admin Console → Users**.
On RHEL (SELinux enforcing) the bind mounts already carry the `:z` label. If you run rootless Podman instead of Docker,
use `podman-compose` and publish 8443/8080 behind a port redirect — binding 443 needs root or `net.ipv4.ip_unprivileged_port_start=80`.

**Certificates.** nginx reads `fullchain.pem` / `privkey.pem` from `TLS_DIR`. After renewing, `docker compose exec web nginx -s reload`.
Let's Encrypt example: `certbot certonly --standalone -d <DOMAIN>` (stop `web` during issue, or use the DNS challenge), then copy/link the files
and add a renewal hook that runs the reload command.

### Backups and restore

* `backup` takes a gzip'd `mongodump` archive daily at `BACKUP_TIME` (default 02:30), writes a SHA-256 next to it, validates it
  (`gzip -t` + `mongorestore --dryRun`), then keeps the newest `BACKUP_RETENTION` copies (default **30**). A failed or invalid dump never deletes older copies.
* Healthcheck turns red if no valid backup exists from the last 26 h (`docker compose ps`).

```bash
docker compose run --rm backup now                 # extra backup right now
docker compose run --rm backup list
docker compose run --rm backup verify              # newest (or: verify mathub-2026-12-30_0230.archive.gz)
docker compose run --rm backup restore mathub-2026-12-30_0230.archive.gz     # asks you to type RESTORE
docker compose restart api                         # reload the dataset after a restore
```
A backup on the same server does not protect against losing the server: mount a separate disk on `BACKUP_DIR` and, if you can, copy it
off-site (`rsync -a /srv/mat-hub/backups/ backup-host:/path/`). Do a test restore on a spare machine once.

### Operations

```bash
docker compose logs -f api            # application log (sign-ins, uploads, errors)
docker compose pull mongo && docker compose up -d --build   # update (minor MongoDB 7.x updates are in-place)
docker stats --no-stream              # real memory use vs. the limits above
```
Scale notes: the stack is meant for one API worker. If the host is later enlarged, raise `--wiredTigerCacheSizeGB` (≈ 50% of free RAM) and the limits together.

## API map (`/api/docs` in non-production)

`POST /mrp/analysis` · `POST /mrp/where-used` · `POST /export/mrp` · `POST /ingest/{bom|plan|inventory|po}` ·
`GET /ingest/templates/{kind}.xlsx` · `GET|POST /shipments` · `GET|DELETE /shipments/{no}` · `POST /shipments/{no}/events` ·
`POST /shipments/import` · `GET /shipments/export` · `POST /integrations/carrier-events` · `WS /ws` ·
`/auth/*` (login, refresh, logout, bootstrap, oidc, saml, sso/exchange) · `GET /alerts` · `/admin/*` (meta, users, roles, settings, audit)
