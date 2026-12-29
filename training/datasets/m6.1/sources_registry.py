"""Authoritative open/public-domain/permissively-licensed source registry for ZYRQUEN M6.1.

Every factual_knowledge, synthesis, scientific, and standards-based task references
a source_id from this registry with explicit license, attribution, and access date.
No copyrighted proprietary text or unlicensed third-party datasets are copied.
"""
from __future__ import annotations

SOURCES: dict[str, dict[str, str]] = {
    "NIST_CODATA_2022": {
        "title": "NIST CODATA 2022 Fundamental Physical Constants & SI Defining Constants",
        "publisher": "National Institute of Standards and Technology (US Gov)",
        "url": "https://physics.nist.gov/cuu/Constants/",
        "license": "Public Domain (US Government Work, 17 U.S.C. 105)",
        "accessed_at": "2026-12-29",
        "usage": "Numerical defining constants and derived physical relationships.",
    },
    "IUPAC_CIAAW_ATOMIC_WEIGHTS": {
        "title": "IUPAC CIAAW Standard Atomic Weights of the Elements",
        "publisher": "International Union of Pure and Applied Chemistry / CIAAW",
        "url": "https://www.ciaaw.org/atomic-weights.htm",
        "license": "Open Reference Facts (IUPAC Attribution; factual scientific values)",
        "accessed_at": "2026-12-29",
        "usage": "Standard atomic weight intervals and conventional values for stoichiometry.",
    },
    "IETF_RFC_9110": {
        "title": "RFC 9110: HTTP Semantics (STD 97)",
        "publisher": "IETF / RFC Editor",
        "url": "https://www.rfc-editor.org/rfc/rfc9110",
        "license": "IETF Trust Simplified BSD License (RFC 5378 / TLP)",
        "accessed_at": "2026-12-29",
        "usage": "Paraphrased rules for HTTP methods (safe/idempotent) and status codes.",
    },
    "IETF_RFC_8259": {
        "title": "RFC 8259: The JavaScript Object Notation (JSON) Data Interchange Format (STD 90)",
        "publisher": "IETF / RFC Editor",
        "url": "https://www.rfc-editor.org/rfc/rfc8259",
        "license": "IETF Trust Simplified BSD License (RFC 5378 / TLP)",
        "accessed_at": "2026-12-29",
        "usage": "Paraphrased data types, number grammar, UTF-8/BOM, and safe integer interoperability.",
    },
    "IETF_RFC_3339": {
        "title": "RFC 3339: Date and Time on the Internet: Timestamps",
        "publisher": "IETF / RFC Editor",
        "url": "https://www.rfc-editor.org/rfc/rfc3339",
        "license": "IETF Trust Simplified BSD License (RFC 5378 / TLP)",
        "accessed_at": "2026-12-29",
        "usage": "Paraphrased rules for ISO 8601 profile, UTC Z/+00:00/-00:00, and leap second :60.",
    },
    "IETF_RFC_7519": {
        "title": "RFC 7519: JSON Web Token (JWT)",
        "publisher": "IETF / RFC Editor",
        "url": "https://www.rfc-editor.org/rfc/rfc7519",
        "license": "IETF Trust Simplified BSD License (RFC 5378 / TLP)",
        "accessed_at": "2026-12-29",
        "usage": "Paraphrased rules for registered claims (iss, sub, aud, exp, nbf, iat, jti).",
    },
    "IETF_RFC_7636": {
        "title": "RFC 7636: Proof Key for Code Exchange by OAuth Public Clients (PKCE)",
        "publisher": "IETF / RFC Editor",
        "url": "https://www.rfc-editor.org/rfc/rfc7636",
        "license": "IETF Trust Simplified BSD License (RFC 5378 / TLP)",
        "accessed_at": "2026-12-29",
        "usage": "Paraphrased S256 verifier/challenge alphabet, length, and base64url rules.",
    },
    "IETF_RFC_4180": {
        "title": "RFC 4180: Common Format and MIME Type for CSV Files",
        "publisher": "IETF / RFC Editor",
        "url": "https://www.rfc-editor.org/rfc/rfc4180",
        "license": "IETF Trust Simplified BSD License (RFC 5378 / TLP)",
        "accessed_at": "2026-12-29",
        "usage": "Paraphrased CSV quoting and escaped quote parsing rules.",
    },
    "NIST_SP_800_207": {
        "title": "NIST SP 800-207: Zero Trust Architecture",
        "publisher": "National Institute of Standards and Technology (US Gov)",
        "url": "https://csrc.nist.gov/publications/detail/sp/800-207/final",
        "license": "Public Domain (US Government Work, 17 U.S.C. 105)",
        "accessed_at": "2026-12-29",
        "usage": "Paraphrased Zero Trust tenets and PDP/PEP control/data plane separation.",
    },
    "OWASP_TOP10_2021": {
        "title": "OWASP Top 10:2021 Web Application Security Risks",
        "publisher": "OWASP Foundation",
        "url": "https://owasp.org/Top10/",
        "license": "CC-BY-SA-4.0",
        "accessed_at": "2026-12-29",
        "usage": "Paraphrased category definitions A01-A10 with attribution.",
    },
    "WIKIPEDIA_OPEN_SCIENCE": {
        "title": "Wikipedia Standard Physical & Earth Reference Constants",
        "publisher": "Wikimedia Foundation Contributors",
        "url": "https://en.wikipedia.org/wiki/Standard_atmosphere",
        "license": "CC-BY-SA-4.0",
        "accessed_at": "2026-12-29",
        "usage": "Standard atmosphere (101325 Pa), speed of sound (20C), Earth radius, standard gravity g0.",
    },
    "ZYRQUEN_INTERNAL_LIVE_REPO": {
        "title": "ZYRQUEN Repository Live Tool Registry (read-only contract probe)",
        "publisher": "ZYRQUEN Project",
        "url": "repo://server/workflowEngine.ts",
        "license": "Project-Internal (authorized repo inspection)",
        "accessed_at": "2026-12-29",
        "usage": "Live TOOL_REGISTRY contracts verified via npx tsx (read-only).",
    },
    "ZYRQUEN_SYNTHETIC_FORMAL": {
        "title": "ZYRQUEN M6.1 Original Synthetic Formal / Algorithmic / Reasoning Tasks",
        "publisher": "ZYRQUEN M6.1 Research Curation",
        "url": "repo://training/datasets/m6.1/",
        "license": "CC0-1.0 (Original Formal Problems)",
        "accessed_at": "2026-12-29",
        "usage": "Original reasoning, math, planning, optimization, SWE, and verification tasks with independent Python 3.11 verification.",
    },
}

# Deliberately unverified/quarantined placeholder source ids used only by audit tests
QUARANTINED_SOURCES: dict[str, dict[str, str]] = {
    "UNKNOWN_BLOG_NO_LICENSE": {
        "title": "Unattributed web blog snippet",
        "url": "unverified://blog-post-no-license",
        "license": "UNKNOWN",
        "reason": "Missing license and primary citation.",
    },
    "PROPRIETARY_PAYWALLED_TEXT": {
        "title": "Proprietary paywalled textbook excerpt",
        "url": "restricted://paywalled-textbook",
        "license": "ALL_RIGHTS_RESERVED",
        "reason": "Not redistributable or trainable under project policy.",
    },
    "UNVERIFIED_SYNTHETIC_CLAIM": {
        "title": "Unverified model-generated claim without executable proof",
        "url": "unverified://no-independent-verifier",
        "license": "UNVERIFIED",
        "reason": "Lacks independent factual citation or executable verification.",
    },
}
