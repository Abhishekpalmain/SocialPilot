"""
pipeline/ingestor.py
Handles multi-source chat ingestion: WhatsApp, Discord, synthetic.
Cleans PII, normalizes timestamps, chunks by semantic context.
"""

import re
import json
import random
from datetime import datetime, timedelta
from typing import List, Dict, Optional
from dataclasses import dataclass, asdict
from langchain.text_splitter import RecursiveCharacterTextSplitter


@dataclass
class Message:
    timestamp: datetime
    sender: str
    contact: str
    content: str
    source: str
    message_id: str


PHONE_RE = re.compile(r'\+?\d[\d\s\-\(\)]{7,}\d')
EMAIL_RE = re.compile(r'[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+')

# FIX #4: Highly permissive WhatsApp regex.
# Handles: optional brackets (iOS), 2/4 digit years, / or - separators,
# optional seconds, optional AM/PM, 12h and 24h time.
WA_RE = re.compile(
    r'^\[?'                                              # optional opening bracket (iOS)
    r'(\d{1,2}[\/\-]\d{1,2}[\/\-]\d{2,4})'             # date group
    r',\s'                                               # comma separator
    r'(\d{1,2}:\d{2}(?::\d{2})?(?:\s?[AaPp][Mm])?)'    # time group (optional seconds + AM/PM)
    r'\]?'                                               # optional closing bracket (iOS)
    r'\s[-\u2013]\s'                                     # dash separator (hyphen or en-dash)
    r'([^:]+):\s'                                        # sender name
    r'(.+)$'                                             # message content
)

# FIX #9: Known "self" identifiers — treat these as "You" (the user)
SELF_IDENTIFIERS = {"you", "me", "i", "myself"}

# FIX #1: Text splitter to prevent ChromaDB silent truncation
_text_splitter = RecursiveCharacterTextSplitter(
    chunk_size=1000,
    chunk_overlap=100,
    length_function=len,
)


