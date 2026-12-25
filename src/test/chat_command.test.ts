import { describe, expect, it } from 'vitest';
import { formatCommandReport, isApprovalReply, isCommandIntent, readPendingToolCenterApprovals, writePendingToolCenterApprovals } from '../lib/chatCommand';

describe('chat command intent', () => {
  it('routes real work to the terminal executor', () => {
    expect(isCommandIntent('ตรวจโปรเจกต์ แก้บั๊ก แล้วรันทดสอบ')).toBe(true);
    expect(isCommandIntent('เช็กสถานะ git')).toBe(true);
    expect(isCommandIntent('build โปรเจกต์ให้หน่อย')).toBe(true);
  });
  it('keeps normal chat as chat', () => {
    expect(isCommandIntent('สวัสดี วันนี้เป็นไงบ้าง')).toBe(false);
    expect(isCommandIntent('อธิบายเรื่องแรงโน้มถ่วงให้ฟัง')).toBe(false);
  });
  it('recognizes approval replies', () => {
    expect(isApprovalReply('อนุมัติ')).toBe(true);
    expect(isApprovalReply('ทำเลย')).toBe(true);
    expect(isApprovalReply('อนุมัติงานนี้หน่อย')).toBe(false);
  });
  it('reports evidence and pending approval, never invents success', () => {
    const text = formatCommandReport({
      ok: false, status: 'NEEDS_APPROVAL',
      plan: { pending_approval: [{ capability_id: 'development.code_patch_apply', name: 'แก้โค้ด', invocation_id: 'inv-test-1' }] },
      execution: null,
    });
    expect(text).toContain('รออนุมัติก่อนดำเนินการ');
    expect(text).toContain('แก้โค้ด');
    expect(text).not.toContain('SUCCESS');
  });
});


describe('conversation-scoped pending approval recovery', () => {
  const createStorage = () => {
    const values = new Map<string, string>();
    return {
      getItem: (key: string) => values.get(key) ?? null,
      setItem: (key: string, value: string) => { values.set(key, value); },
      removeItem: (key: string) => { values.delete(key); },
    };
  };

  it('restores pending invocation references after a same-tab reload without crossing conversations', () => {
    const storage = createStorage();
    const pending = [{ invocation_id: 'inv-a1', capability_id: 'development.code_patch_apply', name: 'Patch A' }];
    writePendingToolCenterApprovals(storage, 'conversation-a', pending);

    expect(readPendingToolCenterApprovals(storage, 'conversation-a')).toEqual(pending);
    expect(readPendingToolCenterApprovals(storage, 'conversation-b')).toEqual([]);
  });

  it('removes storage after all invocations are decided', () => {
    const storage = createStorage();
    writePendingToolCenterApprovals(storage, 'conversation-a', [
      { invocation_id: 'inv-a1', capability_id: 'development.code_patch_apply' },
    ]);
    writePendingToolCenterApprovals(storage, 'conversation-a', []);
    expect(readPendingToolCenterApprovals(storage, 'conversation-a')).toEqual([]);
  });

  it('fails closed on malformed storage and ignores invalid invocation entries', () => {
    const storage = createStorage();
    storage.setItem('zyrquen:pending-tool-center-approvals:conversation-a', JSON.stringify([
      { invocation_id: 'inv-valid', capability_id: 'development.code_patch_apply' },
      { invocation_id: '', capability_id: 'development.code_patch_apply' },
      { invocation_id: 'inv-no-capability' },
      null,
    ]));
    expect(readPendingToolCenterApprovals(storage, 'conversation-a')).toEqual([
      { invocation_id: 'inv-valid', capability_id: 'development.code_patch_apply' },
    ]);
    storage.setItem('zyrquen:pending-tool-center-approvals:conversation-b', '{invalid');
    expect(readPendingToolCenterApprovals(storage, 'conversation-b')).toEqual([]);
  });
});
