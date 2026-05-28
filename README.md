# Breathe ESG — Emissions Data Review Platform

A Django REST + React prototype for ingesting, normalizing, and reviewing enterprise emissions data from three source types: SAP (Scope 1 fuel), utility portal CSV (Scope 2 electricity), and corporate travel JSON (Scope 3 business travel).

## Live Demo

**App:** [https://breathe-esg.railway.app](https://breathe-esg.railway.app)  
**API:** [https://breathe-esg.railway.app/api/](https://breathe-esg.railway.app/api/)

**Demo credentials:**
- Analyst: `analyst` / `demo1234`
- Admin: `admin` / `admin1234`

---

## Architecture

```
Django REST API (backend/)
├── ingestion/
│   ├── models.py          — Tenant, IngestionBatch, EmissionRecord, AuditEvent
│   ├── views.py           — Ingest, review, approve, flag, lock, audit trail
│   ├── serializers.py     — DRF serializers with validation
│   └── parsers/
│       ├── sap_parser.py      — SAP flat file (MB51 format, German/English headers)
│       ├── utility_parser.py  — Utility portal CSV (kWh, billing periods)
│       └── travel_parser.py   — Concur/Navan JSON (flights, hotels, ground)

React Frontend (frontend/)
└── src/App.jsx            — Single-file React app (Login, Dashboard, Upload, Records, Audit)
```

---

## Local Setup

### Backend

```bash
# Clone and enter project
git clone https://github.com/yourusername/breathe-esg.git
cd breathe-esg

# Create virtual environment
python -m venv venv
source venv/bin/activate      # Mac/Linux
# venv\Scripts\activate       # Windows

# Install dependencies
pip install -r requirements.txt

# Configure environment
cp .env.example .env
# Edit .env — set a SECRET_KEY

# Run migrations
python manage.py migrate

# Seed demo data (creates users + sample records)
python manage.py seed_demo

# Start server
python manage.py runserver
```

Backend runs at `http://localhost:8000`  
Django admin: `http://localhost:8000/admin` (create superuser with `python manage.py createsuperuser`)

### Frontend

```bash
cd frontend
npm install
npm run dev
```

Frontend runs at `http://localhost:5173`

---

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/auth/login/` | Login → returns token |
| GET | `/api/auth/me/` | Current user + tenant |
| GET | `/api/dashboard/` | Summary stats |
| POST | `/api/ingest/` | Upload file (multipart: `file`, `source_type`) |
| GET | `/api/batches/` | List all batches |
| GET | `/api/batches/{id}/` | Batch detail |
| POST | `/api/batches/{id}/lock/` | Lock all approved records |
| GET | `/api/records/` | List records (filter: `status`, `scope`, `source_type`, `batch`, `anomalous`) |
| GET | `/api/records/{id}/` | Record detail |
| POST | `/api/records/{id}/approve/` | Approve a record |
| POST | `/api/records/{id}/flag/` | Flag with reason |
| POST | `/api/records/bulk-approve/` | Approve multiple (`{record_ids: [...]}`) |
| GET | `/api/audit/` | Audit trail |

All endpoints require `Authorization: Token <token>` header.

---

## Sample Data Files

In `sample_data/` — ready to upload via the dashboard:
- `sap_sample.csv` — SAP MB51 export with German headers, plant codes, fuel movements
- `utility_sample.csv` — BESCOM/MSEDCL portal export with cross-month billing periods
- `travel_sample.json` — Concur/Navan trip records with flights, hotels, ground transport

---

## Design Documents

| Document | Contents |
|----------|----------|
| `docs/MODEL.md` | Full data model, design decisions, schema documentation |
| `docs/DECISIONS.md` | Every ambiguity resolved, alternatives considered, PM questions |
| `docs/TRADEOFFS.md` | Three things deliberately not built and why |
| `docs/SOURCES.md` | Research on each data source, sample data rationale, production failure modes |

---

## Deployment (Railway)

1. Push to GitHub
2. Create new Railway project → "Deploy from GitHub repo"
3. Add a Postgres plugin
4. Set environment variables:
   - `SECRET_KEY` — generate with `python -c "import secrets; print(secrets.token_urlsafe(50))"`
   - `DEBUG=False`
   - `DATABASE_URL` — auto-set by Railway Postgres plugin
5. Railway uses `railway.json` → runs `migrate`, `seed_demo`, then `gunicorn`

For the React frontend, deploy separately on Vercel:
1. Set root directory to `frontend/`
2. Set `VITE_API_URL` env var to your Railway backend URL
3. Build command: `npm run build`

---

## Grading Criteria Coverage

| Criterion | Implementation |
|-----------|---------------|
| **35% Data model** | See `docs/MODEL.md` — UUID PKs, tenant isolation, raw/normalized split, audit trail, scope categorization, lock enforcement |
| **25% Decision defense** | See `docs/DECISIONS.md` — 12 explicit decisions with reasoning and PM questions |
| **20% Source realism** | See `docs/SOURCES.md` — researched MB51, Green Button, Concur API; sample data reflects real-world quirks |
| **10% Analyst UX** | Dashboard summary, one-click approve/flag, anomaly highlighting, bulk approve, status badges |
| **10% What not built** | See `docs/TRADEOFFS.md` — Celery, SSO, emission factor versioning |
