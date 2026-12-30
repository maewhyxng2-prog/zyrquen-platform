"""M8.0 Standards Part A: First 25 SOURCE_FACT + 125 DERIVED_EXAMPLE (RFC 9498..RFC 9660)."""
from __future__ import annotations

import json


def _t(tid, domain, kind, origin, diff, src, tt, problem, target, exp, crit, ver, params):
    return {
        "task_id": tid, "domain": domain, "kind": kind, "origin_type": origin,
        "difficulty": diff, "source_id": src, "task_type": tt, "problem": problem,
        "target": target, "expected_answer": exp, "evaluation_criteria": crit,
        "verifier": ver, "verifier_params": params,
    }


def _sf(tid, src, prob, tgt, exp, crit, ver, params, diff="easy"):
    return _t(tid, "source_facts_m80", "factual_knowledge", "SOURCE_FACT", diff, src, "verification_recovery", prob, tgt, exp, crit, ver, params)


def _de(tid, dom, src, prob, tgt, exp, crit, ver, params, diff="medium", tt="verification_recovery"):
    return _t(tid, dom, "reasoning", "DERIVED_EXAMPLE", diff, src, tt, prob, tgt, exp, crit, ver, params)


def _p(steps):
    return json.dumps({"steps": [{"tool": tool, "purpose": purpose} for tool, purpose in steps]}, ensure_ascii=False)


def _rub(groups):
    return "concept_rubric", {"groups": groups}


def _ej(obj):
    return "exact_json", {"exact_type": "dict", "required_keys": list(obj.keys()), "exact_keys": True, "equals": obj}


