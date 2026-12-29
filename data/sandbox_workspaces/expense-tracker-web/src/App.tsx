import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { loadRecords, saveRecords } from './storage';
import type { CashflowEntry } from './types';

interface FormState {
  type: string;
  title: string;
  category: string;
  amount: string;
  entryDate: string;
  note: string;
}

function emptyForm(): FormState {
  return {
  type: 'รายรับ',
  title: '',
  category: 'อาหาร',
  amount: '',
  entryDate: new Date().toISOString().slice(0, 10),
  note: '',
  };
}

function formatNumber(value: number): string {
  return new Intl.NumberFormat('th-TH', { maximumFractionDigits: 2 }).format(value);
}

export default function App() {
  const [items, setItems] = useState<CashflowEntry[]>(() => loadRecords());
  const [form, setForm] = useState<FormState>(() => emptyForm());
  const [editingId, setEditingId] = useState<string | null>(null);
  const [errors, setErrors] = useState<string[]>([]);
  const [search, setSearch] = useState('');
  const [filterSelect, setFilterSelect] = useState('all');
  

  useEffect(() => {
    saveRecords(items);
  }, [items]);

  const summary = useMemo(() => {
    const sum_amount = items.reduce((acc, it) => acc + (Number.isFinite(it.amount) ? it.amount : 0), 0);
    const activeCount = 0;
    return {
      sum_amount,
      activeCount,
    };
  }, [items]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return items.filter((item) => {
      if (filterSelect !== 'all' && item.type !== filterSelect) return false;
      
      if (!q) return true;
      return item.type.toLowerCase().includes(q) || item.title.toLowerCase().includes(q) || item.category.toLowerCase().includes(q) || item.note.toLowerCase().includes(q);
    });
  }, [items, search, filterSelect]);

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    const errs: string[] = [];
    if (!form.type.trim()) { errs.push('กรุณากรอก ประเภท'); }
    if (!form.title.trim()) { errs.push('กรุณากรอก ชื่อรายการ'); }
    if (!form.category.trim()) { errs.push('กรุณากรอก หมวดหมู่'); }
    if (form.amount.trim() === '' || !Number.isFinite(Number(form.amount)) || Number(form.amount) <= 0) { errs.push('กรุณากรอก จำนวนเงิน (บาท) เป็นตัวเลขมากกว่า 0'); }
    if (!form.entryDate.trim()) { errs.push('กรุณากรอก วันที่'); }
    if (errs.length > 0) {
      setErrors(errs);
      return;
    }
    setErrors([]);
    const payload = {
      type: form.type.trim(),
      title: form.title.trim(),
      category: form.category.trim(),
      amount: Number(form.amount || 0),
      entryDate: form.entryDate.trim(),
      note: form.note.trim(),
    };
    if (editingId) {
      setItems((prev) =>
        prev.map((item) =>
          item.id === editingId ? { ...item, ...payload, updatedAt: new Date().toISOString() } : item,
        ),
      );
      setEditingId(null);
    } else {
      const created: CashflowEntry = {
        id: typeof crypto !== 'undefined' && crypto.randomUUID ? crypto.randomUUID() : String(Date.now()),
        ...payload,
        updatedAt: new Date().toISOString(),
      };
      setItems((prev) => [created, ...prev]);
    }
    setForm(emptyForm());
  };

  const startEdit = (item: CashflowEntry) => {
    setEditingId(item.id);
    setErrors([]);
    setForm({
      type: item.type,
      title: item.title,
      category: item.category,
      amount: String(item.amount),
      entryDate: item.entryDate,
      note: item.note,
    });
  };

  return (
    <main className="app-shell">
      <header className="hero">
        <h1>จัดการรายรับรายจ่าย</h1>
        <p>บันทึกและติดตามรายรับ-รายจ่าย พร้อม Dashboard สรุปยอด ค้นหา กรอง และเก็บข้อมูลในเครื่อง</p>
      </header>

      <section className="cards" aria-label="Dashboard สรุปข้อมูล">
        <div className="card"><h2>จำนวนรายการรายรับ-รายจ่ายทั้งหมด</h2><p>{items.length}</p></div>
        <div className="card"><h2>รวมจำนวนเงิน (บาท)</h2><p>{formatNumber(summary.sum_amount)}</p></div>
      </section>

      <section className="panel">
        <div className="panel-head">
          <h2>{editingId ? 'แก้ไขรายการรายรับ-รายจ่าย' : 'เพิ่มรายการรายรับ-รายจ่าย'}</h2>
          {editingId && (
            <button type="button" onClick={() => { setEditingId(null); setForm(emptyForm()); setErrors([]); }}>
              ยกเลิกการแก้ไข
            </button>
          )}
        </div>
        {errors.length > 0 && (
          <div className="error-box" role="alert">
            {errors.map((err, i) => <div key={i}>• {err}</div>)}
          </div>
        )}
        <form onSubmit={handleSubmit} className="grid-form">
          <label className="field"><span>ประเภท *</span><select value={form.type} onChange={(e) => setForm((p) => ({ ...p, type: e.target.value }))}><option value="รายรับ">รายรับ</option><option value="รายจ่าย">รายจ่าย</option></select></label>
          <label className="field"><span>ชื่อรายการ *</span><input type="text" value={form.title} onChange={(e) => setForm((p) => ({ ...p, title: e.target.value }))} placeholder="ชื่อรายการ" /></label>
          <label className="field"><span>หมวดหมู่ *</span><select value={form.category} onChange={(e) => setForm((p) => ({ ...p, category: e.target.value }))}><option value="อาหาร">อาหาร</option><option value="เดินทาง">เดินทาง</option><option value="เงินเดือน">เงินเดือน</option><option value="บิล">บิล</option><option value="ทั่วไป">ทั่วไป</option></select></label>
          <label className="field"><span>จำนวนเงิน (บาท) *</span><input type="number" step="any" value={form.amount} onChange={(e) => setForm((p) => ({ ...p, amount: e.target.value }))} placeholder="จำนวนเงิน (บาท)" /></label>
          <label className="field"><span>วันที่ *</span><input type="date" value={form.entryDate} onChange={(e) => setForm((p) => ({ ...p, entryDate: e.target.value }))} /></label>
          <label className="field"><span>หมายเหตุ</span><input type="text" value={form.note} onChange={(e) => setForm((p) => ({ ...p, note: e.target.value }))} placeholder="หมายเหตุ" /></label>
          <button type="submit" className="primary">
            {editingId ? 'บันทึกการแก้ไข' : 'เพิ่มรายการ'}
          </button>
        </form>
      </section>

      <section className="panel">
        <div className="toolbar">
          <input
            className="search-input"
            placeholder="ค้นหารายการรายรับ-รายจ่าย..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <select value={filterSelect} onChange={(e) => setFilterSelect(e.target.value)}>
            <option value="all">ทุกประเภท</option>
            <option value="รายรับ">รายรับ</option>
            <option value="รายจ่าย">รายจ่าย</option>
          </select>
          
        </div>
        <div className="list">
          {filtered.length === 0 ? (
            <p className="empty">ยังไม่มีข้อมูลรายการรายรับ-รายจ่ายที่ตรงกับเงื่อนไข</p>
          ) : (
            filtered.map((item) => (
              <article key={item.id} className="item">
                <div className="item-body">
                  <strong>{String(item.title)}</strong>
                  <div className="item-meta">
                    <span>ประเภท: {item.type || '-'}</span>
                    <span>หมวดหมู่: {item.category || '-'}</span>
                    <span>จำนวนเงิน (บาท): {formatNumber(item.amount)}</span>
                    <span>วันที่: {item.entryDate || '-'}</span>
                    <span>หมายเหตุ: {item.note || '-'}</span>
                  </div>
                </div>
                <div className="item-actions">
                  <button type="button" onClick={() => startEdit(item)}>แก้ไข</button>
                  <button
                    type="button"
                    className="danger"
                    onClick={() => setItems((prev) => prev.filter((x) => x.id !== item.id))}
                  >
                    ลบ
                  </button>
                </div>
              </article>
            ))
          )}
        </div>
      </section>
    </main>
  );
}
