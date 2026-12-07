# Security Policy

## Supported Versions

Security reports should target the current `main` branch. Pre-release branches and
historical tags are not covered unless maintainers explicitly identify a
supported release.

## Reporting a Vulnerability

Please report suspected vulnerabilities privately. Do not open a public GitHub
issue for a vulnerability or disclose sensitive details before the issue has
been addressed.

Use one of these channels:

1. Open a private vulnerability report through GitHub Security Advisories for
   this repository, if private vulnerability reporting is enabled.
2. If that channel is unavailable, contact the repository maintainers through
   the repository's GitHub profile and request a private reporting channel.

Include as much of the following information as is available:

- A description of the affected component and the expected and actual behavior.
- Reproduction steps or a minimal proof of concept.
- The commit, branch, or deployment affected.
- Relevant logs, configuration, or screenshots.
- Whether the report involves secret exposure, authentication, authorization,
  sandbox containment, supply-chain integrity, or data isolation.

Do not include credentials, API keys, personal data, or unrelated sensitive
information in a report.

## Response Process

Maintainers will acknowledge the report, validate it, and determine an
appropriate severity and remediation plan. Timelines depend on impact and
available evidence; no automatic security guarantee or service-level agreement
is implied by this policy.

For confirmed vulnerabilities, maintainers may coordinate a private fix,
create a security advisory, and publish an advisory and mitigation steps after
the fix is available.

## Safe-Handling Expectations

When investigating a vulnerability:

- Use only the minimum data and access necessary to reproduce it.
- Do not modify production data or disrupt availability.
- Do not access accounts, systems, or secrets that do not belong to you.
- Do not test path traversal, sandbox escapes, injection, or authentication
  bypass against systems outside the repository's authorized environments.

## Known Project Boundaries

Security features described by ZYRQUEN documentation are not proof that a
security control has been independently verified unless the relevant evidence
states that verification has passed.

Do not report or treat the absence of trained model weights, a blocked runtime,
or a documented `NOT RUN` / `PENDING` status as a vulnerability by itself.