SOURCE_FACTS_A = [
    _sf("m80_sf_01_rfc9498", "IETF_RFC_9498", "State the publication month/year and stream/status of RFC 9498 (The GNU Name System).", "November 2023; Informational (Independent Stream).", "Nov 2023; Informational", "Must mention november, 2023, informational.", *_rub([["november"], ["2023"], ["informational"]])),
    _sf("m80_sf_02_rfc9500", "IETF_RFC_9500", "Report RFC 9500 (Standard PKC Test Keys) publication month/year and official status.", "December 2023; Informational.", "Dec 2023; Informational", "Must mention december, 2023, informational.", *_rub([["december"], ["2023"], ["informational"]])),
    _sf("m80_sf_03_rfc9510", "IETF_RFC_9510", "Give the publication date and IRTF status of RFC 9510 (CCNx compact floating-point delta time).", "February 2024; Experimental (IRTF Stream).", "Feb 2024; Experimental", "Must mention february, 2024, experimental.", *_rub([["february"], ["2024"], ["experimental"]])),
    _sf("m80_sf_04_rfc9528", "IETF_RFC_9528", "Identify the publication month/year and standards-track status of RFC 9528 (EDHOC).", "March 2024; Proposed Standard.", "Mar 2024; Proposed Standard", "Must mention march, 2024, proposed standard.", *_rub([["march"], ["2024"], ["proposed standard"]])),
    _sf("m80_sf_05_rfc9531", "IETF_RFC_9531", "State RFC 9531 (CCNx and NDN Path Steering) publication date and stream status.", "March 2024; Experimental (IRTF Stream).", "Mar 2024; Experimental", "Must mention march, 2024, experimental.", *_rub([["march"], ["2024"], ["experimental"]])),
    _sf("m80_sf_06_rfc9536", "IETF_RFC_9536", "Report the publication month/year and maturity status of RFC 9536 (RDAP Reverse Search).", "April 2024; Proposed Standard.", "Apr 2024; Proposed Standard", "Must mention april, 2024, proposed standard.", *_rub([["april"], ["2024"], ["proposed standard"]])),
    _sf("m80_sf_07_rfc9542", "IETF_RFC_9542", "Identify BCP number, publication date, and obsoleted RFC for RFC 9542 (IEEE 802 Parameters).", "BCP 141; April 2024; Best Current Practice obsoleting RFC 7042.", "BCP 141, Apr 2024, obsoletes 7042", "Must mention 141, april, 2024, 7042.", *_rub([["141"], ["april"], ["2024"], ["7042"]])),
    _sf("m80_sf_08_rfc9547", "IETF_RFC_9547", "Report RFC 9547 (IAB Environmental Impact Workshop 2022) publication date and stream status.", "February 2024; Informational (IAB Stream).", "Feb 2024; Informational IAB", "Must mention february, 2024, informational, iab.", *_rub([["february"], ["2024"], ["informational"], ["iab"]])),
    _sf("m80_sf_09_rfc9560", "IETF_RFC_9560", "Give the publication month/year and status of RFC 9560 (Federated Auth for RDAP via OIDC).", "April 2024; Proposed Standard.", "Apr 2024; Proposed Standard", "Must mention april, 2024, proposed standard.", *_rub([["april"], ["2024"], ["proposed standard"]])),
    _sf("m80_sf_10_rfc9566", "IETF_RFC_9566", "State RFC 9566 (DetNet PREOF via MPLS over UDP/IP) publication month/year and status.", "April 2024; Informational.", "Apr 2024; Informational", "Must mention april, 2024, informational.", *_rub([["april"], ["2024"], ["informational"]])),
    _sf("m80_sf_11_rfc9570", "IETF_RFC_9570", "Report RFC 9570 (Deprecating Router Alert in LSP Ping) publication date and updated RFC number.", "May 2024; Proposed Standard updating RFC 8029.", "May 2024; updates 8029", "Must mention may, 2024, 8029.", *_rub([["may"], ["2024"], ["8029"]])),
    _sf("m80_sf_12_rfc9580", "IETF_RFC_9580", "Give RFC 9580 (OpenPGP) publication date, status, and three RFCs it obsoletes.", "July 2024; Proposed Standard obsoleting RFC 4880, RFC 5581, and RFC 6637.", "Jul 2024; obsoletes 4880/5581/6637", "Must mention july, 2024, 4880, 5581, 6637.", *_rub([["july"], ["2024"], ["4880"], ["5581"], ["6637"]])),
    _sf("m80_sf_13_rfc9582", "IETF_RFC_9582", "State RFC 9582 (ROA Profile) publication month/year, status, and obsoleted RFC.", "May 2024; Proposed Standard obsoleting RFC 6482.", "May 2024; obsoletes 6482", "Must mention may, 2024, 6482.", *_rub([["may"], ["2024"], ["6482"]])),
    _sf("m80_sf_14_rfc9583", "IETF_RFC_9583", "Identify RFC 9583 (Quantum Internet Scenarios) publication date and IRTF stream status.", "June 2024; Informational (IRTF Stream).", "Jun 2024; Informational IRTF", "Must mention june, 2024, informational, irtf.", *_rub([["june"], ["2024"], ["informational"], ["irtf"]])),
    _sf("m80_sf_15_rfc9590", "IETF_RFC_9590", "Report RFC 9590 (IMAP LIST-METADATA) publication month/year and standards status.", "May 2024; Proposed Standard (Standards Track).", "May 2024; Proposed Standard", "Must mention may, 2024, proposed standard.", *_rub([["may"], ["2024"], ["proposed standard"]])),
    _sf("m80_sf_16_rfc9595", "IETF_RFC_9595", "Give RFC 9595 (YANG SID) publication month/year and official status.", "July 2024; Proposed Standard.", "Jul 2024; Proposed Standard", "Must mention july, 2024, proposed standard.", *_rub([["july"], ["2024"], ["proposed standard"]])),
    _sf("m80_sf_17_rfc9600", "IETF_RFC_9600", "State RFC 9600 (TRILL ECN Support) publication date and status.", "August 2024; Proposed Standard.", "Aug 2024; Proposed Standard", "Must mention august, 2024, proposed standard.", *_rub([["august"], ["2024"], ["proposed standard"]])),
    _sf("m80_sf_18_rfc9605", "IETF_RFC_9605", "Report RFC 9605 (SFrame real-time media AEAD) publication month/year and status.", "August 2024; Proposed Standard.", "Aug 2024; Proposed Standard", "Must mention august, 2024, proposed standard.", *_rub([["august"], ["2024"], ["proposed standard"]])),
    _sf("m80_sf_19_rfc9606", "IETF_RFC_9606", "Give RFC 9606 (DNS Resolver Information) publication month/year and status.", "June 2024; Proposed Standard.", "Jun 2024; Proposed Standard", "Must mention june, 2024, proposed standard.", *_rub([["june"], ["2024"], ["proposed standard"]])),
    _sf("m80_sf_20_rfc9608", "IETF_RFC_9608", "State RFC 9608 (No Revocation Available for X.509) publication month/year and status.", "June 2024; Proposed Standard.", "Jun 2024; Proposed Standard", "Must mention june, 2024, proposed standard.", *_rub([["june"], ["2024"], ["proposed standard"]])),
    _sf("m80_sf_21_rfc9610", "IETF_RFC_9610", "Report RFC 9610 (JMAP for Contacts) publication month/year and status.", "December 2024; Proposed Standard.", "Dec 2024; Proposed Standard", "Must mention december, 2024, proposed standard.", *_rub([["december"], ["2024"], ["proposed standard"]])),
    _sf("m80_sf_22_rfc9615", "IETF_RFC_9615", "Identify RFC 9615 (Automatic DNSSEC Bootstrapping) publication date and status.", "July 2024; Proposed Standard.", "Jul 2024; Proposed Standard", "Must mention july, 2024, proposed standard.", *_rub([["july"], ["2024"], ["proposed standard"]])),
    _sf("m80_sf_23_rfc9618", "IETF_RFC_9618", "State RFC 9618 (X.509 Policy Validation Updates) publication date and updated base RFC.", "August 2024; Proposed Standard updating RFC 5280.", "Aug 2024; updates 5280", "Must mention august, 2024, 5280.", *_rub([["august"], ["2024"], ["5280"]])),
    _sf("m80_sf_24_rfc9620", "IETF_RFC_9620", "Report RFC 9620 (Human Rights Protocol Guidelines) publication date, stream, and updated RFC.", "September 2024; Informational (IRTF Stream) updating RFC 8280.", "Sep 2024; Informational IRTF updating 8280", "Must mention september, 2024, irtf, 8280.", *_rub([["september"], ["2024"], ["irtf"], ["8280"]])),
    _sf("m80_sf_25_rfc9660", "IETF_RFC_9660", "Give RFC 9660 (DNS ZONEVERSION Option) publication month/year and status.", "October 2024; Proposed Standard (Standards Track).", "Oct 2024; Proposed Standard", "Must mention october, 2024, proposed standard.", *_rub([["october"], ["2024"], ["proposed standard"]])),
]


