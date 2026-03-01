"""
pipeline/vector_store.py
ChromaDB-based vector store for semantic conversation memory.

FIX #2: All insert/query operations are tagged with user_id metadata
        and filtered by user_id on retrieval to prevent data leaks.
FIX #5: semantic_search guards against IndexError on empty collections.
"""

import json
import os
import math
from datetime import datetime
from typing import List, Dict, Optional
import chromadb
from chromadb.utils import embedding_functions


CHROMA_PATH = os.getenv("CHROMA_PATH", "./chroma_db")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "all-MiniLM-L6-v2")


class VectorStore:
    """
    Dual-collection ChromaDB store:
    - `conversation_chunks`: raw conversation text for semantic retrieval
    - `analyses`: structured relationship analyses (JSON)

    FIX #2: All operations accept user_id and filter strictly by it.
    """

    def __init__(self):
        self.client = chromadb.PersistentClient(path=CHROMA_PATH)
        self.embed_fn = embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name=EMBEDDING_MODEL
        )
        self.chunks_col = self.client.get_or_create_collection(
            name="conversation_chunks",
            embedding_function=self.embed_fn,
            metadata={"hnsw:space": "cosine"}
        )
        self.analyses_col = self.client.get_or_create_collection(
            name="analyses",
            embedding_function=self.embed_fn
        )

    async def upsert_chunks(self, chunks: List[Dict], source: str, user_id: str = "default") -> None:
        """FIX #2: Tag every chunk with user_id in metadata."""
        if not chunks:
            return

        # Prefix IDs with user_id to avoid collisions across users
        ids = [f"{user_id}::{c['chunk_id']}" for c in chunks]
        docs = [c["text"] for c in chunks]
        metas = [
            {
                "user_id": user_id,
                "contact": c["contact"],
                "timestamp_start": c["timestamp_start"],
                "timestamp_end": c["timestamp_end"],
                "message_count": c["message_count"],
                "source": source
            }
            for c in chunks
        ]

        for i in range(0, len(ids), 50):
            self.chunks_col.upsert(
                ids=ids[i:i+50],
                documents=docs[i:i+50],
                metadatas=metas[i:i+50]
            )

    async def store_analysis(self, contact_name: str, analysis: Dict, user_id: str = "default") -> None:
        """FIX #2: Tag analysis with user_id; prefix doc ID."""
        summary = analysis.get("relationship_summary", "")
        doc_text = f"{contact_name}: {summary}"

        self.analyses_col.upsert(
            ids=[f"{user_id}::analysis_{contact_name}"],
            documents=[doc_text],
            metadatas=[{"user_id": user_id, "contact": contact_name, "json": json.dumps(analysis)}]
        )

    async def get_analysis(self, contact_name: str, user_id: str = "default") -> Optional[Dict]:
        """FIX #2: Retrieve analysis scoped to user_id."""
        try:
            result = self.analyses_col.get(ids=[f"{user_id}::analysis_{contact_name}"])
            if result["metadatas"]:
                return json.loads(result["metadatas"][0]["json"])
        except Exception:
            pass
        return None

    async def get_all_analyses(self, user_id: str = "default") -> List[Dict]:
        """FIX #2: Return analyses strictly filtered by user_id.
        FIXED: Per-row JSON error handling — a single corrupted row now gets skipped
        individually, instead of the entire result set being replaced with demo data.
        """
        try:
            result = self.analyses_col.get(where={"user_id": user_id})
            analyses = []
            for m in result.get("metadatas", []):
                if "json" not in m:
                    continue
                try:
                    analyses.append(json.loads(m["json"]))
                except (json.JSONDecodeError, ValueError) as e:
                    print(f"[VectorStore] Skipping corrupted analysis row: {e}")
                    continue
            return analyses if analyses else self._get_demo_analyses()
        except Exception:
            return self._get_demo_analyses()

    async def semantic_search(
        self,
        query: str,
        contact_filter: Optional[str] = None,
        top_k: int = 5,
        user_id: str = "default"
    ) -> List[Dict]:
        """
        FIX #2: Filter by user_id on every query.
        FIX #5: Guard against IndexError when results are empty.
        """
        # Build compound where filter
        if contact_filter:
            where = {"$and": [{"user_id": user_id}, {"contact": contact_filter}]}
        else:
            where = {"user_id": user_id}

        try:
            results = self.chunks_col.query(
                query_texts=[query],
                n_results=top_k,
                where=where
            )

            # FIX #5: Guard — prevents IndexError on empty collection
            if not results.get("documents") or not results["documents"][0]:
                return []

            chunks = []
            for i, doc in enumerate(results["documents"][0]):
                chunks.append({
                    "text": doc,
                    "contact": results["metadatas"][0][i].get("contact"),
                    "timestamp": results["metadatas"][0][i].get("timestamp_start"),
                    "score": 1 - results["distances"][0][i]
                })
            return chunks
        except Exception:
            return []

    # ──────────────────────────────────────────────
    # FIX #5: Dynamic metric recalculation helper
    # ──────────────────────────────────────────────
    @staticmethod
    def recalculate_freshness(analysis: Dict) -> Dict:
        """
        FIX #5: Recalculate days_since and health_score dynamically
        from last_contact_date rather than serving stale stored values.
        """
        last_date_str = analysis.get("last_contact_date")
        if not last_date_str:
            return analysis

        try:
            last_dt = datetime.fromisoformat(last_date_str)
            days_since = (datetime.now() - last_dt).days

            lam = math.log(2) / 30
            reciprocity = analysis.get("reciprocity_score", 1.0)
            health = 100 * math.exp(-lam * days_since) * (0.5 + 0.5 * reciprocity)
            health = max(0, min(100, health))

            updated = dict(analysis)
            updated["days_since"] = days_since
            updated["health_score"] = round(health, 1)
            return updated
        except Exception:
            return analysis

    def _get_demo_analyses(self) -> List[Dict]:
        """Fallback demo data when no real data is ingested yet."""
        return [
            {
                "name": "Priya S.", "health_score": 22, "decay_rate": 0.022,
                "days_since": 8, "you_count": 145, "they_count": 142,
                "frequency": 3.2, "span_days": 90, "reciprocity_score": 0.98,
                "total_messages": 287, "sentiment_trend": "declining",
                "avg_sentiment": 0.3,
                "extracted_events": [
                    {"type": "birthday", "description": "Oct 14", "priority": 1},
                    {"type": "plan", "description": "Pitch deck review request", "priority": 1}
                ],
                "anomalies": [
                    {"type": "ghosting", "severity": "high", "description": "8-day unanswered message about pitch deck"}
                ],
                "pending_threads": [
                    {"question_or_topic": "Pitch deck feedback", "days_unanswered": 8, "urgency": "urgent"}
                ],
                "relationship_summary": "Close friend with active history. Critical pending thread about pitch deck feedback. Relationship at risk.",
                "suggested_topics": ["Pitch deck thoughts", "Her startup progress", "Plans to meet"],
                "analyzed_at": datetime.now().isoformat()
            },
            {
                "name": "Arjun K.", "health_score": 38, "decay_rate": 0.018,
                "days_since": 12, "you_count": 98, "they_count": 110,
                "frequency": 2.5, "span_days": 90, "reciprocity_score": 0.89,
                "total_messages": 208, "sentiment_trend": "stable",
                "avg_sentiment": 0.6,
                "extracted_events": [
                    {"type": "new_job", "description": "Zomato PM role", "priority": 1}
                ],
                "anomalies": [
                    {"type": "frequency_drop", "severity": "medium", "description": "Conversation slowing since job start"}
                ],
                "pending_threads": [
                    {"question_or_topic": "Thoughts on Zomato offer equity", "days_unanswered": 12, "urgency": "moderate"}
                ],
                "relationship_summary": "Good friend who just started a new job. Needs a check-in. Positive relationship overall.",
                "suggested_topics": ["Week 1 at Zomato", "Team dynamics", "Imposter syndrome talk"],
                "analyzed_at": datetime.now().isoformat()
            },
            {
                "name": "Rohan M.", "health_score": 61, "decay_rate": 0.012,
                "days_since": 5, "you_count": 78, "they_count": 72,
                "frequency": 4.1, "span_days": 90, "reciprocity_score": 0.92,
                "total_messages": 150, "sentiment_trend": "stable", "avg_sentiment": 0.7,
                "extracted_events": [
                    {"type": "plan", "description": "Ramen spot on Hill Road — no date", "priority": 2},
                    {"type": "moved", "description": "Moved to Bandra", "priority": 3}
                ],
                "anomalies": [],
                "pending_threads": [],
                "relationship_summary": "Active, balanced friendship. Good overall health. Pin down the ramen plan.",
                "suggested_topics": ["Ramen spot date", "How Bandra is treating him", "Weekend plans"],
                "analyzed_at": datetime.now().isoformat()
            },
            {
                "name": "Meera R.", "health_score": 74, "decay_rate": 0.009,
                "days_since": 3, "you_count": 112, "they_count": 115,
                "frequency": 6.2, "span_days": 90, "reciprocity_score": 0.97,
                "total_messages": 227, "sentiment_trend": "improving", "avg_sentiment": 0.8,
                "extracted_events": [],
                "anomalies": [],
                "pending_threads": [
                    {"question_or_topic": "Free this weekend?", "days_unanswered": 3, "urgency": "moderate"}
                ],
                "relationship_summary": "Healthiest relationship in network. Consistently mutual, positive, frequent.",
                "suggested_topics": ["Weekend plans", "Latest life updates", "Something fun"],
                "analyzed_at": datetime.now().isoformat()
            },
            {
                "name": "Siddharth T.", "health_score": 18, "decay_rate": 0.028,
                "days_since": 21, "you_count": 45, "they_count": 30,
                "frequency": 1.2, "span_days": 90, "reciprocity_score": 0.67,
                "total_messages": 75, "sentiment_trend": "declining", "avg_sentiment": 0.1,
                "extracted_events": [
                    {"type": "exam", "description": "GATE December attempt", "priority": 2}
                ],
                "anomalies": [
                    {"type": "frequency_drop", "severity": "high", "description": "21 days since last contact"},
                    {"type": "one_sided", "severity": "medium", "description": "You initiate 60% of conversations"}
                ],
                "pending_threads": [],
                "relationship_summary": "Fading friendship. You carry more of the communication load. GATE exam stress may be a factor.",
                "suggested_topics": ["GATE prep status", "Stress check-in", "Encouraging message"],
                "analyzed_at": datetime.now().isoformat()
            },
            {
                "name": "Nisha V.", "health_score": 45, "decay_rate": 0.015,
                "days_since": 7, "you_count": 65, "they_count": 58,
                "frequency": 3.5, "span_days": 90, "reciprocity_score": 0.89,
                "total_messages": 123, "sentiment_trend": "volatile", "avg_sentiment": -0.1,
                "extracted_events": [
                    {"type": "breakup", "description": "Mentioned breakup last week", "priority": 1}
                ],
                "anomalies": [
                    {"type": "sentiment_drop", "severity": "high", "description": "Significant negative sentiment shift after breakup mention"}
                ],
                "pending_threads": [],
                "relationship_summary": "Friend going through difficult time. Recent breakup. Approach with care and empathy.",
                "suggested_topics": ["How she's coping", "Offer to hang out", "Distraction suggestions"],
                "analyzed_at": datetime.now().isoformat()
            }
        ]
