"""
pipeline/analyzer.py
Core intelligence engine: relationship health scoring, sentiment analysis,
entity/event extraction, anomaly detection, and reciprocity scoring.
Uses LangChain + Claude API.
"""
# FIXED: Added re for robust sentiment tokenisation

import os
import re
import json
import math
from datetime import datetime, timedelta
from typing import List, Dict, Optional
from langchain_anthropic import ChatAnthropic
from langchain.prompts import ChatPromptTemplate
from pydantic import BaseModel, Field


# ===========================
# PYDANTIC SCHEMAS
# ===========================

class ExtractedEvent(BaseModel):
    type: str = Field(description="birthday|new_job|moved|breakup|exam|plan|inside_joke|health|other")
    description: str
    date_mentioned: Optional[str] = None
    priority: int = Field(ge=1, le=5, description="1=highest priority")

class Anomaly(BaseModel):
    type: str = Field(description="ghosting|sentiment_drop|frequency_drop|one_sided")
    severity: str = Field(description="high|medium|low")
    description: str

class PendingThread(BaseModel):
    question_or_topic: str
    days_unanswered: int
    urgency: str = Field(description="urgent|moderate|passive")

class ContactAnalysisResult(BaseModel):
    health_score: float = Field(ge=0, le=100)
    decay_rate: float = Field(description="0.0=no decay, 1.0=complete fade, per week")
    sentiment_trend: str = Field(description="improving|stable|declining|volatile")
    avg_sentiment: float = Field(ge=-1, le=1)
    reciprocity_score: float = Field(ge=0, le=1, description="1.0=perfectly balanced")
    extracted_events: List[ExtractedEvent]
    anomalies: List[Anomaly]
    pending_threads: List[PendingThread]
    relationship_summary: str
    suggested_topics: List[str]


# ===========================
# ANALYZER
# ===========================