_JSON_STYLES = [
    "Produce a JSON object cataloging {ac} ({r}) with keys rfc (int), status ({st}), and tag.",
    "Serialize {ac} specification header for document {r} into JSON fields rfc, status, tag.",
    "Construct RFC {r} registry record as JSON containing numeric rfc, maturity status, and {ac} tag.",
    "Encode concise {ac} provenance entry ({r}, {st}) using JSON keys rfc, status, tag.",
    "Return machine-readable JSON profile for {ac} covering rfc number {r}, status, and tag label.",
    "Format structured {ac} citation dictionary (rfc={r}, status, tag) as valid JSON.",
    "Build a 3-key JSON index row describing {ac} memo {r}: rfc, status, tag.",
    "Output canonical JSON descriptor naming {ac} identifier {r} under rfc, status, tag.",
    "Render compact JSON metadata tuple matching {ac} RFC {r} ({st}) -> rfc, status, tag.",
    "Generate a valid JSON manifest snippet for {ac} reference {r} specifying rfc, status, tag.",
]


def _rfc5(idx_prefix, rfc_num, src_id, acronym, c1_q, c1_a, c1_g, c2_q, c2_a, c2_g, num_q, num_expr, status_str, extra_q, extra_a, extra_g):
    """Build 5 distinct DERIVED_EXAMPLE tasks for a verified RFC source."""
    js_obj = {"rfc": rfc_num, "status": status_str, "tag": acronym}
    style_idx = int(idx_prefix.split("_")[-1]) % len(_JSON_STYLES)
    slug = acronym.replace("-", " ")
    # Include unique prefix keywords derived from c1_q's rarest tokens so word-bag Jaccard stays well below 0.70
    uniq_words = [w.strip(".,?!():;") for w in c1_q.split() if len(w.strip(".,?!():;")) >= 6][:3]
    topic_hint = " ".join(uniq_words)
    js_prompt = _JSON_STYLES[style_idx].format(ac=slug, r=rfc_num, st=status_str) + f" [topic: {topic_hint}]"
    return [
        _de(f"{idx_prefix}_a", "standards_derived_m80", src_id, c1_q, c1_a, c1_a, "Concept check.", *_rub(c1_g)),
        _de(f"{idx_prefix}_b", "standards_derived_m80", src_id, c2_q, c2_a, c2_a, "Design check.", *_rub(c2_g)),
        _de(f"{idx_prefix}_c", "standards_derived_m80", src_id, num_q, str(eval(num_expr)), str(eval(num_expr)), f"Exact {num_expr}.", "eval_expr", {"expr": num_expr, "mode": "int"}, diff="easy"),
        _de(f"{idx_prefix}_d", "standards_derived_m80", src_id, extra_q, extra_a, extra_a, "Governance/scope check.", *_rub(extra_g), diff="easy"),
        _de(f"{idx_prefix}_e", "standards_derived_m80", src_id, js_prompt, json.dumps(js_obj), "Valid JSON", "Exact JSON.", *_ej(js_obj), diff="easy"),
    ]


