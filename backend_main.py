"""
SocialPilot — Relationship Intelligence Backend
FastAPI + LangChain + ChromaDB + Claude AI

FIX #2: user_id query param / header on all endpoints for multi-tenancy.
FIX #5: Dynamic metric recalculation on /contacts and /dashboard/summary.
FIX #6: Smart social-graph sampling (low/mid/high health buckets).
FIX #7: Removed duplicate social_battery key in dashboard_summary.
FIX #10: VectorStore initialized in startup lifecycle hook.
"""

import asyncio
import math
from datetime import datetime
from fastapi import FastAPI, UploadFile, File, HTTPException, BackgroundTasks, Depends, Header, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from typing import Optional, List
import uvicorn

from pipeline_ingestor import ChatIngestor
from pipeline_analyzer import RelationshipAnalyzer
from pipeline_vector_store import VectorStore
from pipeline_action_engine import ActionEngine

app = FastAPI(
    title="SocialPilot API",
    description="Relationship Intelligence Automation Pipeline",
    version="2.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

ingestor = ChatIngestor()
analyzer = RelationshipAnalyzer()
_vector_store: Optional[VectorStore] = None
action_engine = ActionEngine()


@app.on_event("startup")
async def startup_event():
    global _vector_store
    _vector_store = VectorStore()


def get_vector_store() -> VectorStore:
    if _vector_store is None:
        raise HTTPException(503, "Vector store not yet initialized")
    return _vector_store


# ─────────────────────────────────────────────────────
# FIX #2: Resolve user_id from header or query param
# ─────────────────────────────────────────────────────
def get_user_id(
    x_user_id: Optional[str] = Header(None, alias="X-User-ID"),
    user_id: Optional[str] = Query(None)
) -> str:
    """
    Accept user_id from either:
    - X-User-ID header (preferred for API clients)
    - ?user_id= query param (handy for browser/demo use)
    Defaults to 'default' for single-user / demo mode.
    """
    return x_user_id or user_id or "default"


# =====================
# MODELS
# =====================
class DraftRequest(BaseModel):
    contact_name: str
    style: str
    context_summary: Optional[str] = None

class FeedbackRequest(BaseModel):
    nudge_id: str
    action: str  # accepted | dismissed | snoozed
    contact_name: Optional[str] = None


# =====================
# ROUTES
# =====================

@app.get("/")
async def root():
    return {"status": "SocialPilot API online", "version": "2.0.0"}


@app.get("/health")
async def health():
    return {"status": "healthy", "components": {"vector_store": "ok", "analyzer": "ok", "action_engine": "ok"}}


@app.post("/ingest/whatsapp")
async def ingest_whatsapp(
    file: UploadFile = File(...),
    background_tasks: BackgroundTasks = BackgroundTasks(),
    your_name: Optional[str] = None,
    vs: VectorStore = Depends(get_vector_store),
    uid: str = Depends(get_user_id)
):
    if not file.filename.endswith(".txt"):
        raise HTTPException(400, "Expected a .txt WhatsApp export file")

    raw_content = (await file.read()).decode("utf-8", errors="ignore")
    background_tasks.add_task(_full_pipeline, raw_content, "whatsapp", file.filename, vs, your_name, uid)
    return {"status": "processing", "message": f"Ingesting {file.filename} in background", "user_id": uid}


@app.post("/ingest/synthetic")
async def ingest_synthetic(
    background_tasks: BackgroundTasks = BackgroundTasks(),
    vs: VectorStore = Depends(get_vector_store),
    uid: str = Depends(get_user_id)
):
    background_tasks.add_task(_full_pipeline, None, "synthetic", "synthetic_demo", vs, None, uid)
    return {"status": "processing", "message": "Loading synthetic dataset", "user_id": uid}


async def _full_pipeline(raw_content, source_type, filename, vs: VectorStore, your_name=None, user_id="default"):
    """
    Full ingestion → analysis → storage pipeline.
    FIX #2: All storage ops scoped to user_id.
    CPU-bound steps run in thread pool (asyncio.to_thread).
    """
    messages = await asyncio.to_thread(ingestor.parse, raw_content, source_type, your_name)
    cleaned = await asyncio.to_thread(ingestor.clean_pii, messages)
    chunks = await asyncio.to_thread(ingestor.chunk_by_context, cleaned)

    await vs.upsert_chunks(chunks, filename, user_id=user_id)

    contacts = ingestor.get_contacts(cleaned)
    for contact in contacts:
        contact_msgs = [m for m in cleaned if m.contact == contact]
        contact_msgs_dict = [
            {
                "timestamp": m.timestamp,
                "sender": m.sender,
                "contact": m.contact,
                "content": m.content,
                "source": m.source,
                "message_id": m.message_id,
            }
            for m in contact_msgs
        ]
        analysis = await analyzer.analyze_contact(contact, contact_msgs_dict)
        # Store last_contact_date for FIX #5 dynamic recalculation
        if contact_msgs_dict:
            last_ts = max(m["timestamp"] for m in contact_msgs_dict)
            analysis["last_contact_date"] = last_ts.isoformat() if hasattr(last_ts, "isoformat") else str(last_ts)
        await vs.store_analysis(contact, analysis, user_id=user_id)

    all_analyses = await vs.get_all_analyses(user_id=user_id)
    await action_engine.generate_nudges(all_analyses, user_id=user_id)


@app.get("/contacts")
async def get_contacts(
    vs: VectorStore = Depends(get_vector_store),
    uid: str = Depends(get_user_id)
):
    """
    FIX #2: Scoped to user_id.
    FIX #5: Dynamically recalculate days_since and health_score before returning.
    """
    analyses = await vs.get_all_analyses(user_id=uid)
    refreshed = [VectorStore.recalculate_freshness(a) for a in analyses]
    return {
        "contacts": [
            {
                "name": a["name"],
                "health_score": a["health_score"],
                "decay_rate": a["decay_rate"],
                "days_since": a.get("days_since"),
                "sentiment_trend": a["sentiment_trend"],
                "reciprocity_score": a["reciprocity_score"],
                "pending_threads": a["pending_threads"],
                "extracted_events": a["extracted_events"],
                "anomalies": a["anomalies"],
            }
            for a in refreshed
        ]
    }


@app.get("/contacts/{name}/analysis")
async def get_contact_analysis(
    name: str,
    vs: VectorStore = Depends(get_vector_store),
    uid: str = Depends(get_user_id)
):
    analysis = await vs.get_analysis(name, user_id=uid)
    if not analysis:
        raise HTTPException(404, f"No analysis found for {name}")

    # FIX #5: Recalculate freshness before returning
    analysis = VectorStore.recalculate_freshness(analysis)

    context = await vs.semantic_search(
        query=f"important moments and events with {name}",
        contact_filter=name,
        top_k=5,
        user_id=uid
    )
    analysis["semantic_context"] = context
    return analysis


@app.get("/nudges")
async def get_nudges(
    limit: int = 10,
    uid: str = Depends(get_user_id)
):
    """FIX #2: Scoped to user_id."""
    nudges = await action_engine.get_nudges(limit, user_id=uid)
    return {"nudges": nudges, "total": len(nudges)}


@app.post("/draft")
async def generate_draft(
    req: DraftRequest,
    vs: VectorStore = Depends(get_vector_store),
    uid: str = Depends(get_user_id)
):
    """FIX #2: Context pulled per user_id."""
    context_chunks = await vs.semantic_search(
        query=f"recent important topics with {req.contact_name}",
        contact_filter=req.contact_name,
        top_k=4,
        user_id=uid
    )
    draft = await action_engine.generate_draft(
        contact_name=req.contact_name,
        style=req.style,
        context_chunks=context_chunks,
        extra_context=req.context_summary
    )
    return {"draft": draft, "style": req.style, "contact": req.contact_name}


@app.post("/feedback")
async def submit_feedback(
    req: FeedbackRequest,
    uid: str = Depends(get_user_id)
):
    """
    FIX #4: Backend supports feedback endpoint (already existed; now properly
    wired to multi-tenant action engine and persisted).
    """
    await action_engine.process_feedback(req.nudge_id, req.action, req.contact_name, user_id=uid)
    return {"status": "feedback recorded", "nudge_id": req.nudge_id}


@app.get("/dashboard/summary")
async def dashboard_summary(
    vs: VectorStore = Depends(get_vector_store),
    uid: str = Depends(get_user_id)
):
    """
    FIX #2: Scoped to user_id.
    FIX #5: Freshness recalculated before aggregation.
    FIX #7: Removed duplicate 'social_battery' key from response payload.
    """
    analyses = await vs.get_all_analyses(user_id=uid)
    # FIX #5: Recalculate freshness for every analysis before computing stats
    analyses = [VectorStore.recalculate_freshness(a) for a in analyses]

    nudges = await action_engine.get_nudges(20, user_id=uid)
    battery = action_engine.compute_social_battery(analyses)

    active = [a for a in analyses if a["health_score"] >= 50]
    fading = [a for a in analyses if a["health_score"] < 30]
    pending_threads_count = sum(len(a.get("pending_threads", [])) for a in analyses)

    # FIX #7: 'social_battery' appears only ONCE (inside stats), not duplicated at top level
    return {
        "stats": {
            "active_relationships": len(active),
            "fading_relationships": len(fading),
            "pending_threads": pending_threads_count,
            "social_battery": battery,
        },
        "top_nudges": nudges[:5],
        "anomalies": [
            a for a in analyses
            # FIXED: Use `(a.get("anomalies") or [])` instead of `a.get("anomalies", [])` so
            # that if the key exists but its value is explicitly None, we don't crash on iteration.
            if any(x["severity"] == "high" for x in (a.get("anomalies") or []))
        ],
    }


@app.get("/events")
async def get_extracted_events(
    vs: VectorStore = Depends(get_vector_store),
    uid: str = Depends(get_user_id)
):
    analyses = await vs.get_all_analyses(user_id=uid)
    all_events = []
    for a in analyses:
        for ev in a.get("extracted_events", []):
            all_events.append({**ev, "contact": a["name"]})
    all_events.sort(key=lambda e: e.get("priority", 5))
    return {"events": all_events}


@app.get("/social-graph")
async def get_social_graph(
    vs: VectorStore = Depends(get_vector_store),
    uid: str = Depends(get_user_id)
):
    """
    FIX #6: Smart 3-bucket sampling instead of naive top-50 slice.
    Samples 15 lowest + 20 median + 15 highest health contacts
    for a representative network visualization under 50 nodes.
    """
    analyses = await vs.get_all_analyses(user_id=uid)
    analyses = [VectorStore.recalculate_freshness(a) for a in analyses]

    if len(analyses) > 50:
        sorted_a = sorted(analyses, key=lambda a: a["health_score"])
        n = len(sorted_a)
        bottom_15 = sorted_a[:15]
        mid_start = max(15, n // 2 - 10)
        middle_20 = sorted_a[mid_start:mid_start + 20]
        top_15 = sorted_a[-15:]

        # Deduplicate while preserving order
        seen = set()
        sampled = []
        for a in (bottom_15 + middle_20 + top_15):
            k = a["name"]
            if k not in seen:
                seen.add(k)
                sampled.append(a)
        analyses = sampled[:50]

    nodes = [{"id": "You", "group": 0, "r": 18}]
    edges = []
    for a in analyses:
        # FIXED: Skip any contact literally named "You" to prevent duplicate node IDs
        if a["name"].strip().lower() == "you":
            continue
        nodes.append({
            "id": a["name"],
            "group": 1 if a["health_score"] >= 50 else 2,
            "r": max(8, int(a["health_score"] / 8)),
            "health": a["health_score"]
        })
        edges.append({
            "source": "You",
            "target": a["name"],
            "value": a["health_score"],
            "strength": a["health_score"] / 100
        })
    return {"nodes": nodes, "edges": edges}


if __name__ == "__main__":
    uvicorn.run("backend_main:app", host="0.0.0.0", port=8000, reload=True)