class RelationshipAnalyzer:
    """
    AI-powered relationship health analysis using Claude + LangChain.
    Computes quantitative scores and extracts structured insights.
    """

    def __init__(self):
        api_key = os.getenv("ANTHROPIC_API_KEY", "")
        self.llm = ChatAnthropic(
            model="claude-3-5-sonnet-20241022",
            api_key=api_key,
            temperature=0.3
        )
        # FIX #3: Use structured output — removes PydanticOutputParser entirely.
        # Claude will use native Tool Calling, guaranteeing a parseable Pydantic object.
        self.structured_llm = self.llm.with_structured_output(ContactAnalysisResult)

        # FIX #3: Removed {format_instructions} from the prompt template.
        self.analysis_prompt = ChatPromptTemplate.from_messages([
            ("system", """You are an expert relationship intelligence analyst.
Analyze the provided conversation history and return a structured analysis.
Be precise with scores. Extract ALL mentioned events, plans, questions."""),
            ("human", """Analyze this conversation with {contact_name}:

MESSAGES (sampled across full timeline for trend accuracy):
{conversation_text}

COMPUTED METRICS:
- Days since last contact: {days_since}
- Message frequency (msgs/week): {frequency}
- You sent: {you_count} messages, They sent: {they_count} messages
- Conversation span: {span_days} days

Return your full analysis.""")
        ])

    async def analyze_contact(self, contact_name: str, messages: List[Dict]) -> Dict:
        """
        Full analysis pipeline for a single contact.
        Combines rule-based scoring with LLM-powered insight extraction.
        """
        if not messages:
            return self._empty_analysis(contact_name)

        # 1. Rule-based metrics (fast, deterministic)
        rule_metrics = self._compute_rule_metrics(messages)

        # 2. LLM-powered deep analysis
        try:
            llm_result = await self._run_llm_analysis(contact_name, messages, rule_metrics)
        except Exception as e:
            print(f"LLM analysis failed for {contact_name}: {e}")
            llm_result = self._fallback_analysis(rule_metrics)

        # 3. Merge
        return {
            "name": contact_name,
            **rule_metrics,
            **llm_result,
            "analyzed_at": datetime.now().isoformat()
        }

    def _compute_rule_metrics(self, messages: List[Dict]) -> Dict:
        """Fast, deterministic scoring — runs without LLM."""
        now = datetime.now()
        timestamps = []
        you_count = 0
        they_count = 0

        for m in messages:
            ts = datetime.fromisoformat(m["timestamp"].isoformat() if hasattr(m["timestamp"], "isoformat") else m["timestamp"])
            timestamps.append(ts)
            if m["sender"] == "You":
                you_count += 1
            else:
                they_count += 1

        if not timestamps:
            return {}

        last_ts = max(timestamps)
        days_since = (now - last_ts).days
        span_days = max(1, (now - min(timestamps)).days)
        total_msgs = you_count + they_count
        frequency = (total_msgs / span_days) * 7  # per week

        # Reciprocity: 0 = all one-sided, 1 = perfectly balanced
        total = you_count + they_count
        reciprocity = 1 - abs(you_count - they_count) / max(total, 1)

        # Health = 100 * e^(-lambda * days_since)
        # lambda calibrated so 30 days = 50% health
        lam = math.log(2) / 30
        health = 100 * math.exp(-lam * days_since)
        health *= (0.5 + 0.5 * reciprocity)
        health = max(0, min(100, health))

        decay_rate = 1 - math.exp(-lam * 7)

        return {
            "days_since": days_since,
            "you_count": you_count,
            "they_count": they_count,
            "frequency": round(frequency, 2),
            "span_days": span_days,
            "health_score": round(health, 1),
            "decay_rate": round(decay_rate, 4),
            "reciprocity_score": round(reciprocity, 2),
            "total_messages": total_msgs,
        }

    async def _run_llm_analysis(self, contact_name: str, messages: List[Dict], rule_metrics: Dict) -> Dict:
        """
        LangChain call to Claude for deep semantic analysis.

        FIX #2: Instead of blindly taking the last 40 messages (which may all be from
        yesterday, giving no historical baseline), we now SAMPLE the timeline:
        - First 10 messages  (early relationship context)
        - Middle 10 messages (midpoint sentiment baseline)
        - Last 20 messages   (recent context)
        This gives Claude a true 90-day view while staying within the context budget.

        FIX #3: Use self.structured_llm.ainvoke() with native Tool Calling.
        No more PydanticOutputParser / regex fragility.
        """
        # FIXED: Sort by actual datetime objects so ordering is always chronologically correct,
        # regardless of whether the timestamp is already a datetime or an ISO string.
        def _sort_key(m):
            ts = m["timestamp"]
            if isinstance(ts, datetime):
                return ts
            try:
                return datetime.fromisoformat(ts)
            except Exception:
                return datetime.min

        sorted_msgs = sorted(messages, key=_sort_key)

        total = len(sorted_msgs)
        if total <= 40:
            sampled = sorted_msgs
        else:
            first_10 = sorted_msgs[:10]
            mid_start = total // 2 - 5
            middle_10 = sorted_msgs[mid_start:mid_start + 10]
            last_20 = sorted_msgs[-20:]
            # Deduplicate while preserving chronological order
            seen_ids = set()
            sampled = []
            for m in (first_10 + middle_10 + last_20):
                mid = m.get("message_id") or id(m)
                if mid not in seen_ids:
                    seen_ids.add(mid)
                    sampled.append(m)
            sampled.sort(key=_sort_key)

        conv_text = "\n".join(
            f"[{m['timestamp'] if isinstance(m['timestamp'], str) else m['timestamp'].strftime('%Y-%m-%d %H:%M')}] "
            f"{m['sender']}: {m['content']}"
            for m in sampled
        )

        prompt = self.analysis_prompt.format_messages(
            contact_name=contact_name,
            conversation_text=conv_text,
            days_since=rule_metrics.get("days_since", 0),
            frequency=rule_metrics.get("frequency", 0),
            you_count=rule_metrics.get("you_count", 0),
            they_count=rule_metrics.get("they_count", 0),
            span_days=rule_metrics.get("span_days", 0),
        )

        # FIX #3: Direct structured output — no string parsing required
        result: ContactAnalysisResult = await self.structured_llm.ainvoke(prompt)

        # FIXED: Use .model_dump() — .dict() is deprecated in Pydantic v2
        return {
            "health_score": result.health_score,
            "sentiment_trend": result.sentiment_trend,
            "avg_sentiment": result.avg_sentiment,
            "extracted_events": [e.model_dump() for e in result.extracted_events],
            "anomalies": [a.model_dump() for a in result.anomalies],
            "pending_threads": [p.model_dump() for p in result.pending_threads],
            "relationship_summary": result.relationship_summary,
            "suggested_topics": result.suggested_topics,
        }

    def _fallback_analysis(self, rule_metrics: Dict) -> Dict:
        """Used when LLM fails — returns rule-based defaults."""
        health = rule_metrics.get("health_score", 50)
        days = rule_metrics.get("days_since", 0)

        anomalies = []
        if days > 14:
            anomalies.append({"type": "frequency_drop", "severity": "high", "description": f"No contact in {days} days"})
        if rule_metrics.get("reciprocity_score", 1) < 0.3:
            anomalies.append({"type": "one_sided", "severity": "medium", "description": "Significantly one-sided communication"})

        return {
            "sentiment_trend": "stable",
            "avg_sentiment": 0.2,
            "extracted_events": [],
            "anomalies": anomalies,
            "pending_threads": [],
            "relationship_summary": f"Relationship requires {days} days of re-engagement.",
            "suggested_topics": ["Check in", "Share update", "Ask how things are"],
        }

    def _empty_analysis(self, contact_name: str) -> Dict:
        return {
            "name": contact_name,
            "health_score": 0,
            "decay_rate": 0,
            "days_since": 999,
            "you_count": 0,
            "they_count": 0,
            "frequency": 0,
            "span_days": 0,
            "reciprocity_score": 0,
            "total_messages": 0,
            "sentiment_trend": "unknown",
            "avg_sentiment": 0,
            "extracted_events": [],
            "anomalies": [],
            "pending_threads": [],
            "relationship_summary": "No data available.",
            "suggested_topics": [],
            "analyzed_at": datetime.now().isoformat()
        }


# ===========================
# SENTIMENT SCORER (Lightweight)
# ===========================

POSITIVE_WORDS = {"haha","lol","love","great","amazing","yes","yay","woah","awesome","happy","thanks","excited","yes!","🎉","😂","❤️","🔥"}
NEGATIVE_WORDS = {"sad","tired","rough","worst","bad","ugh","stressed","worried","cry","miss","sorry","late","ignore","ghost","forgot","hate"}

def simple_sentiment(text: str) -> float:
    """Fast rule-based sentiment: -1 to +1
    FIXED: tokenise with regex so punctuation like 'haha,' and
    emoji clusters attached to words are handled correctly.
    """
    # Match sequences of word chars AND standalone emoji codepoints
    tokens = re.findall(r"[\w\u0080-\uffff]+", text.lower())
    words = set(tokens)
    pos = len(words & POSITIVE_WORDS)
    neg = len(words & NEGATIVE_WORDS)
    total = pos + neg
    if total == 0:
        return 0.0
    return (pos - neg) / total
