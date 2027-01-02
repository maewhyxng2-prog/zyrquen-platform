import { relations, sql } from 'drizzle-orm';
import {
  bigserial,
  boolean,
  char,
  check,
  index,
  integer,
  jsonb,
  pgTable,
  primaryKey,
  serial,
  text,
  timestamp,
  unique,
  uniqueIndex,
  uuid,
} from 'drizzle-orm/pg-core';

export const users = pgTable('users', {
  id: serial('id').primaryKey(),
  uid: text('uid').notNull().unique(),
  email: text('email').notNull(),
  createdAt: timestamp('created_at').defaultNow(),
  updatedAt: timestamp('updated_at').defaultNow(),
});

export const workspaceNotes = pgTable('workspace_notes', {
  id: serial('id').primaryKey(),
  userId: integer('user_id')
    .references(() => users.id, { onDelete: 'cascade' })
    .notNull(),
  title: text('title').notNull(),
  content: text('content').notNull().default(''),
  createdAt: timestamp('created_at').defaultNow(),
  updatedAt: timestamp('updated_at').defaultNow(),
});

export const usersRelations = relations(users, ({ many }) => ({
  notes: many(workspaceNotes),
}));

export const workspaceNotesRelations = relations(workspaceNotes, ({ one }) => ({
  author: one(users, {
    fields: [workspaceNotes.userId],
    references: [users.id],
  }),
}));

export const terminalSessions = pgTable(
  'terminal_sessions',
  {
    id: uuid('id').primaryKey(),
    ownerSubject: text('owner_subject').notNull(),
    workspaceProjectId: text('workspace_project_id'),
    state: text('state').notNull(),
    createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
    closedAt: timestamp('closed_at', { withTimezone: true }),
  },
  (table) => [
    index('terminal_sessions_owner_created').on(table.ownerSubject, table.createdAt.desc()),
    check('terminal_sessions_state_check', sql`${table.state} IN ('ACTIVE','CLOSED')`),
  ],
);

export const terminalApprovals = pgTable(
  'terminal_approvals',
  {
    id: uuid('id').primaryKey(),
    sessionId: uuid('session_id')
      .notNull()
      .references(() => terminalSessions.id),
    executionId: uuid('execution_id').notNull().unique(),
    workspaceProjectId: text('workspace_project_id').notNull(),
    commandSha256: char('command_sha256', { length: 64 }).notNull(),
    decision: text('decision').notNull(),
    decidedBy: text('decided_by').notNull(),
    reason: text('reason').notNull().default(''),
    createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
    expiresAt: timestamp('expires_at', { withTimezone: true }),
    consumedAt: timestamp('consumed_at', { withTimezone: true }),
  },
  (table) => [
    index('terminal_approvals_session').on(table.sessionId, table.createdAt.desc()),
    check('terminal_approvals_decision_check', sql`${table.decision} IN ('APPROVED','REJECTED')`),
  ],
);

export const terminalAudit = pgTable('terminal_audit', {
  id: bigserial('id', { mode: 'number' }).primaryKey(),
  eventId: uuid('event_id').notNull().unique(),
  actorSubject: text('actor_subject').notNull(),
  eventType: text('event_type').notNull(),
  targetId: text('target_id').notNull(),
  details: jsonb('details').notNull().default({}),
  previousHash: char('previous_hash', { length: 64 }).notNull(),
  eventHash: char('event_hash', { length: 64 }).notNull().unique(),
  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
  hashPayload: text('hash_payload'),
});

export const terminalAuditHead = pgTable(
  'terminal_audit_head',
  {
    singleton: boolean('singleton').primaryKey().default(true),
    lastHash: char('last_hash', { length: 64 }).notNull(),
  },
  (table) => [check('terminal_audit_head_singleton_check', sql`${table.singleton}`)],
);

export const workspaceProjects = pgTable(
  'workspace_projects',
  {
    id: text('id').notNull(),
    ownerSubject: text('owner_subject').notNull(),
    data: jsonb('data').notNull(),
    createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
    updatedAt: timestamp('updated_at', { withTimezone: true }).notNull().defaultNow(),
  },
  (table) => [
    primaryKey({ columns: [table.ownerSubject, table.id] }),
    index('workspace_projects_owner_updated').on(table.ownerSubject, table.updatedAt.desc()),
  ],
);

export const workspaceFiles = pgTable(
  'workspace_files',
  {
    id: text('id').notNull(),
    ownerSubject: text('owner_subject').notNull(),
    projectId: text('project_id').notNull(),
    data: jsonb('data').notNull(),
    createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
    updatedAt: timestamp('updated_at', { withTimezone: true }).notNull().defaultNow(),
  },
  (table) => [
    primaryKey({ columns: [table.ownerSubject, table.id] }),
    index('workspace_files_owner_project').on(table.ownerSubject, table.projectId, table.updatedAt.desc()),
  ],
);