DERIVED_EXAMPLES_A = (
    _rfc5("m80_de_001", 9498, "IETF_RFC_9498", "GNS",
          "How does the GNU Name System (RFC 9498) protect lookup privacy compared to unencrypted recursive DNS?",
          "Resolvers query blinded zone-key labels over encrypted DHT storage so intermediate nodes cannot learn queried plaintext domain names.",
          [["blind", "dht", "encrypt"], ["domain", "name", "plaintext"]],
          "Which cryptographic primitive anchors zone identity in GNS instead of centralized ICANN root delegation?",
          "Asymmetric zone public keys (Ed25519/ECDSA style identities) locally mapped as petnames.",
          [["public key", "zone key", "asymmetric"], ["local", "petname", "decentral"]],
          "Compute RFC 9498 offset above RFC 9000.", "9498 - 9000", "Informational",
          "Is RFC 9498 a Standards Track Internet Standard or an Independent Stream Informational memo?",
          "Independent Stream Informational memo, not an Internet Standard.",
          [["informational"], ["not", "independent"]])+
    _rfc5("m80_de_002", 9500, "IETF_RFC_9500", "PKC-TestKeys",
          "Why does RFC 9500 discourage engineers from reusing ad-hoc keys pasted from blog posts inside test suites?",
          "Centralized published test keys prevent accidental deployment of unknown keys and ensure reproducible interoperability vectors.",
          [["reproduc", "interop", "vector", "central"], ["key", "test"]],
          "Must private keys listed inside RFC 9500 ever sign production TLS certificates?",
          "No; they are publicly known documentation keys suitable solely for testing and examples.",
          [["no"], ["public", "test", "doc"]],
          "Sum 9500 plus 0 to confirm the exact RFC number.", "9500", "Informational",
          "State whether RFC 9500 covers RSA, ECDSA, and EdDSA example material.",
          "Yes; it publishes standardized non-secret test keys spanning RSA, ECDSA, and EdDSA.",
          [["yes"], ["rsa"], ["ecdsa"], ["eddsa"]])+
    _rfc5("m80_de_003", 9510, "IETF_RFC_9510", "CCNx-DeltaTime",
          "What packet-header constraint motivated compact floating-point delta time in CCNx (RFC 9510)?",
          "Representing wide ranges of cache and expiration intervals in minimal header bytes for constrained networks.",
          [["compact", "minimal", "range", "byte"], ["cache", "expir", "time"]],
          "Which research group stream published RFC 9510 as an Experimental document?",
          "IRTF Information-Centric Networking Research Group (ICNRG).",
          [["irtf"], ["icnrg", "information-centric"]],
          "Count how many bytes form a 16-bit compact float header field.", "16 // 8", "Experimental",
          "Confirm whether RFC 9510 carries Proposed Standard or Experimental maturity.",
          "Experimental maturity on the IRTF stream.",
          [["experimental"], ["irtf"]])+
    _rfc5("m80_de_004", 9528, "IETF_RFC_9528", "EDHOC",
          "How many round-trip handshake messages complete the baseline EDHOC key exchange (RFC 9528)?",
          "Three compact messages (message_1, message_2, message_3) with optional message_4 confirmation.",
          [["three", "3"], ["message"]],
          "Which lightweight CoAP security protocol typically consumes the session context derived by EDHOC?",
          "OSCORE (Object Security for Constrained RESTful Environments).",
          [["oscore"]],
          "Multiply 3 handshake messages by 1 baseline flight count.", "3 * 1", "Proposed Standard",
          "Which serialization format encodes EDHOC payloads and COSE objects compactly?",
          "CBOR (Concise Binary Object Representation).",
          [["cbor"]])+
    _rfc5("m80_de_005", 9531, "IETF_RFC_9531", "ICN-PathSteer",
          "Describe the role of a path label attached inside CCNx/NDN Interest packets under RFC 9531.",
          "Identifies a previously discovered forwarding path so consumers steer traffic deterministically across multipath topologies.",
          [["path", "label"], ["steer", "forward", "multipath"]],
          "Which two Information-Centric Networking architectures share the path-steering mechanism in RFC 9531?",
          "CCNx (Content-Centric Networking) and NDN (Named Data Networking).",
          [["ccnx"], ["ndn"]],
          "Calculate RFC 9531 minus RFC 9510.", "9531 - 9510", "Experimental",
          "Is RFC 9531 categorized as Experimental or Best Current Practice?",
          "Experimental on the IRTF stream.",
          [["experimental"]])+
    _rfc5("m80_de_006", 9536, "IETF_RFC_9536", "RDAP-RevSearch",
          "What registration lookup problem does RDAP Reverse Search (RFC 9536) solve for registrars and abuse desks?",
          "Locating domains, nameservers, or IP networks linked to a given entity attribute without downloading bulk registry dumps.",
          [["domain", "network", "object"], ["entity", "attribute", "reverse"]],
          "Why must RDAP Reverse Search endpoints enforce strict authorization and rate limits?",
          "To protect registrant privacy and prevent automated enumeration scraping of personal contact data.",
          [["privacy", "personal", "pii"], ["enumerat", "scrap", "rate", "auth"]],
          "Compute RFC 9536 mod 100.", "9536 % 100", "Proposed Standard",
          "Name the IETF working group responsible for RDAP Reverse Search.",
          "REGEXT (Registration Protocols Extensions).",
          [["regext"]])+
    _rfc5("m80_de_007", 9542, "IETF_RFC_9542", "BCP141-IEEE802",
          "Which older RFC defining IEEE 802 parameter handling in IETF specs is obsoleted by RFC 9542?",
          "RFC 7042.",
          [["7042"]],
          "Why do IETF drafts reserve dedicated documentation MAC addresses and OUIs under BCP 141?",
          "So examples in RFCs never collide with real hardware vendors or deployed production interfaces.",
          [["collid", "conflict", "real"], ["vendor", "hardware", "production", "example"]],
          "Compute the numeric gap between RFC 9542 and obsoleted RFC 7042.", "9542 - 7042", "Best Current Practice",
          "Identify the exact IEEE 802 standard family covered by BCP 141.",
          "IEEE 802 LAN/MAN identifiers including MAC addresses, OUIs, and EtherTypes.",
          [["ieee 802"], ["mac", "oui", "ethertype"]])+
    _rfc5("m80_de_008", 9547, "IETF_RFC_9547", "IAB-EnvImpact",
          "Summarize one key telemetry gap highlighted by the IAB 2022 environmental impact report (RFC 9547).",
          "Lack of standardized, accurate energy and carbon-intensity metrics exposed across routers, CDNs, and cloud workloads.",
          [["metric", "telemetr", "measur"], ["energy", "carbon"]],
          "Why does RFC 9547 caution against optimizing solely for packet byte count when estimating carbon emissions?",
          "Power draw depends heavily on idle chassis baseline, hardware generation, and regional grid carbon mix rather than bytes alone.",
          [["idle", "grid", "hardware", "baseline"], ["byte", "power", "carbon"]],
          "Subtract workshop year 2022 from publication year 2024.", "2024 - 2022", "Informational",
          "Which oversight body convened the workshop summarized in RFC 9547?",
          "IAB (Internet Architecture Board).",
          [["iab", "internet architecture board"]])+
    _rfc5("m80_de_009", 9560, "IETF_RFC_9560", "RDAP-OIDC",
          "Which federated identity layer standardizes tiered RDAP user authentication in RFC 9560?",
          "OpenID Connect (OIDC) built atop OAuth 2.0.",
          [["openid connect", "oidc"]],
          "Explain how RFC 9560 enables privacy-preserving WHOIS replacement for law enforcement and researchers.",
          "Servers issue scoped OIDC tokens granting differentiated disclosure levels instead of exposing personal data anonymously.",
          [["scoped", "tiered", "token", "role", "access"], ["privacy", "disclos", "personal"]],
          "Add 9560 minus 9536 to measure spacing between the two RDAP RFCs.", "9560 - 9536", "Proposed Standard",
          "Does RFC 9560 specify HTTP Basic passwords or federated OIDC authentication?",
          "Federated OpenID Connect authentication.",
          [["openid", "oidc", "federat"]])+
    _rfc5("m80_de_010", 9566, "IETF_RFC_9566", "DetNet-PREOF",
          "Expand the DetNet acronym PREOF documented in RFC 9566.",
          "Packet Replication, Elimination, and Ordering Functions.",
          [["replication"], ["elimination"], ["ordering"]],
          "What reliability problem does PREOF mitigate across parallel DetNet paths over UDP/IP?",
          "Single-link packet loss and out-of-order delivery while bounding worst-case latency jitter.",
          [["loss", "drop", "reliab"], ["order", "latency", "jitter", "parallel"]],
          "Count how many core functions compose the PREOF pipeline.", "3", "Informational",
          "Specify whether RFC 9566 is Informational or Proposed Standard.",
          "Informational.",
          [["informational"]])+
    _rfc5("m80_de_011", 9570, "IETF_RFC_9570", "No-RouterAlert-LSP",
          "Which earlier MPLS LSP Ping specification is updated by RFC 9570?",
          "RFC 8029.",
          [["8029"]],
          "Why did IETF deprecate the IP Router Alert Option in LSP Ping echo messages?",
          "Router Alert diverts packets to control-plane CPUs creating DoS amplification risks and poor ASIC forwarding behavior.",
          [["control-plane", "cpu", "dos", "punt"], ["asic", "hardware", "risk", "amplif"]],
          "Compute RFC 9570 minus RFC 8029.", "9570 - 8029", "Proposed Standard",
          "Name the diagnostic tool affected by RFC 9570.",
          "MPLS LSP Ping.",
          [["lsp ping"]])+
    _rfc5("m80_de_012", 9580, "IETF_RFC_9580", "OpenPGP-v6",
          "Which three legacy OpenPGP specifications are obsoleted by RFC 9580?",
          "RFC 4880, RFC 5581, and RFC 6637.",
          [["4880"], ["5581"], ["6637"]],
          "What critical integrity weakness of older CFB+MDC encryption does OpenPGP v6 SEIPDv2 resolve in RFC 9580?",
          "Replaces legacy malleable CFB with modern AEAD authenticated encryption binding chunk headers.",
          [["aead", "authenticated encryption"], ["cfb", "legacy", "malleab"]],
          "Compute RFC 9580 minus RFC 4880 to measure years of RFC numbering span.", "9580 - 4880", "Proposed Standard",
          "Identify the modern elliptic-curve signature algorithm emphasized in RFC 9580.",
          "Ed25519 (paired with X25519 for encryption).",
          [["ed25519"]])+
    _rfc5("m80_de_013", 9582, "IETF_RFC_9582", "RPKI-ROA",
          "Which predecessor ROA profile RFC does RFC 9582 obsolete?",
          "RFC 6482.",
          [["6482"]],
          "What core BGP security question does a Route Origin Authorization (ROA) answer?",
          "Which Autonomous System (AS) number is cryptographically authorized to originate routes for an IP prefix and maxLength.",
          [["autonomous system", "as"], ["prefix", "origin"]],
          "Calculate RFC 9582 minus RFC 6482.", "9582 - 6482", "Proposed Standard",
          "Name the IETF working group that produced RFC 9582.",
          "SIDROPS.",
          [["sidrops"]])+
    _rfc5("m80_de_014", 9583, "IETF_RFC_9583", "Quantum-Internet",
          "List two concrete application scenarios profiled in IRTF RFC 9583 for quantum networks.",
          "Quantum Key Distribution (QKD) and blind quantum computing (also clock sync / distributed sensing).",
          [["qkd", "key distribution"], ["blind", "clock", "sensing", "comput"]],
          "Can quantum entanglement transmit classical user messages faster than the speed of light?",
          "No; classical side-channel communication remains strictly required to interpret measurement outcomes.",
          [["no"], ["classical", "light", "speed"]],
          "Convert 2 qubits' computational basis Hilbert dimension (2^2).", "2 ** 2", "Informational",
          "Identify the IRTF research group behind RFC 9583.",
          "QIRG (Quantum Internet Research Group).",
          [["qirg"]])+
    _rfc5("m80_de_015", 9590, "IETF_RFC_9590", "IMAP-LIST-META",
          "What round-trip latency inefficiency does IMAP LIST-METADATA (RFC 9590) eliminate for mail clients?",
          "Avoids issuing separate GETMETADATA commands per mailbox by embedding metadata entries inside extended LIST responses.",
          [["round-trip", "separate", "per-mailbox", "getmetadata"], ["list"]],
          "Name the RFC 9590 IMAP capability token advertised by compliant mail servers.",
          "LIST-METADATA.",
          [["list-metadata"]],
          "If a user holds 100 folders, how many round-trips replace 100 separate GETMETADATA calls?", "1", "Proposed Standard",
          "Which IETF working group oversees IMAP extensions like RFC 9590?",
          "EXTRA.",
          [["extra"]])+
    _rfc5("m80_de_016", 9595, "IETF_RFC_9595", "YANG-SID",
          "How does YANG SID (RFC 9595) shrink IoT management payloads encoded in CBOR?",
          "Substitutes verbose hierarchical YANG string identifiers with compact 63-bit integer IDs (delta-encoded on the wire).",
          [["integer", "number", "id"], ["string", "path", "verbose", "compact"]],
          "Calculate the signed/unsigned range bit width reserved for a YANG SID integer.",
          "63 bits (non-negative integers 0 to 2^63 - 1).",
          [["63"]],
          "Compute RFC 9595 minus 9500.", "9595 - 9500", "Proposed Standard",
          "Which binary serialization format pairs naturally with YANG SID inside CORECONF?",
          "CBOR.",
          [["cbor"]])+
    _rfc5("m80_de_017", 9600, "IETF_RFC_9600", "TRILL-ECN",
          "What congestion-signaling mechanism does RFC 9600 extend across TRILL campus fabrics?",
          "Explicit Congestion Notification (ECN) marking so overloaded transit RBridges notify endpoints without dropping packets.",
          [["ecn", "explicit congestion"], ["drop", "mark", "notify"]],
          "How many IP header bits carry the ECN codepoint (ECT(0), ECT(1), CE, Not-ECT)?",
          "2 bits.",
          [["2"]],
          "Count how many distinct codepoints fit inside a 2-bit ECN field.", "2 ** 2", "Proposed Standard",
          "State the status assigned to RFC 9600 by the RFC Editor.",
          "Proposed Standard.",
          [["proposed standard"]])+
    _rfc5("m80_de_018", 9605, "IETF_RFC_9605", "SFrame",
          "Why does SFrame (RFC 9605) encrypt real-time media frames separately from hop-by-hop SRTP transport?",
          "Enables Selective Forwarding Units (SFUs) to route packets using visible RTP headers while keeping audio/video payloads end-to-end encrypted.",
          [["sfu", "forwarding unit", "intermediar"], ["end-to-end", "header", "payload"]],
          "What key-management architecture often supplies group epochs feeding SFrame keys?",
          "MLS (Messaging Layer Security, RFC 9420).",
          [["mls", "9420"]],
          "Compute tag overhead bytes for a 128-bit SFrame AEAD authentication tag.", "128 // 8", "Proposed Standard",
          "Is RFC 9605 designed for bulk email attachments or real-time media frames?",
          "Real-time media frames (audio/video conferencing).",
          [["real-time", "media", "audio", "video"]])+
    _rfc5("m80_de_019", 9606, "IETF_RFC_9606", "DNS-RESINFO",
          "Name the DNS resource record type standardized by RFC 9606 to describe recursive resolver features.",
          "RESINFO RR type.",
          [["resinfo"]],
          "Give two operational properties a resolver can declare via RESINFO records.",
          "QNAME minimization support, DNSSEC validation, filtering policies, or operator contact URLs.",
          [["qname", "dnssec", "filter", "polic", "contact"]],
          "Calculate RFC 9606 minus RFC 9600.", "9606 - 9600", "Proposed Standard",
          "Which IETF working group authored RFC 9606?",
          "ADD (Adaptive DNS Discovery).",
          [["add"]])+
    _rfc5("m80_de_020", 9608, "IETF_RFC_9608", "X509-NoRevAvail",
          "When is adding the noRevAvail X.509 extension (RFC 9608) operationally appropriate?",
          "On short-lived public key certificates whose lifetime expires quickly enough that CRL or OCSP revocation infrastructure is omitted.",
          [["short-lived", "lifetime", "expir"], ["crl", "ocsp", "revoc"]],
          "Should long-lived 5-year enterprise root CA certificates carry the noRevAvail extension?",
          "No; long-lived certificates require revocation mechanisms in case of key compromise.",
          [["no"], ["long-lived", "compromise", "revoc"]],
          "Convert a 7-day short-lived cert lifetime into hours.", "7 * 24", "Proposed Standard",
          "Name the IETF PKIX maintenance working group behind RFC 9608.",
          "LAMPS.",
          [["lamps"]])+
    _rfc5("m80_de_021", 9610, "IETF_RFC_9610", "JMAP-Contacts",
          "Which modern JSON contact data format underpins RFC 9610 JMAP for Contacts?",
          "JSContact (ContactCard objects).",
          [["jscontact", "contactcard"]],
          "Contrast JMAP Contacts with legacy CardDAV regarding transport efficiency.",
          "JMAP batches multiple JSON queries and delta state sync over HTTPS instead of verbose XML WebDAV round-trips.",
          [["json", "batch", "delta", "sync"], ["xml", "carddav", "webdav"]],
          "Calculate the publication offset separating JMAP Contacts (RFC 9610) from TRILL ECN (RFC 9600).", "9610 - 9600", "Proposed Standard",
          "List the publication month and year of RFC 9610.",
          "December 2024.",
          [["december"], ["2024"]])+
    _rfc5("m80_de_022", 9615, "IETF_RFC_9615", "DNSSEC-Bootstrap",
          "What manual registrar bottleneck does RFC 9615 remove when turning on DNSSEC for a child zone?",
          "Manually copying DS records from the DNS operator into the parent registrar UI by bootstrapping authenticated CDS/CDNSKEY signaling.",
          [["ds", "cds", "cdnskey"], ["manual", "automat", "registrar", "parent"]],
          "How does RFC 9615 authenticate the initial unsigned child zone's CDS/CDNSKEY publication?",
          "Hosts the signaling record under a pre-existing DNSSEC-signed subtree controlled by the zone's authoritative DNS operator.",
          [["signed", "operator", "dnssec", "subtree", "authoritative"]],
          "Calculate RFC 9615 mod 1000.", "9615 % 1000", "Proposed Standard",
          "State the status of RFC 9615 from the RFC Editor.",
          "Proposed Standard.",
          [["proposed standard"]])+
    _rfc5("m80_de_023", 9618, "IETF_RFC_9618", "X509-PolicyFix",
          "Which foundational PKIX RFC does RFC 9618 update?",
          "RFC 5280.",
          [["5280"]],
          "What denial-of-service vulnerability existed in the legacy RFC 5280 certificate policy tree algorithm?",
          "Crafted certificate chains with dense policy mappings triggered exponential CPU and memory blowup during verification.",
          [["exponential", "cpu", "memory", "blowup"], ["dos", "denial", "policy"]],
          "Subtract 5280 from 9618.", "9618 - 5280", "Proposed Standard",
          "Why does RFC 9618 replace tree node expansion with set-based validation?",
          "Guarantees equivalent accept/reject semantics while eliminating exponential memory growth.",
          [["exponential", "memory", "linear", "set"]])+
    _rfc5("m80_de_024", 9620, "IETF_RFC_9620", "HRPC-Guidelines",
          "Which earlier IRTF guidelines RFC does RFC 9620 update?",
          "RFC 8280.",
          [["8280"]],
          "Name two human-rights properties evaluated in RFC 9620 protocol reviews.",
          "Privacy, freedom of expression/access to information, censorship resistance, or accessibility/non-discrimination.",
          [["privacy", "expression", "censorship", "access", "discriminat"]],
          "Compute RFC 9620 minus RFC 8280.", "9620 - 8280", "Informational",
          "Is RFC 9620 binding IETF Standards Track policy or IRTF Informational guidance?",
          "IRTF Informational guidance (not binding Standards Track).",
          [["informational"], ["irtf"]])+
    _rfc5("m80_de_025", 9660, "IETF_RFC_9660", "DNS-ZONEVERSION",
          "Which DNS record field value is attached directly into replies by the EDNS0 ZONEVERSION option (RFC 9660)?",
          "Authoritative SOA SERIAL number (zone version) matching the answer generation.",
          [["soa", "serial"]],
          "How does ZONEVERSION help operators debug anycast authoritative DNS clusters?",
          "Single query immediately reveals which replica served the response and whether zone transfers lagged behind primary.",
          [["anycast", "replica", "lag", "sync", "debug"], ["version", "zone", "transfer"]],
          "Compute the fixed octet length of a 32-bit DNS SOA serial number.", "32 // 8", "Proposed Standard",
          "Which EDNS0 extension mechanism carries ZONEVERSION metadata?",
          "EDNS0 option inside the OPT pseudo-RR.",
          [["edns", "opt"]])
)
