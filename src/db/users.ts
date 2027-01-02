import { and, desc, eq } from 'drizzle-orm';
import { db } from './index.ts';
import { users, workspaceNotes } from './schema.ts';

export async function getOrCreateUser(uid: string, email: string) {
  try {
    const result = await db
      .insert(users)
      .values({ uid, email })
      .onConflictDoUpdate({
        target: users.uid,
        set: { email, updatedAt: new Date() },
      })
      .returning();
    return result[0];
  } catch (error) {
    console.error('Database user upsert failed:', error);
    throw new Error('Database query failed. Please try again later.', { cause: error });
  }
}

export async function listWorkspaceNotesForUid(uid: string) {
  try {
    return await db
      .select({
        id: workspaceNotes.id,
        title: workspaceNotes.title,
        content: workspaceNotes.content,
        createdAt: workspaceNotes.createdAt,
        updatedAt: workspaceNotes.updatedAt,
      })
      .from(workspaceNotes)
      .innerJoin(users, eq(workspaceNotes.userId, users.id))
      .where(eq(users.uid, uid))
      .orderBy(desc(workspaceNotes.updatedAt));
  } catch (error) {
    console.error('Database query failed:', error);
    throw new Error('Database query failed. Please try again later.', { cause: error });
  }
}

export async function createWorkspaceNoteForUid(
  uid: string,
  email: string,
  title: string,
  content: string,
) {
  try {
    const user = await getOrCreateUser(uid, email);
    const result = await db
      .insert(workspaceNotes)
      .values({ userId: user.id, title, content })
      .returning({
        id: workspaceNotes.id,
        title: workspaceNotes.title,
        content: workspaceNotes.content,
        createdAt: workspaceNotes.createdAt,
        updatedAt: workspaceNotes.updatedAt,
      });
    return result[0];
  } catch (error) {
    console.error('Database note insert failed:', error);
    throw new Error('Database query failed. Please try again later.', { cause: error });
  }
}

export async function deleteWorkspaceNoteForUid(uid: string, noteId: number) {
  try {
    const [user] = await db
      .select({ id: users.id })
      .from(users)
      .where(eq(users.uid, uid));
    if (!user) return false;
    const deleted = await db
      .delete(workspaceNotes)
      .where(and(eq(workspaceNotes.id, noteId), eq(workspaceNotes.userId, user.id)))
      .returning({ id: workspaceNotes.id });
    return deleted.length > 0;
  } catch (error) {
    console.error('Database note delete failed:', error);
    throw new Error('Database query failed. Please try again later.', { cause: error });
  }
}
