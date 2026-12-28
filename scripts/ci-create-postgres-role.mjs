import pg from 'pg';

const connectionString = process.env.DATABASE_ADMIN_URL;
if (!connectionString) throw new Error('DATABASE_ADMIN_URL is required');
const client = new pg.Client({ connectionString });
await client.connect();
try {
  await client.query("CREATE ROLE zyrquen_app LOGIN PASSWORD 'ci-only-secret'");
  await client.query('GRANT CONNECT ON DATABASE zyrquen_test TO zyrquen_app');
  await client.query('GRANT USAGE ON SCHEMA public TO zyrquen_app');
  await client.query('GRANT SELECT, INSERT ON terminal_sessions, terminal_approvals, terminal_audit TO zyrquen_app');
  await client.query('GRANT SELECT, INSERT, UPDATE ON terminal_execution_intents, terminal_execution_grants TO zyrquen_app');
  await client.query('GRANT SELECT, UPDATE ON terminal_audit_head TO zyrquen_app');
  await client.query('GRANT USAGE, SELECT ON SEQUENCE terminal_audit_id_seq TO zyrquen_app');
  await client.query('GRANT EXECUTE ON FUNCTION terminal_guard_intent_mutation() TO zyrquen_app');
  await client.query('GRANT EXECUTE ON FUNCTION terminal_guard_grant_mutation() TO zyrquen_app');
  await client.query('GRANT EXECUTE ON FUNCTION terminal_reject_mutation() TO zyrquen_app');
} finally {
  await client.end();
}
