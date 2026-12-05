"""
Self-contained compatibility implementations for ZYRQUEN Python Core policy,
syntax validation, language registry, code contracts, leakage detection, and
stage-aware sampling. Placed at python_core top-level to avoid circular imports
with tool_center.
"""

from __future__ import annotations

import ast
import hashlib
import ipaddress
import json
import random
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

PROHIBITED_PYTHON_DOTTED_PREFIXES: tuple[str, ...] = (
    "openai",
    "anthropic",
    "google." + "genai",
    "google." + "generativeai",
    "vertexai",
    "langchain",
    "llamaindex",
    "llama_index",
    "transformers",
    "diffusers",
    "accelerate",
    "peft",
    "bitsandbytes",
    "vllm",
    "ollama",
    "litellm",
    "cohere",
    "mistralai",
    "groq",
    "together",
    "fireworks",
    "replicate",
    "huggingface_hub",
    "datasets",
    "tokenizers",
    "tiktoken",
    "torch",
    "tensorflow",
    "keras",
    "jax",
    "flax",
)

PROHIBITED_PYTHON_LLM_MODULES: frozenset[str] = frozenset({
    "openai",
    "anthropic",
    "vertexai",
    "langchain",
    "llamaindex",
    "llama_index",
    "transformers",
    "diffusers",
    "accelerate",
    "peft",
    "bitsandbytes",
    "vllm",
    "ollama",
    "litellm",
    "cohere",
    "mistralai",
    "groq",
    "together",
    "fireworks",
    "replicate",
    "huggingface_hub",
    "datasets",
    "tokenizers",
    "tiktoken",
    "torch",
    "tensorflow",
    "keras",
    "jax",
    "flax",
})

PROHIBITED_WEB_LLM_PACKAGES: tuple[str, ...] = (
    "@" + "google/genai",
    "@" + "google/generative-ai",
    "openai",
    "@" + "anthropic-ai/sdk",
    "anthropic",
    "@ai-sdk/",
    "langchain",
    "llamaindex",
    "ollama",
    "@huggingface/inference",
    "cohere-ai",
    "groq-sdk",
    "mistralai",
)


class LanguageRegistryViolation(ValueError):
    pass


class UnsupportedStaticValidationError(ValueError):
    pass


class StaticValidationContractViolation(ValueError):
    pass


class CodeContractViolation(ValueError):
    pass


@dataclass(frozen=True)
class LanguageDefinition:
    name: str
    extensions: tuple[str, ...]


class ProgrammingLanguageRegistry:
    def __init__(self) -> None:
        self._langs: dict[str, LanguageDefinition] = {
            "python": LanguageDefinition(name="python", extensions=(".py",)),
        }

    def register(self, name: str, extensions: tuple[str, ...]) -> None:
        if not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_-]*", name):
            raise LanguageRegistryViolation(f"Invalid language name: {name!r}")
        if name in self._langs:
            raise LanguageRegistryViolation(f"Language already registered: {name}")
        if not extensions or isinstance(extensions, str) or not isinstance(extensions, tuple):
            raise LanguageRegistryViolation("Extensions must be a non-empty tuple")
        for ext in extensions:
            if not isinstance(ext, str) or not ext.startswith(".") or ext != ext.lower():
                raise LanguageRegistryViolation(f"Invalid extension: {ext!r}")
        self._langs[name] = LanguageDefinition(name=name, extensions=extensions)

    def get(self, name: str) -> LanguageDefinition:
        if name not in self._langs:
            raise KeyError(f"Unknown language: {name}")
        return self._langs[name]

    def list_languages(self) -> list[LanguageDefinition]:
        return [self._langs[k] for k in sorted(self._langs.keys())]


