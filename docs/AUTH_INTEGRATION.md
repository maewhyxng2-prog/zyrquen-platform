# Backend Identity Integration

The API verifies OIDC JWTs against a remote JWKS. It does not create users, issue tokens, or trust client-side identity assertions.

## Required environment
- `ZYRQUEN_AUTH_JWKS_URL`: HTTPS URL of the identity provider's JWKS document.
- `ZYRQUEN_AUTH_ISSUER`: exact expected JWT issuer.
- `ZYRQUEN_AUTH_AUDIENCE`: exact API audience.
- `ZYRQUEN_AUTH_ADMIN_ROLE_CLAIM`: optional roles claim (default `roles`).
- `ZYRQUEN_AUTH_ADMIN_ROLE_VALUE`: optional exact Admin role (default `admin`).

Production rejects non-HTTPS JWKS URLs. Tokens must be Bearer JWTs signed with RS256 or ES256, match issuer and audience, be time-valid, and include a subject.

## Current boundary
- `GET /api/auth/status` reports configuration completeness, not provider reachability.
- `GET /api/auth/me` returns the verified subject and Admin-role boolean, never the token.
- `GET /api/auth/admin-check` proves the configured Admin role on a valid token.
- Authenticated Session persistence, Admin decision storage, one-time grant issuance and Worker dispatch are implemented in the control-plane code.
- Production still requires real OIDC provider configuration, a PostgreSQL service, a private HTTPS Worker endpoint, matching service/grant secrets, a digest-pinned executor image, gVisor and verified host disk quotas. Until those dependencies report healthy, execution remains BLOCKED.
- `approved:true` is returned only after a real Admin `APPROVED` decision; `executionAllowed:false` remains until the owner consumes the matching one-time grant.

Use values from the actual identity provider's OIDC metadata; never use placeholders.
