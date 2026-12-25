import { describe, expect, it } from 'vitest';
import { formatCommandReport, isApprovalReply, isCommandIntent } from '../lib/chatCommand';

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
