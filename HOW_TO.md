# 📘 SocialPilot — Complete How-To Guide

---

## 🧒 If you're new here

SocialPilot reads your chat history, figures out which friendships are fading, and gives you a pre-written message — so you never accidentally ghost someone important.

It reads WhatsApp/Discord exports, runs them through AI analysis, and shows you a dashboard: who you've been neglecting, why, and exactly what to say.

---

## 📁 Project Structure

```
SocialPilot/
├── index.html                  ← The dashboard (open this in a browser)
├── backend_main_simple.py      ← Demo backend (no API key needed)
├── backend_main.py             ← Full AI backend (needs Claude API key)
├── pipeline_*.py               ← Data processing stages
├── requirements.txt            ← Python packages
├── Dockerfile / docker-compose.yml  ← Container setup
├── start.sh                    ← Quick start script
├── .env.example                ← Config template
└── README.md / HOW_TO.md       ← Documentation
```

---

## 🚀 How to Run It

### Option A — Demo Mode (No AI key, fastest)

**Step 1: Open the dashboard**
Just double-click `index.html` or drag it into your browser. Done — demo data loads instantly.

**Step 2 (optional): Connect a live backend**
```bash
pip install fastapi uvicorn pydantic python-dotenv
python backend_main_simple.py
```
Then refresh `index.html`. The "Live" indicator will turn green.

---

### Option B — Full AI Mode

```bash
cp .env.example .env
# Edit .env and set: ANTHROPIC_API_KEY=sk-ant-...
pip install -r requirements.txt
python backend_main.py
```

---

### Option C — Docker (cleanest)

```bash
docker compose up
# Visit http://localhost
```

---

## 🖱️ Dashboard Views

| Key | View | Description |
|---|---|---|
| `1` | Dashboard | Overview with graph, nudges, health, drafts |
| `2` | Contacts | Full contact grid with search and filter |
| `3` | Action Center | Prioritized to-do list sorted by urgency |
| `4` | Social Graph | Full-screen interactive D3 network |
| `5` | Pipeline | Technical architecture and activity charts |

---

## ⌨️ Keyboard Shortcuts

| Shortcut | Action |
|---|---|
| `⌘K` / `Ctrl+K` | Focus search bar |
| `⌘D` / `Ctrl+D` | Toggle dark/light mode |
| `⌘/` / `Ctrl+/` | Open Quick Actions menu |
| `Esc` | Close modal / clear search |
| `1` – `5` | Navigate between views |

---

## 📥 Exporting Data

- **CSV**: Click "↓ Export CSV" in the Contacts toolbar, or open Quick Actions (`⌘/`)
- **JSON**: Open Quick Actions → "Export Full JSON"
- **Backend CSV**: While backend is running, visit `http://localhost:8000/export/csv`

---

## 🔌 API Reference

While backend is running at `http://localhost:8000`:

| Endpoint | What it returns |
|---|---|
| `GET /` | API status |
| `GET /health` | Health check + response time |
| `GET /contacts` | All 15 contacts with scores |
| `GET /contacts/{name}/analysis` | Deep dive on one contact |
| `GET /nudges` | Prioritized nudge queue |
| `GET /dashboard/summary` | All KPIs in one call |
| `POST /draft` | Message draft (body: `{contact_name, style}`) |
| `POST /feedback` | Nudge feedback (body: `{nudge_id, action}`) |
| `GET /social-graph` | D3 graph data |
| `GET /analytics/summary` | Aggregate health stats |
| `GET /export/csv` | Download CSV |
| `GET /docs` | Interactive Swagger UI |

---

## 🧠 The AI Pipeline (step by step)

When you upload a chat file:

1. **Ingest** (`pipeline_ingestor.py`) — Reads WhatsApp/Discord exports, strips PII
2. **Parse & Clean** — Groups by conversation, calculates response times
3. **AI Analysis** (`pipeline_analyzer.py`) — Claude extracts health score, sentiment, events, anomalies
4. **Vector Store** (`pipeline_vector_store.py`) — ChromaDB stores semantic chunks for RAG
5. **Action Engine** (`pipeline_action_engine.py`) — Generates nudges and context-aware drafts

Health score formula:
```
Health = 100 × e^(−λ × days_since_contact) × reciprocity_factor
```
λ = ln(2)/30 → health drops 50% after 30 days of silence.

---

## 🌙 Dark Mode

Click the moon icon (🌙) in the top bar, or press `⌘D`. Your preference is saved and the D3 graph redraws in the new theme automatically.

---

## 🐞 Troubleshooting

| Problem | Fix |
|---|---|
| Dashboard shows but no live data | Start backend: `python backend_main_simple.py` |
| CORS error in console | Check `CORS_ORIGINS` in `.env` |
| "Module not found" | Run `pip install -r requirements.txt` |
| Port 8000 in use | Set `PORT=8001` in `.env` |
| Charts not rendering | Ensure Chart.js CDN is reachable; try hard refresh |
| Docker won't start | Open Docker Desktop first |

---

## 🔒 Environment Variables

Copy `.env.example` to `.env`:

| Variable | Example | Description |
|---|---|---|
| `ANTHROPIC_API_KEY` | `sk-ant-...` | Claude API key (full AI mode only) |
| `PORT` | `8000` | Backend port |
| `ENVIRONMENT` | `development` | `development` or `production` |
| `CORS_ORIGINS` | `https://yourdomain.com` | Allowed origins in production |
| `LOG_LEVEL` | `INFO` | `DEBUG` / `INFO` / `WARNING` / `ERROR` |

---

*SocialPilot v2.0.0 · Built for Paradigm 1.0 · CodeBase, MPSTME*
