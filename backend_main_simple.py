"""
SocialPilot — Relationship Intelligence Backend (Simplified / Demo)
FastAPI backend without external AI dependencies — safe to run without any API keys.

Run:
    python backend_main_simple.py
    # or
    uvicorn backend_main_simple:app --host 0.0.0.0 --port 8000 --reload
"""

import os
import csv
import io
import time
import logging
import threading
from datetime import datetime, timedelta
from typing import Optional

import uvicorn
from fastapi import FastAPI, HTTPException, BackgroundTasks, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, field_validator
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

# ─── Logging ──────────────────────────────────────────────────
logging.basicConfig(
    level=getattr(logging, os.getenv("LOG_LEVEL", "INFO")),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("socialpilot")

# ─── CORS Configuration ───────────────────────────────────────
# Production: set CORS_ORIGINS env var to comma-separated list of allowed origins
#   e.g.  CORS_ORIGINS=https://yourdomain.com,https://app.yourdomain.com
_cors_env = os.getenv("CORS_ORIGINS", "")
ALLOWED_ORIGINS: list = (
    [o.strip() for o in _cors_env.split(",") if o.strip()]
    if _cors_env
    else [
        "http://localhost",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
        "http://localhost:3000",
        "null",          # covers file:// origin when opening HTML directly in a browser
    ]
)

# ─── Rate Limiter ─────────────────────────────────────────────
# Protects expensive endpoints (e.g. /draft which calls Claude)
# and prevents bot abuse on public Render deployments.
limiter = Limiter(key_func=get_remote_address, default_limits=["60/minute"])

# ─── App ──────────────────────────────────────────────────────
app = FastAPI(
    title="SocialPilot API",
    description="Relationship Intelligence Automation Pipeline — Demo Mode",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    # Allows localhost on any port AND any *.onrender.com subdomain
    # so the Render-deployed frontend works without hardcoding the URL.
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?|https://[a-z0-9-]+\.onrender\.com",
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-Requested-With"],
    allow_credentials=False,
    max_age=3600,
)


# ─── Global Exception Handlers ────────────────────────────────
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Catch-all — never leak internal stack traces to the client."""
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": "An internal server error occurred. Please try again."},
    )


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


# ─── Data Models ──────────────────────────────────────────────
class DraftRequest(BaseModel):
    contact_name: str
    style: str          # casual | funny | sincere
    context_summary: Optional[str] = None

    @field_validator("contact_name")
    @classmethod
    def name_not_empty(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("contact_name must not be empty")
        return v

    @field_validator("style")
    @classmethod
    def valid_style(cls, v: str) -> str:
        allowed = {"casual", "funny", "sincere"}
        if v.lower() not in allowed:
            raise ValueError(f"style must be one of {allowed}")
        return v.lower()


class FeedbackRequest(BaseModel):
    nudge_id: str
    action: str         # accepted | dismissed | snoozed
    contact_name: Optional[str] = None

    @field_validator("nudge_id")
    @classmethod
    def nudge_id_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("nudge_id must not be empty")
        return v.strip()


# ─── In-Memory Data Store ─────────────────────────────────────
class DataStore:
    def __init__(self):
        # FIXED: Use a proper RLock so that reset() and concurrent reads don't
        # produce RuntimeError: "dictionary changed size during iteration".
        self._lock = threading.RLock()
        # FIXED: Use a Lock for the ingest flag so concurrent requests can't
        # create a race condition on the check-and-set.
        self._ingest_lock = threading.Lock()
        self._ingest_running = False
        self.reset()

    def reset(self):
        """Reload all data from scratch (used by /ingest/synthetic)."""
        with self._lock:
            self.contacts = self._generate_contacts()
            self.nudges = self._generate_nudges()
            self.events = self._generate_events()
            self.dashboard_stats = self._generate_stats()
        logger.info("DataStore ready — %d contacts, %d nudges", len(self.contacts), len(self.nudges))

    def _generate_contacts(self):
        return [
            {
                "name": "Priya S.",
                "health_score": 22, "decay_rate": 0.8, "last_contact_days": 8,
                "sentiment_trend": "declining", "reciprocity_score": 0.3,
                "pending_threads": ["pitch deck feedback"],
                "extracted_events": ["startup_pitch", "deadline_friday"],
                "anomalies": [{"type": "ghosting", "severity": "high"}],
            },
            {
                "name": "Karan B.",
                "health_score": 15, "decay_rate": 0.95, "last_contact_days": 28,
                "sentiment_trend": "declining", "reciprocity_score": 0.15,
                "pending_threads": ["no_recent_thread"],
                "extracted_events": ["college_connection"],
                "anomalies": [{"type": "fading", "severity": "high"}],
            },
            {
                "name": "Varun T.",
                "health_score": 29, "decay_rate": 0.85, "last_contact_days": 18,
                "sentiment_trend": "declining", "reciprocity_score": 0.25,
                "pending_threads": ["unanswered_message"],
                "extracted_events": ["once_close"],
                "anomalies": [{"type": "fading", "severity": "high"}],
            },
            {
                "name": "Arjun K.",
                "health_score": 38, "decay_rate": 0.6, "last_contact_days": 12,
                "sentiment_trend": "stable", "reciprocity_score": 0.7,
                "pending_threads": ["zomato_offer_discussion"],
                "extracted_events": ["new_job", "week1_checkin"],
                "anomalies": [{"type": "life_change", "severity": "medium"}],
            },
            {
                "name": "Simran G.",
                "health_score": 35, "decay_rate": 0.65, "last_contact_days": 15,
                "sentiment_trend": "declining", "reciprocity_score": 0.5,
                "pending_threads": ["project_launch_followup"],
                "extracted_events": ["product_launch"],
                "anomalies": [{"type": "frequency_drop", "severity": "medium"}],
            },
            {
                "name": "Nisha V.",
                "health_score": 45, "decay_rate": 0.5, "last_contact_days": 7,
                "sentiment_trend": "mixed", "reciprocity_score": 0.6,
                "pending_threads": ["breakup_support"],
                "extracted_events": ["relationship_change"],
                "anomalies": [{"type": "emotional_crisis", "severity": "medium"}],
            },
            {
                "name": "Siddharth T.",
                "health_score": 18, "decay_rate": 0.9, "last_contact_days": 21,
                "sentiment_trend": "declining", "reciprocity_score": 0.2,
                "pending_threads": ["exam_prep"],
                "extracted_events": ["exam_stress", "gate_prep"],
                "anomalies": [{"type": "fading", "severity": "high"}],
            },
            {
                "name": "Rohan M.",
                "health_score": 61, "decay_rate": 0.3, "last_contact_days": 5,
                "sentiment_trend": "positive", "reciprocity_score": 0.8,
                "pending_threads": ["ramen_plan"],
                "extracted_events": ["buried_plan", "food_meeting"],
                "anomalies": [],
            },
            {
                "name": "Dev S.",
                "health_score": 55, "decay_rate": 0.35, "last_contact_days": 6,
                "sentiment_trend": "stable", "reciprocity_score": 0.75,
                "pending_threads": [],
                "extracted_events": ["meme_exchange"],
                "anomalies": [],
            },
            {
                "name": "Tarun A.",
                "health_score": 57, "decay_rate": 0.32, "last_contact_days": 9,
                "sentiment_trend": "positive", "reciprocity_score": 0.7,
                "pending_threads": ["startup_update"],
                "extracted_events": ["startup_journey"],
                "anomalies": [],
            },
            {
                "name": "Meera R.",
                "health_score": 74, "decay_rate": 0.2, "last_contact_days": 3,
                "sentiment_trend": "positive", "reciprocity_score": 0.9,
                "pending_threads": ["weekend_plans"],
                "extracted_events": ["social_invitation", "moved_bandra"],
                "anomalies": [],
            },
            {
                "name": "Rhea M.",
                "health_score": 68, "decay_rate": 0.25, "last_contact_days": 4,
                "sentiment_trend": "positive", "reciprocity_score": 0.85,
                "pending_threads": ["dance_performance"],
                "extracted_events": ["upcoming_performance"],
                "anomalies": [],
            },
            {
                "name": "Ananya K.",
                "health_score": 82, "decay_rate": 0.15, "last_contact_days": 2,
                "sentiment_trend": "positive", "reciprocity_score": 0.92,
                "pending_threads": [],
                "extracted_events": ["birthday_coming", "regular_catch_up"],
                "anomalies": [],
            },
            {
                "name": "Ishaan P.",
                "health_score": 91, "decay_rate": 0.1, "last_contact_days": 1,
                "sentiment_trend": "positive", "reciprocity_score": 0.95,
                "pending_threads": [],
                "extracted_events": ["microsoft_internship"],
                "anomalies": [],
            },
            {
                "name": "Kavya N.",
                "health_score": 88, "decay_rate": 0.12, "last_contact_days": 2,
                "sentiment_trend": "positive", "reciprocity_score": 0.9,
                "pending_threads": [],
                "extracted_events": ["hackathon_win"],
                "anomalies": [],
            },
        ]

    def _generate_nudges(self):
        return [
            {"id": "nudge_1", "title": "Priya S. — Overdue Reply",
             "description": "8 days since her pitch deck question — urgent.",
             "urgency": "high", "contact": "Priya S.", "type": "reply", "priority_score": 95},
            {"id": "nudge_2", "title": "Karan B. — Critical Fade",
             "description": "28 days without contact — health at 15%. Urgent reactivation needed.",
             "urgency": "high", "contact": "Karan B.", "type": "reactivate", "priority_score": 92},
            {"id": "nudge_3", "title": "Siddharth T. — Fading Fast",
             "description": "21 days silent, health at 18%. Reactivate now.",
             "urgency": "high", "contact": "Siddharth T.", "type": "reactivate", "priority_score": 90},
            {"id": "nudge_4", "title": "Arjun K. — New Job Week 1",
             "description": "Started at Zomato 12 days ago, hasn't heard from you.",
             "urgency": "moderate", "contact": "Arjun K.", "type": "check_in", "priority_score": 80},
            {"id": "nudge_5", "title": "Varun T. — Losing Touch",
             "description": "18 days of silence — once close, now drifting.",
             "urgency": "moderate", "contact": "Varun T.", "type": "check_in", "priority_score": 78},
            {"id": "nudge_6", "title": "Rohan M. — Buried Plan",
             "description": "Ramen plan mentioned 23 days ago, still unpinned.",
             "urgency": "low", "contact": "Rohan M.", "type": "plan", "priority_score": 60},
            {"id": "nudge_7", "title": "Nisha V. — Support Needed",
             "description": "Mentioned a breakup last week. A caring check-in matters.",
             "urgency": "low", "contact": "Nisha V.", "type": "support", "priority_score": 70},
        ]

    def _generate_events(self):
        import random; random.seed(42)
        events = []
        for c in self.contacts:
            for ev in c["extracted_events"]:
                events.append({
                    "contact": c["name"], "event": ev,
                    "priority": random.randint(1, 10),
                    "date": (datetime.now() - timedelta(days=random.randint(1, 30))).isoformat(),
                })
        return sorted(events, key=lambda x: x["priority"], reverse=True)

    def _generate_stats(self):
        active = len([c for c in self.contacts if c["health_score"] >= 50])
        fading = len([c for c in self.contacts if c["health_score"] < 30])
        pending = sum(len(c["pending_threads"]) for c in self.contacts)
        return {
            "active_relationships": active,
            "fading_relationships": fading,
            "pending_threads": pending,
            "social_battery": 72,
            "total_messages": 847,
            "last_analysis": datetime.now().isoformat(),
        }


data_store = DataStore()

# ─── Draft Library ────────────────────────────────────────────
_DRAFT_LIBRARY: dict = {
    "priya": {
        "casual": "Heyy Priya! Sorry for going AWOL 😅 finally had a chance to look at the deck — honestly it's really solid. Let's talk this week?",
        "funny": "okay okay I know I'm the absolute worst for taking 8 days 😭 The deck looks great btw, genuinely impressed!",
        "sincere": "Hey Priya, I owe you an apology for the delayed response. I read through your pitch deck and think you've built something genuinely compelling. Would love to share thoughts on a call.",
    },
    "karan": {
        "casual": "Karannn!! It's been way too long bro 😅 What's going on with you these days??",
        "funny": "So apparently we haven't spoken in a month 😂 Did you fall off the earth or just get really busy?",
        "sincere": "Hey Karan, realized it's been almost a month since we last caught up. Just wanted to reach out and reconnect — how are things?",
    },
    "varun": {
        "casual": "Varun bhai!! Where have you disappeared to? 😅 Hope everything's good!",
        "funny": "The notification I never sent: Hey Varun, it's your long-lost friend checking in 😂",
        "sincere": "Hey Varun, things have been quiet between us lately. Just wanted to check in and see how you're doing.",
    },
    "arjun": {
        "casual": "Bro how's week 1 at Zomato going?? You were so hyped before 😂",
        "funny": "So… did Zomato turn out to be the dream or are you already plotting an exit? 😂",
        "sincere": "Hey Arjun! Wanted to check in — you were starting at Zomato and I've been thinking about how the first couple weeks have felt.",
    },
    "simran": {
        "casual": "Simran! Hey — heard your project launch was insane! How did it go??",
        "funny": "Launching a product and NOT telling me the tea?? That's illegal 😂",
        "sincere": "Hey Simran, I remember you mentioned the launch coming up — just wanted to check in and hear how it went for you.",
    },
    "nisha": {
        "casual": "Hey Nisha, just thinking of you. How are you doing?",
        "funny": "Okay I know this is out of nowhere but I had to check in 😭 How are things?",
        "sincere": "Hey Nisha, wanted to reach out and check in on you. Hope you're doing okay — here if you want to talk.",
    },
    "siddharth": {
        "casual": "Bro it's been forever!! How's the GATE prep going?",
        "funny": "Remember me? Your friend? The guy you used to know? 😂 What's going on??",
        "sincere": "Hey Siddharth, realized it's been a while and wanted to check in. Hope the exam prep is going well — you've got this.",
    },
    "rohan": {
        "casual": "Bro we literally said we'd hit that ramen spot WEEKS ago 😭 when are we actually doing this??",
        "funny": "The ramen spot called, it said it misses us 😂",
        "sincere": "Hey Rohan! Remembered we talked about checking out that ramen place. You free this weekend to finally make it happen?",
    },
    "dev": {
        "casual": "Dev!! Okay that meme you sent last week still has me dead 😂 What else you got?",
        "funny": "You: sends one banger meme. Me: still laughing 6 days later 😭",
        "sincere": "Hey Dev, just wanted to say I appreciate how easy it is to vibe with you. Hope you're doing well!",
    },
    "tarun": {
        "casual": "Tarun bro what's the startup update?? Still killing it?",
        "funny": "Check in on your founder friend before he pivots and changes his entire personality 😂",
        "sincere": "Hey Tarun, been thinking about the startup you were working on — hope the momentum is still strong. Would love to hear an update.",
    },
    "meera": {
        "casual": "Hey Meera!! Are you settled in Bandra now? We should explore 🙌",
        "funny": "Moving to Bandra without doing a proper housewarming?? Criminal 😂",
        "sincere": "Hey Meera, hope the move went smoothly! Still up for making plans this weekend if you are.",
    },
    "rhea": {
        "casual": "Rhea!! Still cannot believe I haven't seen you perform live yet 😭 When's the next show?",
        "funny": "I told everyone I'm coming to your next performance. So you're legally obligated to tell me when it is. 😂",
        "sincere": "Hey Rhea, wanted to reach out and say I'd genuinely love to come see you perform. Let me know when the next one is!",
    },
    "ananya": {
        "casual": "Ananya!! Birthday coming up — we HAVE to do something 🎉",
        "funny": "It's almost your birthday and I'm already plotting 👀",
        "sincere": "Hey Ananya, your birthday is coming up and I really want to make sure we celebrate properly. What are your plans?",
    },
    "ishaan": {
        "casual": "Ishaaan! How's life at Microsoft treating you? Spill everything 😂",
        "funny": "Microsoft intern by day, secretly the most interesting person at any party by night — how's it going??",
        "sincere": "Hey Ishaan, just checking in on how the internship has been. Would love to catch up and hear how it's been going.",
    },
    "kavya": {
        "casual": "Kavya!! I heard you WON the hackathon?? That's insane, I need details 🏆",
        "funny": "So when does 'hackathon winner' officially go on your LinkedIn 😂 Huge congrats!!",
        "sincere": "Hey Kavya, just heard about the hackathon win — so well deserved. I'd love to hear all about what you built.",
    },
}

_DEFAULT_DRAFT = {
    "casual": "Hey! It's been a while — wanted to check in 😊",
    "funny": "So apparently we haven't talked in forever 😂 How are you??",
    "sincere": "Hey, realized it's been a while since we spoke. Wanted to reach out and see how you're doing.",
}


# ─── API Routes ───────────────────────────────────────────────
@app.get("/")
async def root():
    return {"status": "SocialPilot API online", "version": "1.0.0", "docs": "/docs"}


@app.get("/health")
async def health_check():
    """Comprehensive health check for Docker HEALTHCHECK and load balancers."""
    t0 = time.time()
    return {
        "status": "healthy",
        "version": "1.0.0",
        "timestamp": datetime.now().isoformat(),
        "contacts_loaded": len(data_store.contacts),
        "nudges_loaded": len(data_store.nudges),
        "response_time_ms": round((time.time() - t0) * 1000, 2),
        "environment": os.getenv("ENVIRONMENT", "demo"),
    }


@app.get("/dashboard/summary")
async def dashboard_summary():
    """All dashboard KPIs in one call."""
    return {
        "stats": data_store.dashboard_stats,
        "top_nudges": data_store.nudges[:5],
        "anomalies": [
            c for c in data_store.contacts
            if any(a["severity"] == "high" for a in c.get("anomalies", []))
        ],
        "recent_activity": [
            {"contact": "Meera R.", "action": "message_received", "time": "3h ago"},
            {"contact": "Rohan M.", "action": "message_sent", "time": "5h ago"},
            {"contact": "Priya S.", "action": "ghosting_detected", "time": "8d ago"},
        ],
    }


@app.get("/analytics/summary")
async def analytics_summary():
    """Aggregated pipeline analytics for the Pipeline tab.
    Returns health distribution, sentiment breakdown, anomaly counts,
    top contacts, and weekly activity — all computed from live data."""
    contacts = data_store.contacts
    total = len(contacts)

    # Health distribution buckets
    healthy   = [c for c in contacts if c["health_score"] >= 60]
    warning   = [c for c in contacts if 30 <= c["health_score"] < 60]
    critical  = [c for c in contacts if c["health_score"] < 30]

    # Sentiment breakdown
    sentiment_counts = {"positive": 0, "stable": 0, "mixed": 0, "declining": 0}
    for c in contacts:
        trend = c.get("sentiment_trend", "stable")
        sentiment_counts[trend] = sentiment_counts.get(trend, 0) + 1

    # Anomaly counts by type
    anomaly_counts: dict = {}
    for c in contacts:
        for a in c.get("anomalies", []):
            atype = a.get("type", "unknown")
            anomaly_counts[atype] = anomaly_counts.get(atype, 0) + 1

    # Top contacts by health score (for leaderboard)
    top_contacts = sorted(contacts, key=lambda x: x["health_score"], reverse=True)[:5]

    # Weekly pipeline activity (simulated realistic distribution)
    week_labels = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    import random; rng = random.Random(42)
    weekly_activity = [
        {"day": d, "messages_ingested": rng.randint(60, 180),
         "nudges_generated": rng.randint(2, 8),
         "drafts_created": rng.randint(1, 5)}
        for d in week_labels
    ]

    return {
        "total_contacts": total,
        "health_distribution": {
            "healthy": len(healthy),
            "warning": len(warning),
            "critical": len(critical),
        },
        "avg_health_score": round(sum(c["health_score"] for c in contacts) / max(total, 1), 1),
        "avg_reciprocity": round(sum(c["reciprocity_score"] for c in contacts) / max(total, 1), 2),
        "sentiment_breakdown": sentiment_counts,
        "anomaly_counts": anomaly_counts,
        "top_contacts": [
            {"name": c["name"], "health_score": c["health_score"],
             "sentiment": c["sentiment_trend"]}
            for c in top_contacts
        ],
        "weekly_activity": weekly_activity,
        "total_nudges_generated": len(data_store.nudges),
        "pipeline_status": "operational",
        "last_update": datetime.now().isoformat(),
    }


@app.get("/contacts")
async def get_contacts():
    """All tracked contacts with health scores and metadata.
    FIXED: Expose 'days_since' as an alias for 'last_contact_days' so the
    frontend mapping (c.days_since) works correctly.
    """
    with data_store._lock:
        contacts = [
            {**c, "days_since": c.get("last_contact_days", 0)}
            for c in data_store.contacts
        ]
    return {"contacts": contacts}


@app.get("/contacts/{name}/analysis")
async def get_contact_analysis(name: str):
    """Deep analysis for a single contact."""
    contact = next((c for c in data_store.contacts if c["name"] == name), None)
    if not contact:
        raise HTTPException(status_code=404, detail=f"No contact found: {name}")
    result = dict(contact)
    result["semantic_context"] = [
        {"text": f"Recent important topics with {name}", "relevance": 0.9},
        {"text": "Key moments and events in this relationship", "relevance": 0.8},
    ]
    return result


@app.get("/nudges")
async def get_nudges(limit: int = 10):
    """Prioritised nudge queue, sorted by urgency score."""
    sorted_nudges = sorted(data_store.nudges, key=lambda x: x["priority_score"], reverse=True)
    return {"nudges": sorted_nudges[:limit], "total": len(data_store.nudges)}


@app.post("/draft")
async def generate_draft(req: DraftRequest):
    """Generate a context-aware message draft."""
    key = req.contact_name.split()[0].lower()
    drafts = _DRAFT_LIBRARY.get(key, _DEFAULT_DRAFT)
    text = drafts.get(req.style, drafts.get("casual", ""))
    return {
        "draft": text,
        "style": req.style,
        "contact": req.contact_name,
        "generated_at": datetime.now().isoformat(),
    }


@app.post("/feedback")
async def submit_feedback(req: FeedbackRequest):
    """Record feedback on a nudge to improve future prioritisation."""
    logger.info("Feedback: nudge=%s action=%s contact=%s", req.nudge_id, req.action, req.contact_name)
    return {
        "status": "feedback recorded",
        "nudge_id": req.nudge_id,
        "action": req.action,
        "processed_at": datetime.now().isoformat(),
    }


@app.get("/events")
async def get_extracted_events():
    return {"events": data_store.events}


@app.get("/social-graph")
async def get_social_graph():
    """Graph nodes + edges for the D3 force visualisation."""
    nodes = [{"id": "You", "group": 0, "r": 18}]
    edges = []
    for c in data_store.contacts:
        nodes.append({
            "id": c["name"],
            "group": 1 if c["health_score"] >= 50 else 2,
            "r": max(8, int(c["health_score"] / 8)),
            "health": c["health_score"],
        })
        edges.append({
            "source": "You", "target": c["name"],
            "value": c["health_score"], "strength": c["health_score"] / 100,
        })
    return {"nodes": nodes, "edges": edges}


@app.get("/export/csv")
async def export_contacts_csv():
    """Download all contact data as a CSV file."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["name", "health_score", "decay_rate", "last_contact_days",
                     "sentiment_trend", "reciprocity_score", "anomaly_count"])
    for c in data_store.contacts:
        writer.writerow([
            c["name"], c["health_score"], c.get("decay_rate", ""),
            c.get("last_contact_days", ""), c.get("sentiment_trend", ""),
            c.get("reciprocity_score", ""), len(c.get("anomalies", [])),
        ])
    buf.seek(0)
    fname = f"socialpilot-{datetime.now().strftime('%Y%m%d')}.csv"
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={fname}"},
    )