export const workspaceActivities = pgTable(
  'workspace_activities',
  {
    id: text('id').notNull(),
    ownerSubject: text('owner_subject').notNull(),
    projectId: text('project_id'),
    data: jsonb('data').notNull(),
    createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
  },
  (table) => [
    primaryKey({ columns: [table.ownerSubject, table.id] }),
    index('workspace_activities_owner_created').on(table.ownerSubject, table.createdAt.desc()),
  ],
);

export const workspaceResources = pgTable(
  'workspace_resources',
  {
    id: text('id').notNull(),
    ownerSubject: text('owner_subject').notNull(),
    data: jsonb('data').notNull(),
    createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
    updatedAt: timestamp('updated_at', { withTimezone: true }).notNull().defaultNow(),
  },
  (table) => [
    primaryKey({ columns: [table.ownerSubject, table.id] }),
    index('workspace_resources_owner_updated').on(table.ownerSubject, table.updatedAt.desc()),
  ],
);

export const workspacePreferences = pgTable('workspace_preferences', {
  ownerSubject: text('owner_subject').primaryKey(),
  data: jsonb('data').notNull(),
  updatedAt: timestamp('updated_at', { withTimezone: true }).notNull().defaultNow(),
});

export const workflowRuns = pgTable(
  'workflow_runs',
  {
    id: uuid('id').primaryKey(),
    ownerSubject: text('owner_subject').notNull(),
    projectId: text('project_id').notNull(),
    goal: text('goal').notNull(),
    template: text('template').notNull(),
    state: text('state').notNull(),
    result: jsonb('result'),
    error: text('error'),
    idempotencyKey: text('idempotency_key'),
    createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
    updatedAt: timestamp('updated_at', { withTimezone: true }).notNull().defaultNow(),
  },
  (table) => [
    index('workflow_runs_owner_created').on(table.ownerSubject, table.createdAt.desc()),
    uniqueIndex('workflow_runs_owner_idempotency')
      .on(table.ownerSubject, table.idempotencyKey)
      .where(sql`${table.idempotencyKey} IS NOT NULL`),
  ],
);

export const workflowSteps = pgTable(
  'workflow_steps',
  {
    id: uuid('id').primaryKey(),
    runId: uuid('run_id')
      .notNull()
      .references(() => workflowRuns.id, { onDelete: 'cascade' }),
    ownerSubject: text('owner_subject').notNull(),
    stepKey: text('step_key').notNull(),
    title: text('title').notNull(),
    kind: text('kind').notNull(),
    toolName: text('tool_name'),
    input: jsonb('input').notNull().default({}),
    dependsOn: jsonb('depends_on').notNull().default([]),
    state: text('state').notNull().default('pending'),
    attempts: integer('attempts').notNull().default(0),
    output: jsonb('output'),
    error: text('error'),
    approvedBy: text('approved_by'),
    decidedAt: timestamp('decided_at', { withTimezone: true }),
    stepOrder: integer('step_order').notNull().default(0),
    leaseOwner: text('lease_owner'),
    leaseExpiresAt: timestamp('lease_expires_at', { withTimezone: true }),
    idempotencyKey: text('idempotency_key'),
    createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
    updatedAt: timestamp('updated_at', { withTimezone: true }).notNull().defaultNow(),
  },
  (table) => [
    unique('workflow_steps_run_id_step_key_unique').on(table.runId, table.stepKey),
    index('workflow_steps_run').on(table.runId, table.createdAt),
    uniqueIndex('workflow_steps_run_idempotency')
      .on(table.runId, table.idempotencyKey)
      .where(sql`${table.idempotencyKey} IS NOT NULL`),
  ],
);

export const workflowEvents = pgTable(
  'workflow_events',
  {
    id: uuid('id').primaryKey(),
    runId: uuid('run_id')
      .notNull()
      .references(() => workflowRuns.id, { onDelete: 'cascade' }),
    ownerSubject: text('owner_subject').notNull(),
    eventType: text('event_type').notNull(),
    stepKey: text('step_key'),
    actorSubject: text('actor_subject'),
    detail: jsonb('detail').notNull().default({}),
    createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
  },
  (table) => [index('workflow_events_run_created').on(table.runId, table.createdAt)],
);

export const workspaceFileVersions = pgTable(
  'workspace_file_versions',
  {
    id: uuid('id').primaryKey(),
    ownerSubject: text('owner_subject').notNull(),
    projectId: text('project_id').notNull(),
    fileId: text('file_id').notNull(),
    data: jsonb('data').notNull(),
    contentSha256: text('content_sha256').notNull(),
    sourceTool: text('source_tool').notNull(),
    runId: uuid('run_id'),
    createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
  },
  (table) => [
    index('workspace_file_versions_file_created').on(
      table.ownerSubject,
      table.fileId,
      table.createdAt.desc(),
    ),
  ],
);
