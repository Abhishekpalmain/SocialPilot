# SocialPilot — Relationship Intelligence Platform

> Your relationships. On auto-pilot.

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/abhishekpalmain/socialpilot)

SocialPilot is an AI-powered relationship intelligence platform that analyses your chat exports through a 5-stage pipeline and surfaces actionable nudges so your friendships never quietly fade.

---

## ⚡ Quick Start (30 seconds)

**Just want to see the dashboard?**
Open `index.html` in your browser — demo data loads instantly. Done.

**Run with live backend API:**
```bash
pip install fastapi uvicorn pydantic python-dotenv
python backend_main_simple.py
# Then open index.html — it auto-connects to http://localhost:8000
```

**Full AI mode (requires Claude API key):**
```bash
cp .env.example .env          # Add your ANTHROPIC_API_KEY
pip install -r requirements.txt
python backend_main.py
```

**Docker (cleanest):**
```bash
docker compose up             # Everything starts at http://localhost
```

---

## ✨ Feature Overview

| Feature | Description |
|---|---|
| **Relationship Health** | Exponential decay scoring: `Health = 100 × e^(−λ×days) × reciprocity` |
| **Smart Nudges** | AI detects ghosting, sentiment drops, buried plans, life events |
| **Draft Generator** | 3-tone message drafts (Casual / Funny / Sincere) per contact |
| **Social Graph** | D3.js force-directed network — drag nodes, click to view contact |
| **Action Center** | Priority-sorted feed with wired one-click actions |
| **CSV / JSON Export** | One-click data export from toolbar or Quick Actions menu |
| **Dark Mode** | Full dark/light toggle with D3 graph redraw on switch |

---

## 🎨 Interface

- **Dark / Light mode** — `Ctrl+D` or toolbar toggle, preference saved
- **Keyboard shortcuts** — `Ctrl+K` search · `1–5` navigate views · `Ctrl+/` quick actions · `Esc` close
- **15 demo contacts** — pre-populated with varied health scores and backstories
- **Accessible** — skip link, ARIA labels, keyboard navigation

---

## 🔌 API Endpoints

| Endpoint | Method | Description |
|---|---|---|
| `/health` | GET | Health check with response time |
| `/contacts` | GET | All contacts with health scores |
| `/contacts/{name}/analysis` | GET | Deep analysis of one contact |
| `/nudges` | GET | Prioritized nudge queue |
| `/dashboard/summary` | GET | All KPIs in one call |
| `/draft` | POST | Generate a message draft |
| `/feedback` | POST | Submit nudge feedback |
| `/events` | GET | Extracted life events |
| `/social-graph` | GET | Graph nodes + edges for D3 |
| `/analytics/summary` | GET | Aggregated health analytics |
| `/export/csv` | GET | Download contacts as CSV |
| `/docs` | GET | Interactive Swagger documentation |

---

## 🏗️ Project Structure

```
SocialPilot/
├── index.html                  ← Complete frontend (single file, zero build step)
├── backend_main_simple.py      ← Demo backend — no API key needed (START HERE)
├── backend_main.py             ← Full AI backend (requires ANTHROPIC_API_KEY)
├── pipeline_ingestor.py        ← Chat file parser and PII cleaner
├── pipeline_analyzer.py        ← Claude-powered relationship analysis
├── pipeline_vector_store.py    ← ChromaDB semantic memory
├── pipeline_action_engine.py   ← Nudge generation and draft engine
├── requirements.txt            ← Python dependencies
├── Dockerfile
├── docker-compose.yml
├── nginx.conf
├── start.sh                    ← One-command local startup
├── deploy.sh                   ← Production deployment
├── .env.example
├── .gitignore
├── README.md
├── HOW_TO.md                   ← Full walkthrough guide
├── CHANGELOG.md
├── CONTRIBUTING.md
├── LICENSE
└── .github/
    ├── workflows/
    │   ├── ci.yml
    │   └── deploy.yml
    └── ISSUE_TEMPLATE/
        ├── bug_report.md
        └── feature_request.md
```

---

## 🔒 Environment Variables

| Variable | Default | Description |
|---|---|---|
| `ANTHROPIC_API_KEY` | — | Claude API key (full AI mode only) |
| `PORT` | `8000` | Backend server port |
| `ENVIRONMENT` | `development` | `development` or `production` |
| `CORS_ORIGINS` | localhost | Comma-separated allowed origins |
| `LOG_LEVEL` | `INFO` | Log verbosity |

---

*Built for Paradigm 1.0 · CodeBase, MPSTME · Team: **The Sopranos** · Made by [Abhishek Pal](https://github.com/abhishekpalmain)*