class ChatIngestor:
    """
    Parses, cleans, and chunks chat exports for pipeline processing.
    """

    def parse(self, raw_content: Optional[str], source_type: str, your_name: Optional[str] = None) -> List[Message]:
        if source_type == "synthetic":
            return self._generate_synthetic_dataset()
        elif source_type == "whatsapp":
            return self._parse_whatsapp(raw_content, your_name=your_name)
        elif source_type == "discord":
            return self._parse_discord(raw_content)
        else:
            raise ValueError(f"Unknown source type: {source_type}")

    def _parse_whatsapp(self, raw: str, your_name: Optional[str] = None) -> List[Message]:
        """
        FIX #4: Robust multi-format WhatsApp parser.
        FIX #9: Accepts explicit your_name; falls back to SELF_IDENTIFIERS.
                Never blindly trusts the first sender as "You".
        """
        messages = []
        lines = raw.strip().splitlines()
        you = your_name  # explicit parameter takes precedence

        # FIX #4: Multiple datetime format strings to try in order
        DATE_FORMATS = [
            "%m/%d/%y %H:%M",
            "%m/%d/%Y %H:%M",
            "%d/%m/%y %H:%M",
            "%d/%m/%Y %H:%M",
            "%m/%d/%y %I:%M %p",
            "%m/%d/%Y %I:%M %p",
            "%d/%m/%y %I:%M %p",
            "%d/%m/%Y %I:%M %p",
            "%m-%d-%y %H:%M",
            "%m-%d-%Y %H:%M",
            "%d-%m-%y %H:%M",
            "%d-%m-%Y %H:%M",
            "%m/%d/%y %H:%M:%S",
            "%m/%d/%Y %H:%M:%S",
            "%d/%m/%y %H:%M:%S",
            "%d/%m/%Y %H:%M:%S",
            "%d/%m/%y %I:%M:%S %p",
            "%d/%m/%Y %I:%M:%S %p",
        ]

        for i, line in enumerate(lines):
            m = WA_RE.match(line.strip())
            if not m:
                continue
            date_str, time_str, sender, content = m.groups()
            sender = sender.strip()

            # Parse timestamp — try all formats.
            # FIXED: If ALL formats fail, SKIP this message rather than assigning
            # datetime.now(). Assigning the current time would corrupt the historical
            # timeline by placing all malformed messages at the present moment.
            timestamp = None
            combined = f"{date_str} {time_str.strip()}"
            for fmt in DATE_FORMATS:
                try:
                    timestamp = datetime.strptime(combined, fmt)
                    break
                except ValueError:
                    continue
            if timestamp is None:
                # Skip this line — don't corrupt the timeline with a fake timestamp
                continue

            # FIX #9: Determine "you" by explicit name or self-identifier keywords.
            # Do NOT fall back to "first sender ever" — that was the original bug.
            if you is None and sender.lower() in SELF_IDENTIFIERS:
                you = sender

            is_you = (you is not None and sender == you) or (sender.lower() in SELF_IDENTIFIERS)
            contact = "You" if is_you else sender

            messages.append(Message(
                timestamp=timestamp,
                sender=sender,
                contact=contact,
                content=content,
                source="whatsapp",
                message_id=f"wa_{i}"
            ))

        return messages

    def _parse_discord(self, raw: str) -> List[Message]:
        """Basic Discord JSON log parser."""
        try:
            data = json.loads(raw)
            return [
                Message(
                    timestamp=datetime.fromisoformat(msg["timestamp"]),
                    sender=msg["author"]["name"],
                    contact=msg["author"]["name"],
                    content=msg["content"],
                    source="discord",
                    message_id=msg["id"]
                )
                for msg in data.get("messages", [])
                if msg.get("content")
            ]
        except Exception:
            return []

    def _generate_synthetic_dataset(self) -> List[Message]:
        """
        Generates a realistic synthetic dataset of 6 relationships
        spanning 90 days with realistic decay patterns.
        """
        contacts_data = [
            {"name": "Priya S.",     "decay": "fading",  "sentiment": "dropping", "days_since": 8 },
            {"name": "Arjun K.",     "decay": "slowing", "sentiment": "positive", "days_since": 12},
            {"name": "Rohan M.",     "decay": "stable",  "sentiment": "positive", "days_since": 5 },
            {"name": "Meera R.",     "decay": "active",  "sentiment": "positive", "days_since": 3 },
            {"name": "Siddharth T.","decay": "fading",  "sentiment": "neutral",  "days_since": 21},
            {"name": "Nisha V.",     "decay": "slowing", "sentiment": "mixed",    "days_since": 7 },
        ]

        messages = []
        base_date = datetime.now() - timedelta(days=90)
        msg_id = 0

        sample_templates = {
            "active": [
                "hey what's up!", "did you see that?", "omg same lol",
                "we should do that this weekend", "you free tmrw?", "hahaha yes exactly",
                "okay so I was thinking…", "that makes so much sense", "I miss hanging out 😭",
            ],
            "slowing": [
                "oh yeah totally forgot to reply sorry",
                "been super busy with work", "we should catch up soon though",
                "how's everything on your end?", "long time no talk!",
            ],
            "fading": [
                "hey", "yo", "you alive?", "miss you", "we never talk anymore lol",
                "it's been a while…", "how are you?",
            ]
        }

        pivotal = {
            "Priya S.":     [("Hey did you get a chance to look at the pitch deck? Would love your thoughts before Friday", 8)],
            "Arjun K.":     [("I'm terrified and excited about the Zomato PM role honestly. Imposter syndrome is REAL", 14),
                             ("What do you think about the Zomato offer? base is great but the equity is sus", 12)],
            "Rohan M.":     [("We should hit that ramen spot on Hill Road sometime", 23),
                             ("I moved to Bandra btw! so much closer now", 30)],
            "Nisha V.":     [("Things have been rough. we broke up last week", 7)],
            "Siddharth T.": [("GATE December attempt, nervous as hell", 10)],
        }

        for cd in contacts_data:
            name = cd["name"]
            pattern = cd["decay"]

            freq = {"active": 3, "slowing": 8, "fading": 18, "stable": 5}[pattern]
            current = base_date

            while current < datetime.now() - timedelta(days=cd["days_since"]):
                content = random.choice(sample_templates.get(pattern, sample_templates["active"]))
                messages.append(Message(
                    timestamp=current, sender="You", contact=name,
                    content=content, source="synthetic", message_id=f"syn_{msg_id}"
                ))
                msg_id += 1

                current += timedelta(hours=random.randint(1, 24))
                reply = random.choice(sample_templates.get(pattern, sample_templates["active"]))
                messages.append(Message(
                    timestamp=current, sender=name, contact=name,
                    content=reply, source="synthetic", message_id=f"syn_{msg_id}"
                ))
                msg_id += 1
                current += timedelta(days=freq + random.randint(-2, 4))

            for text, days_ago in pivotal.get(name, []):
                ts = datetime.now() - timedelta(days=days_ago)
                messages.append(Message(
                    timestamp=ts, sender=name, contact=name,
                    content=text, source="synthetic", message_id=f"pivot_{msg_id}"
                ))
                msg_id += 1

        messages.sort(key=lambda m: m.timestamp)
        return messages

    def clean_pii(self, messages: List[Message]) -> List[Message]:
        """Strip phone numbers, emails; preserve relative meaning."""
        cleaned = []
        for msg in messages:
            content = PHONE_RE.sub("[PHONE]", msg.content)
            content = EMAIL_RE.sub("[EMAIL]", content)
            cleaned.append(Message(
                timestamp=msg.timestamp,
                sender=msg.sender,
                contact=msg.contact,
                content=content,
                source=msg.source,
                message_id=msg.message_id
            ))
        return cleaned

    def chunk_by_context(self, messages: List[Message], gap_hours: int = 4) -> List[Dict]:
        """
        Groups messages into conversation sessions (chunks) based on time gaps.
        FIX #1: Each session is further sub-split with RecursiveCharacterTextSplitter
        to prevent ChromaDB silent truncation on long conversations.
        """
        if not messages:
            return []

        all_chunks = []
        current_chunk = [messages[0]]

        for msg in messages[1:]:
            gap = (msg.timestamp - current_chunk[-1].timestamp).total_seconds() / 3600
            if gap > gap_hours:
                all_chunks.extend(self._make_chunks(current_chunk))
                current_chunk = [msg]
            else:
                current_chunk.append(msg)

        if current_chunk:
            all_chunks.extend(self._make_chunks(current_chunk))

        return all_chunks

    def _make_chunks(self, messages: List[Message]) -> List[Dict]:
        """
        FIX #1: Split a conversation session into sub-chunks of <=1000 chars
        to stay within the all-MiniLM-L6-v2 embedding model's ~256 token limit.
        Returns multiple dicts if the session text is long.
        """
        contact = messages[0].contact
        full_text = "\n".join(f"{m.sender}: {m.content}" for m in messages)
        ts_start = messages[0].timestamp.isoformat()
        ts_end = messages[-1].timestamp.isoformat()
        base_id = f"chunk_{messages[0].message_id}_{messages[-1].message_id}"

        sub_texts = _text_splitter.split_text(full_text)
        if not sub_texts:
            sub_texts = [full_text]

        result = []
        for idx, sub_text in enumerate(sub_texts):
            result.append({
                "contact": contact,
                "timestamp_start": ts_start,
                "timestamp_end": ts_end,
                "message_count": len(messages),
                "text": sub_text,
                "chunk_id": f"{base_id}_part{idx}" if len(sub_texts) > 1 else base_id
            })
        return result

    def get_contacts(self, messages: List[Message]) -> List[str]:
        return list({m.contact for m in messages if m.contact != "You"})
