"""Authoritative open/public-domain/permissively-licensed source registry for ZYRQUEN M6.3.

Adds 10 freshly researched standards (RFC 9112, RFC 6265bis, W3C CSP L3, W3C Fetch CORS,
NIST SP 800-38D, FIPS 180-4/202, RFC 9000, RFC 9293, RFC 4291/8200, RFC 9457, RFC 7489)
without modifying M5.2-M6.2 registries.
"""
from __future__ import annotations

SOURCES: dict[str, dict[str, str]] = {
    "IETF_RFC_9112": {
        "title": "RFC 9112: HTTP/1.1 (STD 99)",
        "publisher": "IETF / RFC Editor",
        "url": "https://www.rfc-editor.org/rfc/rfc9112",
        "license": "IETF Trust Simplified BSD License (RFC 5378 / TLP)",
        "accessed_at": "2026-12-29",
        "usage": "Paraphrased chunked encoding, CL/TE conflict rules, smuggling defense, and Host header.",
    },
    "IETF_RFC_6265BIS": {
        "title": "RFC 6265bis: Cookies — HTTP State Management Mechanism",
        "publisher": "IETF HTTPbis Working Group",
        "url": "https://datatracker.ietf.org/doc/draft-ietf-httpbis-rfc6265bis/",
        "license": "IETF Trust Simplified BSD License (RFC 5378 / TLP)",
        "accessed_at": "2026-12-29",
        "usage": "Paraphrased __Host-/__Secure- prefixes, SameSite Strict/Lax/None, Secure, HttpOnly.",
    },
    "W3C_CSP_L3": {
        "title": "W3C Content Security Policy Level 3",
        "publisher": "W3C Web Application Security Working Group",
        "url": "https://www.w3.org/TR/CSP3/",
        "license": "W3C Software and Document Notice and License",
        "accessed_at": "2026-12-29",
        "usage": "Paraphrased strict-dynamic, nonces, hashes, frame-ancestors, and Report-Only mode.",
    },
    "WHATWG_FETCH_CORS": {
        "title": "Fetch Living Standard — CORS Protocol",
        "publisher": "WHATWG / W3C Reference",
        "url": "https://fetch.spec.whatwg.org/#http-cors-protocol",
        "license": "CC-BY-4.0",
        "accessed_at": "2026-12-29",
        "usage": "Paraphrased preflight OPTIONS, credentials wildcard ban, and Vary: Origin.",
    },
    "NIST_SP_800_38D": {
        "title": "NIST SP 800-38D: Recommendation for Block Cipher Modes — Galois/Counter Mode (GCM)",
        "publisher": "National Institute of Standards and Technology (US Gov)",
        "url": "https://csrc.nist.gov/publications/detail/sp/800-38d/final",
        "license": "Public Domain (US Government Work, 17 U.S.C. 105)",
        "accessed_at": "2026-12-29",
        "usage": "Paraphrased 96-bit IV, nonce reuse failure, GHASH, and authentication tag lengths.",
    },
    "NIST_FIPS_180_4_202": {
        "title": "FIPS 180-4 (SHA-2) & FIPS 202 (SHA-3 / Keccak)",
        "publisher": "National Institute of Standards and Technology (US Gov)",
        "url": "https://csrc.nist.gov/publications/detail/fips/202/final",
        "license": "Public Domain (US Government Work, 17 U.S.C. 105)",
        "accessed_at": "2026-12-29",
        "usage": "Paraphrased Merkle-Damgard length extension vs Keccak sponge capacity immunity.",
    },
    "IETF_RFC_9000": {
        "title": "RFC 9000: QUIC — A UDP-Based Multiplexed and Secure Transport",
        "publisher": "IETF / RFC Editor",
        "url": "https://www.rfc-editor.org/rfc/rfc9000",
        "license": "IETF Trust Simplified BSD License (RFC 5378 / TLP)",
        "accessed_at": "2026-12-29",
        "usage": "Paraphrased CID migration, 3x anti-amplification limit, strictly increasing packet numbers.",
    },
    "IETF_RFC_9293": {
        "title": "RFC 9293: Transmission Control Protocol (TCP) (STD 7)",
        "publisher": "IETF / RFC Editor",
        "url": "https://www.rfc-editor.org/rfc/rfc9293",
        "license": "IETF Trust Simplified BSD License (RFC 5378 / TLP)",
        "accessed_at": "2026-12-29",
        "usage": "Paraphrased TIME_WAIT 2*MSL, rwnd/cwnd, 3 duplicate ACKs fast retransmit, slow start.",
    },
    "IETF_RFC_4291_8200": {
        "title": "RFC 4291 (IPv6 Addressing) & RFC 8200 (IPv6 Specification)",
        "publisher": "IETF / RFC Editor",
        "url": "https://www.rfc-editor.org/rfc/rfc8200",
        "license": "IETF Trust Simplified BSD License (RFC 5378 / TLP)",
        "accessed_at": "2026-12-29",
        "usage": "Paraphrased :: compression, fe80::/10, ::1, and source-only fragmentation (PMTUD).",
    },
    "IETF_RFC_9457": {
        "title": "RFC 9457: Problem Details for HTTP APIs",
        "publisher": "IETF / RFC Editor",
        "url": "https://www.rfc-editor.org/rfc/rfc9457",
        "license": "IETF Trust Simplified BSD License (RFC 5378 / TLP)",
        "accessed_at": "2026-12-29",
        "usage": "Paraphrased application/problem+json and standard members (type, title, status, detail, instance).",
    },
    "IETF_RFC_7489": {
        "title": "RFC 7489: DMARC (Email Authentication & Identifier Alignment)",
        "publisher": "IETF / RFC Editor",
        "url": "https://www.rfc-editor.org/rfc/rfc7489",
        "license": "IETF Trust Simplified BSD License (RFC 5378 / TLP)",
        "accessed_at": "2026-12-29",
        "usage": "Paraphrased SPF/DKIM alignment, relaxed vs strict mode, and header From matching.",
    },
    "WIKIPEDIA_OPEN_SCIENCE": {
        "title": "Wikipedia Open Science, Math & Computer Science Reference Facts",
        "publisher": "Wikimedia Foundation Contributors",
        "url": "https://en.wikipedia.org/wiki/Main_Page",
        "license": "CC-BY-SA-4.0",
        "accessed_at": "2026-12-29",
        "usage": "Standard physics, chemistry, biology, economics, systems theory, and discrete math facts.",
    },
    "NIST_CODATA_2022": {
        "title": "NIST CODATA 2022 Fundamental Physical Constants",
        "publisher": "National Institute of Standards and Technology (US Gov)",
        "url": "https://physics.nist.gov/cuu/Constants/",
        "license": "Public Domain (US Government Work, 17 U.S.C. 105)",
        "accessed_at": "2026-12-29",
        "usage": "Exact SI defining constants and physical law calculations.",
    },
    "ZYRQUEN_SYNTHETIC_FORMAL": {
        "title": "ZYRQUEN M6.3 Original Formal, Algorithmic, SWE, Security & Reasoning Tasks",
        "publisher": "ZYRQUEN M6.3 Research Curation",
        "url": "repo://training/datasets/m6.3/",
        "license": "CC0-1.0 (Original Formal Problems)",
        "accessed_at": "2026-12-29",
        "usage": "Original non-template problems verified independently by Python 3.11.",
    },
}

QUARANTINED_SOURCES: dict[str, dict[str, str]] = {
    "UNKNOWN_BLOG_NO_LICENSE": {"title": "Unattributed blog snippet", "url": "unverified://blog", "license": "UNKNOWN"},
    "PROPRIETARY_PAYWALLED_TEXT": {"title": "Paywalled textbook excerpt", "url": "restricted://paywall", "license": "ALL_RIGHTS_RESERVED"},
    "SCRAPED_COMPETITION_COPY": {"title": "Unlicensed competition scrape", "url": "restricted://scrape", "license": "RESTRICTED"},
    "UNVERIFIED_SYNTHETIC_CLAIM": {"title": "Unverified generated claim", "url": "unverified://claim", "license": "UNVERIFIED"},
}
