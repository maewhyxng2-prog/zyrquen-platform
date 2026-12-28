# OpenAI Organization Safety Webhooks

The receiver is mounted at `POST /api/integrations/openai/webhooks` and must receive the original request bytes before JSON parsing. It verifies Standard Webhooks v1 signatures and a five-minute timestamp window, accepts only `safety.*` event types, and persists deliveries with a unique `webhook-id` key. Duplicate deliveries return HTTP 200 with `duplicate: true`.

Required Railway environment:
- `OPENAI_WEBHOOK_SECRET`: the signing secret returned once when the Organization webhook endpoint is created. Store it only as a Railway secret; never commit or paste it into chat.
- `DATABASE_URL`: runtime PostgreSQL connection.
- `DATABASE_MIGRATION_URL`: migration-owner PostgreSQL connection with permission to create the `openai_webhook_events` table and grant table privileges.
- `DATABASE_APP_ROLE`: exact PostgreSQL runtime role name; the migration connection grants this role `INSERT` only on the webhook table.

The webhook is an audit/notification intake only. It does not approve requests, grant execution, or trigger Worker actions. Responses always report `approved: false` and `executionAllowed: false`.

Do not register the Organization webhook until the receiver has been deployed and a real signed delivery has been verified. The endpoint creation response contains the signing secret only once.