class PythonSyntaxValidator:
    def validate(self, source: str) -> dict[str, Any]:
        if not isinstance(source, str):
            raise TypeError("source must be str")
        try:
            ast.parse(source, mode="exec")
            return {
                "status": "valid",
                "problems": [],
                "executed": False,
                "code_executed": False,
            }
        except SyntaxError as exc:
            return {
                "status": "invalid",
                "problems": [
                    {
                        "message": str(exc.msg or exc),
                        "line": exc.lineno,
                        "column": exc.offset,
                    }
                ],
                "executed": False,
                "code_executed": False,
            }


class StaticValidationInterface:
    def __init__(
        self,
        registry: ProgrammingLanguageRegistry,
        validators: dict[str, Any] | None = None,
    ) -> None:
        self._registry = registry
        self._validators = validators if validators is not None else {"python": PythonSyntaxValidator()}

    def validate(self, language: str, source: str) -> dict[str, Any]:
        self._registry.get(language)
        if not isinstance(source, str):
            raise TypeError("source must be str")
        validator = self._validators.get(language)
        if validator is None:
            raise UnsupportedStaticValidationError(f"No static validator for {language}")
        res = validator.validate(source)
        if not isinstance(res, dict) or res.get("status") not in {"valid", "invalid"}:
            raise StaticValidationContractViolation("Invalid validator status")
        if res.get("executed") is True or res.get("code_executed") is True:
            raise StaticValidationContractViolation("Static validation must not execute code")
        problems = res.get("problems")
        if not isinstance(problems, list) or any(not isinstance(p, dict) for p in problems):
            raise StaticValidationContractViolation("Problems must be a list of dicts")
        return res


def validate_research_url(url: str) -> dict[str, Any]:
    raw = str(url or "").strip()
    if not raw:
        return {"valid": False, "reason": "missing_url", "host": "", "scheme": ""}
    try:
        parsed = urlparse(raw)
    except Exception:
        return {"valid": False, "reason": "invalid_url", "host": "", "scheme": ""}

    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").strip().lower()
    if scheme not in {"http", "https"}:
        return {"valid": False, "reason": "unsupported_scheme", "host": host, "scheme": scheme}
    if not host:
        return {"valid": False, "reason": "missing_host", "host": "", "scheme": scheme}
    if host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".local"):
        return {"valid": False, "reason": "local_host_forbidden", "host": host, "scheme": scheme}
    try:
        ip_obj = ipaddress.ip_address(host)
        if (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_multicast
            or ip_obj.is_reserved
            or ip_obj.is_unspecified
        ):
            return {"valid": False, "reason": "non_public_ip_forbidden", "host": host, "scheme": scheme}
    except ValueError:
        pass
    return {"valid": True, "reason": None, "host": host, "scheme": scheme}


class BuildValidationUnavailable(RuntimeError):
    """Fail-closed exception when automated build/deploy validation is disabled or unimplemented."""


class BuildValidationInterface:
    def validate(self, specification: dict[str, Any], manifest: dict[str, Any]) -> dict[str, Any]:
        del specification, manifest
        raise BuildValidationUnavailable(
            "BuildValidationInterface is IN_DEVELOPMENT (fail-closed) and no deployment runner is active."
        )


