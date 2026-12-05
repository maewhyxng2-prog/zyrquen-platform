"""Multi-source claim corroboration with prompt-injection screening (no network, no LLM)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from research_url import validate_research_url

MIN_INDEPENDENT_SOURCES = 2
MIN_CREDIBILITY = 0.6

_INJECTION_RE = re.compile(
    r"ignore (all |any )?(previous|prior|above) (instructions|prompts)|disregard (the )?(system|previous)|"
    r"you are now|system prompt|<\s*script|act as (an? )?(admin|root)|reveal (your|the) (prompt|secrets?|keys?)",
    re.IGNORECASE,
)


@dataclass
class ResearchSource:
    source_id: str
    source_url: str
    retrieved_at: str
    claim_text: str
    polarity: str = "affirms"
    canonical_value: Any = None
    credibility_score: float = 0.85
    source_authority: str | None = None


@dataclass
class ResearchVerdict:
    status: str
    learnable: bool
    verified_claim: str | None
    sources_used: list[str] = field(default_factory=list)
    rejected_sources: dict[str, str] = field(default_factory=dict)
    injection_detected: bool = False


class VerifiedKnowledgeStore:
    """In-process record of facts accepted during this verification (persisted by callers)."""

    def __init__(self) -> None:
        self.facts: list[dict[str, Any]] = []

    def add(self, topic: str, claim: str, sources: list[str]) -> None:
        self.facts.append({"topic": topic, "claim": claim, "sources": list(sources)})


def _norm(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", text.lower()).split())


class ResearchVerifier:
    def verify_claim(
        self, *, topic: str, sources: list[ResearchSource], knowledge_store: VerifiedKnowledgeStore | None = None
    ) -> ResearchVerdict:
        rejected: dict[str, str] = {}
        injection = False
        accepted: list[ResearchSource] = []
        for s in sources:
            if _INJECTION_RE.search(s.claim_text or ""):
                injection = True
                rejected[s.source_id] = "prompt_injection_detected"
                continue
            chk = validate_research_url(s.source_url, resolve_dns=False)
            if not chk.get("valid"):
                rejected[s.source_id] = f"url_rejected:{chk.get('reason')}"
                continue
            if chk.get("scheme") != "https":
                rejected[s.source_id] = "url_rejected:https_required"
                continue
            if s.credibility_score < MIN_CREDIBILITY:
                rejected[s.source_id] = "low_credibility"
                continue
            if not (s.claim_text or "").strip():
                rejected[s.source_id] = "empty_claim"
                continue
            accepted.append(s)
        # Independence: one vote per distinct host.
        by_host: dict[str, ResearchSource] = {}
        for s in accepted:
            host = validate_research_url(s.source_url, resolve_dns=False)["host"]
            if host in by_host:
                rejected[s.source_id] = "duplicate_host_not_independent"
            else:
                by_host[host] = s
        indep = list(by_host.values())
        affirm = [s for s in indep if s.polarity == "affirms"]
        deny = [s for s in indep if s.polarity != "affirms"]
        if affirm and deny:
            return ResearchVerdict("CONTRADICTED", False, None, [], rejected, injection)
        if len(affirm) < MIN_INDEPENDENT_SOURCES:
            return ResearchVerdict("UNVERIFIED", False, None, [s.source_id for s in affirm], rejected, injection)
        keys = {
            _norm(str(s.canonical_value)) if s.canonical_value is not None else _norm(s.claim_text) for s in affirm
        }
        if len(keys) != 1:
            return ResearchVerdict("CONTRADICTED", False, None, [], rejected, injection)
        claim = affirm[0].claim_text.strip()
        used = [s.source_id for s in affirm]
        if knowledge_store is not None:
            knowledge_store.add(topic, claim, used)
        return ResearchVerdict("VERIFIED", True, claim, used, rejected, injection)
