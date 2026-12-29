"""Authoritative source registry for ZYRQUEN M6.7 (12 fresh standards, zero overlap with M6.1-M6.6)."""
from __future__ import annotations

SOURCES: dict[str, dict[str, str]] = {
    "IETF_RFC_7946": {
        "title": "RFC 7946: The GeoJSON Format", "publisher": "IETF / RFC Editor",
        "url": "https://www.rfc-editor.org/rfc/rfc7946", "published_date": "2016-08",
        "doc_status": "Standards Track", "license": "IETF Trust Simplified BSD License (RFC 5378 / TLP)",
        "section_used": "WGS 84 CRS, [lon, lat] order, right-hand rule for polygon rings", "accessed_at": "2026-12-29",
    },
    "IETF_RFC_5545": {
        "title": "RFC 5545: Internet Calendaring and Scheduling Core Object Specification (iCalendar)",
        "publisher": "IETF / RFC Editor", "url": "https://www.rfc-editor.org/rfc/rfc5545",
        "published_date": "2009-09", "doc_status": "Standards Track",
        "license": "IETF Trust Simplified BSD License (RFC 5378 / TLP)",
        "section_used": "VCALENDAR, VEVENT, RRULE recurrence, CRLF line folding at 75 octets", "accessed_at": "2026-12-29",
    },
    "IETF_RFC_6350": {
        "title": "RFC 6350: vCard Format Specification (vCard 4.0)", "publisher": "IETF / RFC Editor",
        "url": "https://www.rfc-editor.org/rfc/rfc6350", "published_date": "2011-08",
        "doc_status": "Standards Track", "license": "IETF Trust Simplified BSD License (RFC 5378 / TLP)",
        "section_used": "BEGIN:VCARD, VERSION:4.0, FN mandatory property, UTF-8 encoding", "accessed_at": "2026-12-29",
    },
    "IETF_RFC_5424": {
        "title": "RFC 5424: The Syslog Protocol", "publisher": "IETF / RFC Editor",
        "url": "https://www.rfc-editor.org/rfc/rfc5424", "published_date": "2009-03",
        "doc_status": "Standards Track (Proposed Standard)", "license": "IETF Trust Simplified BSD License (RFC 5378 / TLP)",
        "section_used": "PRI = Facility * 8 + Severity, RFC 3339 timestamp, STRUCTURED-DATA", "accessed_at": "2026-12-29",
    },
    "IETF_RFC_7643": {
        "title": "RFC 7643: SCIM Core Schema", "publisher": "IETF / RFC Editor",
        "url": "https://www.rfc-editor.org/rfc/rfc7643", "published_date": "2015-09",
        "doc_status": "Standards Track", "license": "IETF Trust Simplified BSD License (RFC 5378 / TLP)",
        "section_used": "User/Group core schemas, externalId, userName, urn:ietf:params:scim:schemas:core:2.0:User", "accessed_at": "2026-12-29",
    },
    "IETF_RFC_6960": {
        "title": "RFC 6960: Online Certificate Status Protocol (OCSP)", "publisher": "IETF / RFC Editor",
        "url": "https://www.rfc-editor.org/rfc/rfc6960", "published_date": "2013-06",
        "doc_status": "Standards Track (obsoletes RFC 2560/6277)", "license": "IETF Trust Simplified BSD License (RFC 5378 / TLP)",
        "section_used": "good/revoked/unknown statuses, OCSP stapling privacy benefit", "accessed_at": "2026-12-29",
    },
    "IETF_RFC_4253": {
        "title": "RFC 4253: SSH Transport Layer Protocol", "publisher": "IETF / RFC Editor",
        "url": "https://www.rfc-editor.org/rfc/rfc4253", "published_date": "2006-01",
        "doc_status": "Standards Track (Proposed Standard)", "license": "IETF Trust Simplified BSD License (RFC 5378 / TLP)",
        "section_used": "Binary packet framing, KEX, host-key authentication, TCP port 22", "accessed_at": "2026-12-29",
    },
    "IETF_RFC_8610": {
        "title": "RFC 8610: Concise Data Definition Language (CDDL)", "publisher": "IETF / RFC Editor",
        "url": "https://www.rfc-editor.org/rfc/rfc8610", "published_date": "2019-06",
        "doc_status": "Standards Track", "license": "IETF Trust Simplified BSD License (RFC 5378 / TLP)",
        "section_used": "Schema notation for CBOR and JSON data structures", "accessed_at": "2026-12-29",
    },
    "IETF_RFC_5321": {
        "title": "RFC 5321: Simple Mail Transfer Protocol (SMTP)", "publisher": "IETF / RFC Editor",
        "url": "https://www.rfc-editor.org/rfc/rfc5321", "published_date": "2008-10",
        "doc_status": "Draft Standard (obsoletes RFC 2821)", "license": "IETF Trust Simplified BSD License (RFC 5378 / TLP)",
        "section_used": "EHLO, MAIL FROM, RCPT TO, DATA, 250/4xx/5xx reply codes", "accessed_at": "2026-12-29",
    },
    "SPDX_3_0_1": {
        "title": "SPDX Specification v3.0.1", "publisher": "Linux Foundation / SPDX Project",
        "url": "https://spdx.github.io/spdx-spec/v3.0.1/", "published_date": "2024-12",
        "doc_status": "Stable Specification (v3.0.1)", "license": "CC-BY-3.0 (Open Specification Metadata)",
        "section_used": "SBOM profiles (Core, Software, Licensing, Security, Build)", "accessed_at": "2026-12-29",
    },
    "CYCLONEDX_1_6": {
        "title": "OWASP CycloneDX v1.6 (ECMA-424)", "publisher": "OWASP Foundation / Ecma International",
        "url": "https://cyclonedx.org/specification/overview/", "published_date": "2024-04-09",
        "doc_status": "Standard (v1.6 / ECMA-424)", "license": "Apache-2.0",
        "section_used": "SBOM, CBOM (cryptography BOM), ML-BOM, VEX vulnerability exploitability", "accessed_at": "2026-12-29",
    },
    "UNICODE_UAX_9": {
        "title": "UAX #9: Unicode Bidirectional Algorithm (Unicode 18.0.0)", "publisher": "Unicode Consortium",
        "url": "https://www.unicode.org/reports/tr9/", "published_date": "2026-09-16",
        "doc_status": "Unicode Standard Annex (Pinned to v18.0.0)", "license": "Unicode License v3",
        "section_used": "RTL/LTR display ordering, bidi isolate controls, Trojan Source risk", "accessed_at": "2026-12-29",
    },
    "ZYRQUEN_INTERNAL_LIVE_REPO": {
        "title": "ZYRQUEN Live TOOL_REGISTRY (server/workflowEngine.ts)", "publisher": "ZYRQUEN Repo (read-only)",
        "url": "repo://server/workflowEngine.ts", "published_date": "2026-12-29",
        "doc_status": "Internal Live Contract", "license": "Repository-Internal (Read-Only Probe)",
        "section_used": "TOOL_REGISTRY (67 workspace.* tools)", "accessed_at": "2026-12-29",
    },
    "ZYRQUEN_SYNTHETIC_FORMAL": {
        "title": "ZYRQUEN M6.7 Original Synthetic Formal & SWE Tasks", "publisher": "ZYRQUEN M6.7 Research",
        "url": "repo://training/datasets/m6.7/", "published_date": "2026-12-29",
        "doc_status": "Original Synthetic (NEVER counted as SOURCE_FACT)", "license": "CC0-1.0",
        "section_used": "Deterministic Python 3.11 / isolated unittest tasks", "accessed_at": "2026-12-29",
    },
}

QUARANTINED_SOURCES: dict[str, dict[str, str]] = {
    "UNKNOWN_BLOG_NO_LICENSE": {"title": "Unattributed blog", "url": "unverified://blog", "license": "UNKNOWN", "doc_status": "UNATTRIBUTED"},
    "PROPRIETARY_PAYWALLED_TEXT": {"title": "Paywalled excerpt", "url": "restricted://paywall", "license": "ALL_RIGHTS_RESERVED", "doc_status": "RESTRICTED"},
    "SCRAPED_COMPETITION_COPY": {"title": "Unlicensed scrape", "url": "restricted://scrape", "license": "RESTRICTED", "doc_status": "CONTAMINATION_RISK"},
    "UNVERIFIED_SYNTHETIC_CLAIM": {"title": "Unverified claim", "url": "unverified://claim", "license": "UNVERIFIED", "doc_status": "NO_ORACLE"},
}