def _do_synthetic_ingest():
    """Background worker: reload the demo dataset."""
    try:
        data_store.reset()
    except Exception:
        logger.exception("Synthetic ingest failed")
    finally:
        data_store._ingest_running = False


@app.post("/ingest/synthetic")
async def ingest_synthetic(background_tasks: BackgroundTasks):
    """Re-load the built-in synthetic dataset in the background."""
    # FIXED: Use a threading.Lock for the check-and-set to eliminate the race
    # condition where two simultaneous requests could both pass the initial check.
    with data_store._ingest_lock:
        if data_store._ingest_running:
            return {"status": "already_running", "message": "Ingest already in progress"}
        data_store._ingest_running = True
    background_tasks.add_task(_do_synthetic_ingest)
    return {"status": "processing", "message": "Synthetic dataset reload queued"}


# ─── Entry point ──────────────────────────────────────────────
if __name__ == "__main__":
    port = int(os.getenv("PORT", 8000))
    is_dev = os.getenv("ENVIRONMENT", "development") == "development"
    logger.info("Starting SocialPilot API — port %d, reload=%s", port, is_dev)
    uvicorn.run(
        "backend_main_simple:app",
        host="0.0.0.0",
        port=port,
        reload=is_dev,
        log_level=os.getenv("LOG_LEVEL", "info").lower(),
    )