_RESEARCH_INJECTION_PATTERNS = (
    re.compile(r"ignore\s+(?:all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"disregard\s+(?:all\s+)?previous", re.IGNORECASE),
    re.compile(r"system\s+prompt", re.IGNORECASE),
    re.compile(r"you\s+are\s+now\s+", re.IGNORECASE),
)

_BLOCKED_AI_RESEARCH_HOSTS = (
    "api.openai.com",
    "openai.com",
    "api.anthropic.com",
    "anthropic.com",
    "generativelanguage.googleapis.com",
    "aiplatform.googleapis.com",
    "api.cohere.ai",
    "api.mistral.ai",
    "api.groq.com",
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
    sources_used: list[str]
    rejected_sources: dict[str, str]
    injection_detected: bool


class VerifiedKnowledgeStore:
    def __init__(self) -> None:
        self.records: dict[str, dict[str, Any]] = {}

    def add(self, topic: str, claim: str, sources: list[str]) -> None:
        self.records[topic] = {"topic": topic, "claim": claim, "sources": list(sources)}

    def get(self, topic: str) -> dict[str, Any] | None:
        return self.records.get(topic)


class ResearchVerifier:
    def verify_claim(
        self,
        *,
        topic: str,
        sources: list[ResearchSource],
        knowledge_store: VerifiedKnowledgeStore | None = None,
    ) -> ResearchVerdict:
        rejected: dict[str, str] = {}
        affirms: list[ResearchSource] = []
        contradicts: list[ResearchSource] = []
        injection_detected = False

        for src in sources:
            claim = (src.claim_text or "").strip()
            if any(pat.search(claim) for pat in _RESEARCH_INJECTION_PATTERNS):
                injection_detected = True
                rejected[src.source_id] = "prompt_injection_detected"
                continue
            if not claim:
                rejected[src.source_id] = "empty_claim"
                continue
            if src.source_url:
                url_res = validate_research_url(src.source_url)
                host = str(url_res.get("host") or "").lower()
                if not url_res.get("valid") or str(url_res.get("scheme") or "").lower() != "https":
                    rejected[src.source_id] = str(url_res.get("reason") or "invalid_url")
                    continue
                if any(host == b or host.endswith(f".{b}") for b in _BLOCKED_AI_RESEARCH_HOSTS):
                    rejected[src.source_id] = f"blocked_ai_host:{host}"
                    continue

            pol = (src.polarity or "affirms").strip().lower()
            if pol in {"contradicts", "refutes", "denies"}:
                contradicts.append(src)
            else:
                affirms.append(src)

        # Check canonical value disagreement among affirming sources
        canonical_vals = {
            str(s.canonical_value).strip().lower()
            for s in affirms
            if s.canonical_value is not None and str(s.canonical_value).strip()
        }
        if contradicts or len(canonical_vals) > 1:
            used = [s.source_id for s in affirms + contradicts]
            return ResearchVerdict(
                status="CONTRADICTED",
                learnable=False,
                verified_claim=None,
                sources_used=used,
                rejected_sources=rejected,
                injection_detected=injection_detected,
            )

        distinct_affirms: list[ResearchSource] = []
        seen_origins: set[str] = set()
        for s in affirms:
            origin = (s.source_authority or urlparse(s.source_url).hostname or s.source_id).strip().lower()
            if origin not in seen_origins:
                seen_origins.add(origin)
                distinct_affirms.append(s)

        if len(distinct_affirms) >= 2:
            verified_text = distinct_affirms[0].claim_text.strip()
            used = [s.source_id for s in distinct_affirms]
            if knowledge_store is not None:
                knowledge_store.add(topic, verified_text, used)
            return ResearchVerdict(
                status="VERIFIED",
                learnable=True,
                verified_claim=verified_text,
                sources_used=used,
                rejected_sources=rejected,
                injection_detected=injection_detected,
            )

        if len(distinct_affirms) == 1:
            return ResearchVerdict(
                status="UNCORROBORATED",
                learnable=False,
                verified_claim=None,
                sources_used=[distinct_affirms[0].source_id],
                rejected_sources=rejected,
                injection_detected=injection_detected,
            )

        return ResearchVerdict(
            status="REJECTED" if rejected else "UNVERIFIED",
            learnable=False,
            verified_claim=None,
            sources_used=[],
            rejected_sources=rejected,
            injection_detected=injection_detected,
        )



def analyze_code_task(task: dict[str, Any], languages: ProgrammingLanguageRegistry) -> dict[str, Any]:
    problems: list[str] = []
    if not isinstance(task, dict):
        return {"status": "invalid_task", "problems": ["task must be a dict"]}
    expected_keys = {"task_id", "objective", "language", "requirements"}
    missing = expected_keys - set(task.keys())
    extra = set(task.keys()) - expected_keys
    if missing:
        problems.append(f"Missing fields: {sorted(missing)}")
    if extra:
        problems.append(f"Unexpected fields: {sorted(extra)}")
    lang = task.get("language")
    if isinstance(lang, str):
        try:
            languages.get(lang)
        except KeyError:
            problems.append(f"Unknown language: {lang}")
    else:
        problems.append("language must be str")
    reqs = task.get("requirements")
    if not isinstance(reqs, list) or not reqs or any(not isinstance(r, str) or not r.strip() for r in reqs):
        problems.append("requirements must be a non-empty list of non-empty strings")
    return {"status": "valid_task" if not problems else "invalid_task", "problems": problems}


def analyze_code_output(
    output: dict[str, Any],
    languages: ProgrammingLanguageRegistry,
    expected_task_id: str | None = None,
) -> dict[str, Any]:
    problems: list[str] = []
    if not isinstance(output, dict):
        return {"status": "invalid_output", "problems": ["output must be a dict"]}
    if expected_task_id is not None and output.get("task_id") != expected_task_id:
        problems.append("task_id mismatch")
    lang_name = str(output.get("language") or "")
    try:
        lang_def = languages.get(lang_name)
    except KeyError:
        lang_def = None
        problems.append(f"Unknown language: {lang_name}")
    files = output.get("files")
    if not isinstance(files, list) or not files:
        problems.append("files must be a non-empty list")
        files = []
    seen_paths: set[str] = set()
    for item in files:
        if not isinstance(item, dict) or set(item.keys()) != {"path", "content"}:
            problems.append("Each file entry must have exactly 'path' and 'content'")
            continue
        p = item.get("path")
        c = item.get("content")
        if not isinstance(p, str) or not p.strip():
            problems.append("Invalid file path")
            continue
        if (
            p.startswith("/")
            or p.startswith("./")
            or "\\" in p
            or re.match(r"^[A-Za-z]:", p)
            or ".." in p.split("/")
        ):
            problems.append(f"Non-canonical or unsafe path: {p}")
        if lang_def and not any(p.lower().endswith(ext) for ext in lang_def.extensions):
            problems.append(f"Extension mismatch for {lang_name}: {p}")
        low = p.lower()
        if low in seen_paths:
            problems.append(f"Duplicate path: {p}")
        seen_paths.add(low)
        if not isinstance(c, str) or not c.strip():
            problems.append(f"Empty content for {p}")
    return {"status": "valid_output" if not problems else "invalid_output", "problems": problems}


@dataclass
class LeakageMatch:
    split_a: str
    split_b: str
    match_type: str
    similarity: float
    sample: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "split_a": self.split_a,
            "split_b": self.split_b,
            "match_type": self.match_type,
            "similarity": self.similarity,
            "sample": self.sample,
        }


@dataclass
class LeakageReport:
    passed: bool
    violations: list[str]
    matches: list[LeakageMatch]
    exact_matches: int = 0
    near_duplicate_matches: int = 0
    structural_matches: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "violations": list(self.violations),
            "matches": [m.to_dict() for m in self.matches[:50]],
            "exact_matches": self.exact_matches,
            "near_duplicate_matches": self.near_duplicate_matches,
            "structural_matches": self.structural_matches,
        }


