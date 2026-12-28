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
- Session persistence, Admin decision storage, single-use execution grants and isolated workers are not implemented. Terminal approvals and execution remain BLOCKED and `approved:false`.

Use values from the actual identity provider's OIDC metadata; never use placeholders.
