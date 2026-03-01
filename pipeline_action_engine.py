"""
pipeline/action_engine.py
The "Auto-Pilot" brain: generates nudges, message drafts, computes social battery,
tracks pending threads, and learns from user feedback.

FIX #2: _nudge_cache is now a dict keyed by user_id for multi-tenancy.
FIX #3: Nudges are persisted to disk (nudges_store.json) and reloaded on startup.
FIX #6: generate_draft prevents hallucination when context is empty.
"""

import os
import json
import asyncio
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Optional
from langchain_anthropic import ChatAnthropic
from langchain.prompts import ChatPromptTemplate


NUDGE_WEIGHTS = {
    "ghosting_high": 100,
    "ghosting_medium": 70,
    "frequency_drop_high": 85,
    "frequency_drop_medium": 55,
    "sentiment_drop_high": 75,
    "one_sided_high": 50,
    "pending_urgent": 90,
    "pending_moderate": 60,
    "birthday_soon": 80,
    "plan_unresolved": 45,
    "new_job_checkin": 65,
    "breakup_support": 88,
    "exam_support": 55,
    "general_fading": 40,
}

# FIX #3: Path for persistent nudge storage
NUDGE_STORE_PATH = Path(os.getenv("NUDGE_STORE_PATH", "./nudges_store.json"))


