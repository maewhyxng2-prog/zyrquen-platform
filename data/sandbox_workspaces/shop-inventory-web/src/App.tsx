import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { loadRecords, saveRecords } from './storage';
import type { ProductItem } from './types';

interface FormState {
  sku: string;
  name: string;
  category: string;
  price: string;
  stock: string;
  restockDate: string;
  available: boolean;
}

function emptyForm(): FormState {
  return {
  sku: '',
  name: '',
  category: 'เครื่องดื่ม',
  price: '',
  stock: '',
  restockDate: new Date().toISOString().slice(0, 10),
  available: true,
  };
}

function formatNumber(value: number): string {
  return new Intl.NumberFormat('th-TH', { maximumFractionDigits: 2 }).format(value);
}

export default function App() {
  const [items, setItems] = useState<ProductItem[]>(() => loadRecords());
  const [form, setForm] = useState<FormState>(() => emptyForm());
  const [editingId, setEditingId] = useState<string | null>(null);
  const [errors, setErrors] = useState<string[]>([]);
  const [search, setSearch] = useState('');
  const [filterSelect, setFilterSelect] = useState('all');
  const [filterBool, setFilterBool] = useState<'all' | 'true' | 'false'>('all');

  useEffect(() => {
    saveRecords(items);
  }, [items]);

  const summary = useMemo(() => {
    const sum_price = items.reduce((acc, it) => acc + (Number.isFinite(it.price) ? it.price : 0), 0);
    const sum_stock = items.reduce((acc, it) => acc + (Number.isFinite(it.stock) ? it.stock : 0), 0);
    const activeCount = items.filter((it) => it.available).length;
    return {
      sum_price,
      sum_stock,
      activeCount,
    };
  }, [items]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return items.filter((item) => {
      if (filterSelect !== 'all' && item.category !== filterSelect) return false;
      if (filterBool === 'true' && !item.available) return false;
      if (filterBool === 'false' && item.available) return false;
      if (!q) return true;
      return item.sku.toLowerCase().includes(q) || item.name.toLowerCase().includes(q) || item.category.toLowerCase().includes(q);
    });
  }, [items, search, filterSelect, filterBool]);

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    const errs: string[] = [];
    if (!form.sku.trim()) { errs.push('กรุณากรอก รหัสสินค้า (SKU)'); }
    if (!form.name.trim()) { errs.push('กรุณากรอก ชื่อสินค้า'); }
    if (!form.category.trim()) { errs.push('กรุณากรอก หมวดหมู่'); }
    if (form.price.trim() === '' || !Number.isFinite(Number(form.price)) || Number(form.price) <= 0) { errs.push('กรุณากรอก ราคาขาย (บาท) เป็นตัวเลขมากกว่า 0'); }
    if (form.stock.trim() === '' || !Number.isFinite(Number(form.stock)) || Number(form.stock) <= 0) { errs.push('กรุณากรอก จำนวนคงเหลือ เป็นตัวเลขมากกว่า 0'); }
    if (errs.length > 0) {
      setErrors(errs);
      return;
    }
    setErrors([]);
    const payload = {
      sku: form.sku.trim(),
      name: form.name.trim(),
      category: form.category.trim(),
      price: Number(form.price || 0),
      stock: Number(form.stock || 0),
      restockDate: form.restockDate.trim(),
      available: form.available,
    };
    if (editingId) {
      setItems((prev) =>
        prev.map((item) =>
          item.id === editingId ? { ...item, ...payload, updatedAt: new Date().toISOString() } : item,
        ),
      );
      setEditingId(null);
    } else {
      const created: ProductItem = {
        id: typeof crypto !== 'undefined' && crypto.randomUUID ? crypto.randomUUID() : String(Date.now()),
        ...payload,
        updatedAt: new Date().toISOString(),
      };
      setItems((prev) => [created, ...prev]);
    }
    setForm(emptyForm());
  };

  const startEdit = (item: ProductItem) => {
    setEditingId(item.id);
    setErrors([]);
    setForm({
      sku: item.sku,
      name: item.name,
      category: item.category,
      price: String(item.price),
      stock: String(item.stock),
      restockDate: item.restockDate,
      available: item.available,
    });
  };

  return (
    <main className="app-shell">
      <header className="hero">
        <h1>จัดการสินค้าในร้านค้า</h1>
        <p>บริหารสต็อกสินค้า ราคา หมวดหมู่ สถานะพร้อมขาย พร้อม Dashboard สรุปมูลค่าสต็อกและค้นหา</p>
      </header>

      <section className="cards" aria-label="Dashboard สรุปข้อมูล">
        <div className="card"><h2>จำนวนสินค้าทั้งหมด</h2><p>{items.length}</p></div>
        <div className="card"><h2>รวมราคาขาย (บาท)</h2><p>{formatNumber(summary.sum_price)}</p></div>
        <div className="card"><h2>รวมจำนวนคงเหลือ</h2><p>{formatNumber(summary.sum_stock)}</p></div>
        <div className="card"><h2>เปิดขาย (เปิด)</h2><p>{summary.activeCount}</p></div>
      </section>

      <section className="panel">
        <div className="panel-head">
          <h2>{editingId ? 'แก้ไขสินค้า' : 'เพิ่มสินค้า'}</h2>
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
          <label className="field"><span>รหัสสินค้า (SKU) *</span><input type="text" value={form.sku} onChange={(e) => setForm((p) => ({ ...p, sku: e.target.value }))} placeholder="รหัสสินค้า (SKU)" /></label>
          <label className="field"><span>ชื่อสินค้า *</span><input type="text" value={form.name} onChange={(e) => setForm((p) => ({ ...p, name: e.target.value }))} placeholder="ชื่อสินค้า" /></label>
          <label className="field"><span>หมวดหมู่ *</span><select value={form.category} onChange={(e) => setForm((p) => ({ ...p, category: e.target.value }))}><option value="เครื่องดื่ม">เครื่องดื่ม</option><option value="ขนม">ขนม</option><option value="ของใช้">ของใช้</option><option value="อิเล็กทรอนิกส์">อิเล็กทรอนิกส์</option><option value="ทั่วไป">ทั่วไป</option></select></label>
          <label className="field"><span>ราคาขาย (บาท) *</span><input type="number" step="any" value={form.price} onChange={(e) => setForm((p) => ({ ...p, price: e.target.value }))} placeholder="ราคาขาย (บาท)" /></label>
          <label className="field"><span>จำนวนคงเหลือ *</span><input type="number" step="any" value={form.stock} onChange={(e) => setForm((p) => ({ ...p, stock: e.target.value }))} placeholder="จำนวนคงเหลือ" /></label>
          <label className="field"><span>วันที่นำเข้าล่าสุด</span><input type="date" value={form.restockDate} onChange={(e) => setForm((p) => ({ ...p, restockDate: e.target.value }))} /></label>
          <label className="field check"><input type="checkbox" checked={form.available} onChange={(e) => setForm((p) => ({ ...p, available: e.target.checked }))} /><span>เปิดขาย</span></label>
          <button type="submit" className="primary">
            {editingId ? 'บันทึกการแก้ไข' : 'เพิ่มรายการ'}
          </button>
        </form>
      </section>

      <section className="panel">
        <div className="toolbar">
          <input
            className="search-input"
            placeholder="ค้นหาสินค้า..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <select value={filterSelect} onChange={(e) => setFilterSelect(e.target.value)}>
            <option value="all">ทุกหมวดหมู่</option>
            <option value="เครื่องดื่ม">เครื่องดื่ม</option>
            <option value="ขนม">ขนม</option>
            <option value="ของใช้">ของใช้</option>
            <option value="อิเล็กทรอนิกส์">อิเล็กทรอนิกส์</option>
            <option value="ทั่วไป">ทั่วไป</option>
          </select>
          <select value={filterBool} onChange={(e) => setFilterBool(e.target.value as 'all' | 'true' | 'false')}>
            <option value="all">ทุกสถานะ</option>
            <option value="true">เปิดขาย: ใช่</option>
            <option value="false">เปิดขาย: ไม่</option>
          </select>
        </div>
        <div className="list">
          {filtered.length === 0 ? (
            <p className="empty">ยังไม่มีข้อมูลสินค้าที่ตรงกับเงื่อนไข</p>
          ) : (
            filtered.map((item) => (
              <article key={item.id} className="item">
                <div className="item-body">
                  <strong>{String(item.sku)}</strong>
                  <div className="item-meta">
                    <span>ชื่อสินค้า: {item.name || '-'}</span>
                    <span>หมวดหมู่: {item.category || '-'}</span>
                    <span>ราคาขาย (บาท): {formatNumber(item.price)}</span>
                    <span>จำนวนคงเหลือ: {formatNumber(item.stock)}</span>
                    <span>วันที่นำเข้าล่าสุด: {item.restockDate || '-'}</span>
                    <span>เปิดขาย: {item.available ? 'ใช่' : 'ไม่'}</span>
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