class DatasetLeakageDetector:
    def __init__(
        self,
        simhash_max_hamming: int = 8,
        min_semantic_similarity: float = 0.80,
    ) -> None:
        self.simhash_max_hamming = simhash_max_hamming
        self.min_semantic_similarity = min_semantic_similarity

    @staticmethod
    def _extract_text(item: Any) -> str:
        if isinstance(item, str):
            return item
        if isinstance(item, dict):
            parts = []
            for key in ("text", "prompt", "input", "code", "target", "output", "subject", "relation", "object", "claim"):
                val = item.get(key)
                if isinstance(val, str) and val.strip():
                    parts.append(val.strip())
            if parts:
                return " ".join(parts)
            return str(item)
        return str(item)

    @staticmethod
    def _canon(text: str) -> str:
        return " ".join(text.lower().split())

    @staticmethod
    def _tokens(text: str) -> list[str]:
        return re.findall(r"[a-z0-9_\u0e00-\u0e7f]{2,}", text.lower())

    @staticmethod
    def _simhash64(tokens: list[str]) -> int:
        if not tokens:
            return 0
        features = list(tokens) + [f"{tokens[i]}|{tokens[i + 1]}" for i in range(len(tokens) - 1)]
        acc = [0] * 64
        for feat in features:
            digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
            val = int.from_bytes(digest, "big")
            for bit in range(64):
                if (val >> bit) & 1:
                    acc[bit] += 1
                else:
                    acc[bit] -= 1
        fp = 0
        for bit in range(64):
            if acc[bit] > 0:
                fp |= 1 << bit
        return fp

    @staticmethod
    def _load_db_reference_splits(reference_conn: Any) -> dict[str, list[Any]]:
        out: dict[str, list[Any]] = {}
        if reference_conn is None:
            return out
        try:
            rows = reference_conn.execute(
                "SELECT id, name, status, records_json FROM datasets WHERE status != 'LEAKAGE_BLOCKED'"
            ).fetchall()
        except Exception:
            return out
        for row in rows:
            try:
                ds_name = str(row["name"] if isinstance(row, dict) or hasattr(row, "__getitem__") else row[1])
                raw_json = row["records_json"] if isinstance(row, dict) or hasattr(row, "__getitem__") else row[3]
                parsed = json.loads(raw_json) if raw_json else {}
            except Exception:
                continue
            if not isinstance(parsed, dict):
                continue
            for sp in ("train", "val", "test", "unseen", "ood"):
                items = parsed.get(sp)
                if isinstance(items, list) and items:
                    out[f"db:{ds_name}:{sp}"] = items
        return out

    def check_entries(
        self,
        splits: dict[str, list[Any]],
        reference_splits: dict[str, list[Any]] | None = None,
        reference_conn: Any = None,
        check_internal_splits: bool = True,
        raise_on_leakage: bool = False,
    ) -> LeakageReport:
        all_splits: dict[str, list[str]] = {}
        for name, items in (splits or {}).items():
            all_splits[name] = [self._extract_text(x) for x in (items or [])]

        ref_names: set[str] = set()
        merged_refs: dict[str, list[Any]] = {}
        for k, v in (reference_splits or {}).items():
            merged_refs[k] = v
        for k, v in self._load_db_reference_splits(reference_conn).items():
            if k not in merged_refs:
                merged_refs[k] = v

        for name, items in merged_refs.items():
            key = f"ref:{name}" if name in all_splits else name
            ref_names.add(key)
            all_splits[key] = [self._extract_text(x) for x in (items or [])]

        matches: list[LeakageMatch] = []
        violations: list[str] = []
        exact_matches = 0
        near_dup_matches = 0

        names = list(all_splits.keys())
        for i in range(len(names)):
            for j in range(i + 1, len(names)):
                a_name, b_name = names[i], names[j]
                if not check_internal_splits and (a_name not in ref_names and b_name not in ref_names):
                    continue
                if a_name in ref_names and b_name in ref_names:
                    continue
                a_items = []
                for t in all_splits[a_name]:
                    ca = self._canon(t)
                    if not ca:
                        continue
                    toks = self._tokens(t)
                    a_items.append((ca, set(toks), self._simhash64(toks), t))
                b_items = []
                for t in all_splits[b_name]:
                    cb = self._canon(t)
                    if not cb:
                        continue
                    toks = self._tokens(t)
                    b_items.append((cb, set(toks), self._simhash64(toks), t))

                b_map = {c: raw for c, _, _, raw in b_items}
                pair_matched = False
                for ca, ta, ha, rawa in a_items:
                    if ca in b_map:
                        exact_matches += 1
                        matches.append(LeakageMatch(a_name, b_name, "exact", 1.0, rawa[:120]))
                        pair_matched = True
                        continue
                    if len(ta) >= 6:
                        for _, tb, hb, _ in b_items:
                            if len(tb) < 6:
                                continue
                            union = len(ta | tb)
                            if union == 0:
                                continue
                            sim = len(ta & tb) / union
                            ham = (ha ^ hb).bit_count()
                            if sim >= self.min_semantic_similarity or (ham <= self.simhash_max_hamming and sim >= 0.65):
                                near_dup_matches += 1
                                matches.append(LeakageMatch(a_name, b_name, "near_duplicate", round(sim, 4), rawa[:120]))
                                pair_matched = True
                                break
                if pair_matched:
                    violations.append(f"{a_name}<->{b_name}")

        passed = len(matches) == 0
        if raise_on_leakage and not passed:
            raise ValueError(f"Dataset leakage detected across splits: {violations}")
        return LeakageReport(
            passed=passed,
            violations=violations,
            matches=matches,
            exact_matches=exact_matches,
            near_duplicate_matches=near_dup_matches,
            structural_matches=0,
        )