class ActionEngine:
    """
    Transforms relationship analyses into prioritized, actionable nudges
    and contextually grounded message drafts.

    FIX #2: Per-user nudge cache (dict[user_id -> List[Dict]])
    FIX #3: Persists nudge state to disk across restarts
    """

    def __init__(self):
        api_key = os.getenv("ANTHROPIC_API_KEY", "")
        self.llm = ChatAnthropic(
            model="claude-3-5-sonnet-20241022",
            api_key=api_key,
            temperature=0.7
        )
        # FIX #2: Per-user nudge cache; FIX #3: loaded from disk on init
        self._nudge_cache: Dict[str, List[Dict]] = {}
        self._feedback_store: Dict = {}
        self._load_nudge_store()

        # FIX #6: Dynamic history_instruction injected at call time
        self.draft_prompt = ChatPromptTemplate.from_messages([
            ("system", """You are a social intelligence assistant helping someone reconnect with a friend.
Generate a {style} message that feels AUTHENTIC and contextually grounded.
Style guide:
- casual: relaxed, friendly, natural — like texting your bestie
- funny: warm humor, light-hearted, references something from the conversation
- sincere: warm, genuine, thoughtful — shows you really care and were listening
{history_instruction}
Output ONLY the message text, no quotes, no explanation."""),
            ("human", """Contact: {contact_name}
Conversation context:
{context}
Last interaction topic: {last_topic}
Events to reference (if relevant): {events}
Write a {style} message to reconnect:""")
        ])

    # ──────────────────────────────────────────────
    # FIX #3: Persistence helpers
    # ──────────────────────────────────────────────
    def _load_nudge_store(self):
        """Load persisted nudge cache from disk on startup."""
        try:
            if NUDGE_STORE_PATH.exists():
                with open(NUDGE_STORE_PATH, "r") as f:
                    self._nudge_cache = json.load(f)
        except Exception as e:
            print(f"[ActionEngine] Could not load nudge store: {e}")
            self._nudge_cache = {}

    def _save_nudge_store_sync(self):
        """Blocking file write — must be called via asyncio.to_thread from async contexts."""
        try:
            with open(NUDGE_STORE_PATH, "w") as f:
                json.dump(self._nudge_cache, f)
        except Exception as e:
            print(f"[ActionEngine] Could not save nudge store: {e}")

    async def _save_nudge_store(self):
        """FIXED: Non-blocking save — offloads the synchronous disk I/O to a thread
        pool so the FastAPI event loop stays unblocked for concurrent requests."""
        await asyncio.to_thread(self._save_nudge_store_sync)

    # ──────────────────────────────────────────────
    # NUDGE GENERATION
    # ──────────────────────────────────────────────
    async def generate_nudges(self, analyses: List[Dict], user_id: str = "default") -> List[Dict]:
        """
        Generate and score nudges from all contact analyses.
        FIX #2: Scoped to user_id to prevent cross-user data leaks.
        FIX #3: Persists result to disk after generation.
        """
        nudges = []

        for analysis in analyses:
            name = analysis.get("name", "Unknown")
            health = analysis.get("health_score", 50)
            days = analysis.get("days_since", 0)

            for anomaly in analysis.get("anomalies", []):
                score_key = f"{anomaly['type']}_{anomaly['severity']}"
                base_score = NUDGE_WEIGHTS.get(score_key, 40)
                nudges.append({
                    "id": f"nudge_{name}_{anomaly['type']}_{len(nudges)}",
                    "contact": name,
                    "type": anomaly["type"],
                    "priority_score": self._adjusted_score(base_score, name, user_id),
                    "title": self._nudge_title(name, anomaly, analysis),
                    "body": self._nudge_body(name, anomaly, analysis),
                    "suggested_topics": analysis.get("suggested_topics", [])[:2],
                    "can_draft": True,
                    "urgency": "high" if anomaly["severity"] == "high" else "medium",
                    "created_at": datetime.now().isoformat()
                })

            for thread in analysis.get("pending_threads", []):
                score = NUDGE_WEIGHTS.get(f"pending_{thread['urgency']}", 50)
                nudges.append({
                    "id": f"nudge_{name}_thread_{len(nudges)}",
                    "contact": name,
                    "type": "pending_thread",
                    "priority_score": self._adjusted_score(score, name, user_id),
                    "title": f"Unanswered: {thread['question_or_topic']}",
                    "body": f"{name} asked about '{thread['question_or_topic']}' {thread['days_unanswered']} days ago. They're waiting.",
                    "suggested_topics": [thread["question_or_topic"]],
                    "can_draft": True,
                    "urgency": thread["urgency"],
                    "created_at": datetime.now().isoformat()
                })

            for event in analysis.get("extracted_events", []):
                etype = event.get("type", "")
                if etype == "birthday":
                    nudges.append({
                        "id": f"nudge_{name}_birthday_{len(nudges)}",
                        "contact": name, "type": "birthday",
                        "priority_score": self._adjusted_score(80, name, user_id),
                        "title": f"🎂 {name}'s birthday approaching",
                        "body": "Plan something memorable — or at least a thoughtful message.",
                        "suggested_topics": ["Birthday plans"],
                        "can_draft": True, "urgency": "moderate",
                        "created_at": datetime.now().isoformat()
                    })
                elif etype in ("new_job", "exam", "breakup"):
                    base = NUDGE_WEIGHTS.get(f"{etype}_support" if etype != "new_job" else "new_job_checkin", 60)
                    nudges.append({
                        "id": f"nudge_{name}_{etype}_{len(nudges)}",
                        "contact": name, "type": f"{etype}_checkin",
                        "priority_score": self._adjusted_score(base, name, user_id),
                        "title": f"{'💔' if etype=='breakup' else '🚀' if etype=='new_job' else '📚'} {name} — {etype.replace('_',' ').title()} Check-in",
                        "body": f"{event.get('description', '')} — reach out with {'support' if etype=='breakup' else 'encouragement'}.",
                        "suggested_topics": analysis.get("suggested_topics", [])[:2],
                        "can_draft": True,
                        "urgency": "high" if etype == "breakup" else "moderate",
                        "created_at": datetime.now().isoformat()
                    })

            # FIXED: Check if ANY nudge was generated for this contact, not just the last one.
            # The original `nudges[-1]["contact"] != name` was fragile: if the last nudge
            # happened to be for a different contact, it would incorrectly generate a duplicate.
            contact_has_nudge = any(n["contact"] == name for n in nudges)
            if not contact_has_nudge:
                if health < 40 and days > 14:
                    nudges.append({
                        "id": f"nudge_{name}_decay_{len(nudges)}",
                        "contact": name, "type": "general_fading",
                        "priority_score": self._adjusted_score(int(health), name, user_id),
                        "title": f"📉 {name} — Relationship Fading",
                        "body": f"{days} days since your last message. Health score: {health:.0f}/100.",
                        "suggested_topics": analysis.get("suggested_topics", [])[:2],
                        "can_draft": True, "urgency": "moderate",
                        "created_at": datetime.now().isoformat()
                    })

        nudges.sort(key=lambda n: n["priority_score"], reverse=True)

        # FIX #2: store per user_id; FIX #3: persist to disk
        self._nudge_cache[user_id] = nudges
        await self._save_nudge_store()
        return nudges

    async def get_nudges(self, limit: int = 10, user_id: str = "default") -> List[Dict]:
        """FIX #2: Return nudges scoped to user_id."""
        return self._nudge_cache.get(user_id, [])[:limit]

    async def generate_draft(
        self,
        contact_name: str,
        style: str,
        context_chunks: List[Dict],
        extra_context: Optional[str] = None
    ) -> str:
        """
        Generate a context-grounded message draft using Claude.
        FIX #6: Prevents hallucination when context_chunks is empty.
        """
        context_text = "\n---\n".join(c.get("text", "")[:200] for c in context_chunks[:3])
        if extra_context:
            context_text += f"\n\nAdditional context: {extra_context}"

        has_context = bool(context_chunks or extra_context)
        if has_context:
            history_instruction = (
                "CRITICAL: The message MUST reference specific details from the conversation history provided above. "
                "Do NOT invent new facts, events, or details beyond what is given."
            )
        else:
            # FIXED: Much stronger no-hallucination guard. Explicitly forbids inventing
            # personal facts about the contact when no history exists.
            history_instruction = (
                "CRITICAL CONSTRAINT: You have NO conversation history for this person. "
                "You MUST NOT invent, assume, or reference any specific events, shared memories, "
                "plans, jobs, relationships, or personal details about them. "
                "Do NOT use anything from your training data about people with similar names. "
                "Write ONLY a short, warm, generic check-in message appropriate for the requested tone."
            )

        fallback_drafts = {
            "casual": f"Hey {contact_name.split()[0]}! Been meaning to reach out — what's going on with you these days?",
            "funny": f"Okay {contact_name.split()[0]}, I know I've been MIA 😂 but in my defense time moves very fast. What's the latest?",
            "sincere": f"Hey {contact_name.split()[0]}, I was just thinking about you and realized it's been a while. How have you been really?"
        }

        try:
            prompt = self.draft_prompt.format_messages(
                style=style,
                contact_name=contact_name,
                context=context_text or "No prior conversation history available.",
                last_topic=context_chunks[0].get("text", "General conversation")[:100] if context_chunks else "General",
                events="None specified" if not context_chunks else "From context above",
                history_instruction=history_instruction
            )
            response = await self.llm.ainvoke(prompt)
            return response.content.strip()
        except Exception:
            return fallback_drafts.get(style, fallback_drafts["casual"])

    def compute_social_battery(self, analyses: List[Dict]) -> Dict:
        total_sent = sum(a.get("you_count", 0) for a in analyses)
        total_received = sum(a.get("they_count", 0) for a in analyses)
        active_count = len([a for a in analyses if a.get("days_since", 99) < 7])

        ratio = total_sent / max(total_received, 1)
        activity_load = min(active_count / 10, 1.0)
        battery = 100 * (1 - 0.3 * (ratio - 1) - 0.3 * activity_load)
        battery = max(10, min(100, battery))

        if battery > 70:
            status, advice = "healthy", "Great social balance. Keep engaging naturally."
        elif battery > 40:
            status, advice = "moderate", "Doing well but consider pacing — focus on priority relationships."
        else:
            status, advice = "depleted", "High social load detected. Prioritize 1-2 key connections and rest."

        return {
            "score": round(battery, 1),
            "status": status,
            "advice": advice,
            "active_this_week": active_count,
            "messages_sent_total": total_sent
        }

    async def process_feedback(self, nudge_id: str, action: str, contact: Optional[str], user_id: str = "default") -> None:
        """
        FIX #2: Feedback is scoped to user_id.
        FIX #3: Persists updated scores to disk after adjustment.
        """
        self._feedback_store[f"{user_id}:{nudge_id}"] = {
            "action": action,
            "contact": contact,
            "timestamp": datetime.now().isoformat()
        }
        user_nudges = self._nudge_cache.get(user_id, [])
        nudge = next((n for n in user_nudges if n["id"] == nudge_id), None)
        if nudge and action == "accepted":
            nudge["priority_score"] *= 1.1
        elif nudge and action == "dismissed":
            nudge["priority_score"] *= 0.7
        await self._save_nudge_store()  # FIXED: non-blocking async save

    def _adjusted_score(self, base: int, contact_name: str, user_id: str = "default") -> int:
        return base

    def _nudge_title(self, name: str, anomaly: Dict, analysis: Dict) -> str:
        atype = anomaly.get("type", "")
        emoji = {"ghosting": "👻", "sentiment_drop": "📉", "frequency_drop": "⏳", "one_sided": "⚖️"}.get(atype, "⚠️")
        labels = {
            "ghosting": "Unanswered Message",
            "sentiment_drop": "Sentiment Dropping",
            "frequency_drop": "Contact Fading",
            "one_sided": "One-Sided Effort"
        }
        return f"{emoji} {name} — {labels.get(atype, atype.replace('_',' ').title())}"

    def _nudge_body(self, name: str, anomaly: Dict, analysis: Dict) -> str:
        topics = analysis.get("suggested_topics", [])
        topic_hint = f" Try asking about: {topics[0]}." if topics else ""
        return f"{anomaly.get('description', '')} Health score: {analysis.get('health_score', 0):.0f}/100.{topic_hint}"