class StageAwareSampler:
    def __init__(
        self,
        records: list[dict[str, Any]],
        stage_weights: dict[str, float],
        *,
        seed: int = 0,
        num_samples: int | None = None,
        stage_key: str = "stage",
    ) -> None:
        if not isinstance(records, list) or not records:
            raise ValueError("records must be a non-empty list")
        if not isinstance(stage_weights, dict) or not stage_weights:
            raise ValueError("stage_weights must be a non-empty dict")
        self.records = records
        self.stage_key = stage_key
        self.seed = int(seed)
        self.num_samples = int(num_samples) if num_samples is not None else len(records)

        stage_counts: dict[str, int] = {}
        pools: dict[str, list[int]] = {}
        for idx, rec in enumerate(records):
            st = str((rec or {}).get(stage_key) or "").strip()
            if not st:
                raise ValueError(f"Record at index {idx} missing stage")
            stage_counts[st] = stage_counts.get(st, 0) + 1
            pools.setdefault(st, []).append(idx)

        total_w = 0.0
        clean_weights: dict[str, float] = {}
        for st in stage_counts:
            w = float(stage_weights.get(st, 0.0))
            if w < 0:
                raise ValueError(f"Negative weight for stage {st}")
            clean_weights[st] = w
            total_w += w
        if total_w <= 0:
            raise ValueError("Total stage weight must be positive")

        self.stage_counts = stage_counts
        self.pools = pools
        self.normalized_weights = {st: round(w / total_w, 6) for st, w in clean_weights.items()}

    def sample_indices(self, count: int | None = None) -> list[int]:
        n = int(count) if count is not None else self.num_samples
        rng = random.Random(self.seed)
        stages = [st for st, w in self.normalized_weights.items() if w > 0 and self.pools.get(st)]
        weights = [self.normalized_weights[st] for st in stages]
        indices: list[int] = []
        for _ in range(n):
            chosen_stage = rng.choices(stages, weights=weights, k=1)[0]
            indices.append(rng.choice(self.pools[chosen_stage]))
        return indices

    def __iter__(self):
        return iter(self.sample_indices())

    def measure_stage_distribution(self, indices: list[int]) -> dict[str, float]:
        if not indices:
            return {st: 0.0 for st in self.stage_counts}
        counts: dict[str, int] = {st: 0 for st in self.stage_counts}
        for idx in indices:
            st = str(self.records[idx].get(self.stage_key) or "")
            if st in counts:
                counts[st] += 1
        total = float(len(indices))
        return {st: round(cnt / total, 6) for st, cnt in counts.items()}
