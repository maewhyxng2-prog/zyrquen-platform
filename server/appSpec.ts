export type AppFieldType = 'text' | 'number' | 'date' | 'select' | 'boolean';

export interface AppSpecField {
  name: string;
  label: string;
  type: AppFieldType;
  required?: boolean;
  options?: string[];
  summaryRole?: 'sum' | 'category' | 'none';
}

export interface AppSpecViews {
  dashboard: boolean;
  list: boolean;
  form: boolean;
  search: boolean;
}

export interface AppSpec {
  appName: string;
  workspaceId: string;
  entityName: string;
  entityLabel: string;
  fields: AppSpecField[];
  views: AppSpecViews;
  description?: string;
}

export interface ParsedSpecResult {
  ambiguous: boolean;
  spec: AppSpec | null;
  clarificationQuestions: string[];
  detectedTemplate: 'expense_tracker_web' | 'inventory_web' | 'custom_spec_web' | 'ambiguous';
}

export interface GeneratedFile {
  path: string;
  content: string;
  language: string;
}

const SAFE_IDENT_RE = /^[a-zA-Z][a-zA-Z0-9_]{0,39}$/;

function slugifyId(text: string, fallback = 'zyrquen-web-app'): string {
  const ascii = text
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 40);
  return ascii.length >= 2 ? ascii : fallback;
}

function escapeSingleQuoted(text: string): string {
  return text.replace(/\\/g, '\\\\').replace(/'/g, "\\'").replace(/\r?\n/g, ' ');
}

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

export function normalizeAppSpec(raw: unknown): AppSpec {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
    throw new Error('SPEC_INVALID');
  }
  const obj = raw as Record<string, unknown>;
  const appName = typeof obj.appName === 'string' && obj.appName.trim() ? obj.appName.trim() : '';
  const entityName =
    typeof obj.entityName === 'string' && SAFE_IDENT_RE.test(obj.entityName.trim())
      ? obj.entityName.trim()
      : 'AppRecord';
  const entityLabel =
    typeof obj.entityLabel === 'string' && obj.entityLabel.trim()
      ? obj.entityLabel.trim()
      : appName || 'รายการ';
  const workspaceId =
    typeof obj.workspaceId === 'string' && obj.workspaceId.trim()
      ? slugifyId(obj.workspaceId.trim())
      : slugifyId(entityName);

  if (!appName) throw new Error('SPEC_APP_NAME_REQUIRED');
  if (!Array.isArray(obj.fields) || obj.fields.length === 0) {
    throw new Error('SPEC_FIELDS_REQUIRED');
  }

  const seenNames = new Set<string>();
  const fields: AppSpecField[] = obj.fields.map((item, idx) => {
    if (!item || typeof item !== 'object' || Array.isArray(item)) {
      throw new Error(`SPEC_FIELD_INVALID_${idx}`);
    }
    const f = item as Record<string, unknown>;
    const name = typeof f.name === 'string' ? f.name.trim() : '';
    if (!SAFE_IDENT_RE.test(name) || seenNames.has(name)) {
      throw new Error(`SPEC_FIELD_NAME_INVALID:${name || idx}`);
    }
    seenNames.add(name);
    const label = typeof f.label === 'string' && f.label.trim() ? f.label.trim() : name;
    const type = String(f.type ?? 'text') as AppFieldType;
    if (!['text', 'number', 'date', 'select', 'boolean'].includes(type)) {
      throw new Error(`SPEC_FIELD_TYPE_INVALID:${type}`);
    }
    const options =
      type === 'select' && Array.isArray(f.options)
        ? f.options.filter((o): o is string => typeof o === 'string' && o.trim().length > 0).map((o) => o.trim())
        : type === 'select'
          ? ['ทั่วไป']
          : undefined;
    const summaryRole =
      f.summaryRole === 'sum' || f.summaryRole === 'category' || f.summaryRole === 'none'
        ? f.summaryRole
        : type === 'number'
          ? 'sum'
          : type === 'select'
            ? 'category'
            : 'none';
    return {
      name,
      label,
      type,
      required: f.required === true,
      ...(options ? { options } : {}),
      summaryRole,
    };
  });

  const viewsRaw = (obj.views && typeof obj.views === 'object' ? obj.views : {}) as Record<string, unknown>;
  return {
    appName,
    workspaceId,
    entityName,
    entityLabel,
    fields,
    views: {
      dashboard: viewsRaw.dashboard !== false,
      list: viewsRaw.list !== false,
      form: viewsRaw.form !== false,
      search: viewsRaw.search !== false,
    },
    ...(typeof obj.description === 'string' ? { description: obj.description.trim() } : {}),
  };
}

export function buildExpenseTrackerSpec(workspaceId = 'expense-tracker-web'): AppSpec {
  return {
    appName: 'จัดการรายรับรายจ่าย',
    workspaceId,
    entityName: 'CashflowEntry',
    entityLabel: 'รายการรายรับ-รายจ่าย',
    description: 'บันทึกและติดตามรายรับ-รายจ่าย พร้อม Dashboard สรุปยอด ค้นหา กรอง และเก็บข้อมูลในเครื่อง',
    views: { dashboard: true, list: true, form: true, search: true },
    fields: [
      { name: 'type', label: 'ประเภท', type: 'select', required: true, options: ['รายรับ', 'รายจ่าย'], summaryRole: 'category' },
      { name: 'title', label: 'ชื่อรายการ', type: 'text', required: true },
      { name: 'category', label: 'หมวดหมู่', type: 'select', required: true, options: ['อาหาร', 'เดินทาง', 'เงินเดือน', 'บิล', 'ทั่วไป'], summaryRole: 'category' },
      { name: 'amount', label: 'จำนวนเงิน (บาท)', type: 'number', required: true, summaryRole: 'sum' },
      { name: 'entryDate', label: 'วันที่', type: 'date', required: true },
      { name: 'note', label: 'หมายเหตุ', type: 'text', required: false },
    ],
  };
}

export function buildInventorySpec(workspaceId = 'shop-inventory-web'): AppSpec {
  return {
    appName: 'จัดการสินค้าในร้านค้า',
    workspaceId,
    entityName: 'ProductItem',
    entityLabel: 'สินค้า',
    description: 'บริหารสต็อกสินค้า ราคา หมวดหมู่ สถานะพร้อมขาย พร้อม Dashboard สรุปมูลค่าสต็อกและค้นหา',
    views: { dashboard: true, list: true, form: true, search: true },
    fields: [
      { name: 'sku', label: 'รหัสสินค้า (SKU)', type: 'text', required: true },
      { name: 'name', label: 'ชื่อสินค้า', type: 'text', required: true },
      { name: 'category', label: 'หมวดหมู่', type: 'select', required: true, options: ['เครื่องดื่ม', 'ขนม', 'ของใช้', 'อิเล็กทรอนิกส์', 'ทั่วไป'], summaryRole: 'category' },
      { name: 'price', label: 'ราคาขาย (บาท)', type: 'number', required: true, summaryRole: 'sum' },
      { name: 'stock', label: 'จำนวนคงเหลือ', type: 'number', required: true, summaryRole: 'sum' },
      { name: 'restockDate', label: 'วันที่นำเข้าล่าสุด', type: 'date', required: false },
      { name: 'available', label: 'เปิดขาย', type: 'boolean', required: false },
    ],
  };
}

export function parsePromptToSpec(
  promptRaw: string,
  requestedWorkspaceId?: string,
  explicitSpec?: unknown,
): ParsedSpecResult {
  if (explicitSpec !== undefined && explicitSpec !== null) {
    const spec = normalizeAppSpec(explicitSpec);
    if (requestedWorkspaceId?.trim()) {
      spec.workspaceId = slugifyId(requestedWorkspaceId.trim(), spec.workspaceId);
    }
    return {
      ambiguous: false,
      spec,
      clarificationQuestions: [],
      detectedTemplate: 'custom_spec_web',
    };
  }

  const prompt = String(promptRaw ?? '').trim();
  if (!prompt) {
    return {
      ambiguous: true,
      spec: null,
      clarificationQuestions: ['ต้องการสร้างแอปเกี่ยวกับอะไร (ชื่อแอปและข้อมูลหลักที่ต้องเก็บ)?'],
      detectedTemplate: 'ambiguous',
    };
  }

  if (/รายรับ|รายจ่าย|expense|budget|cashflow|finance/i.test(prompt)) {
    return {
      ambiguous: false,
      spec: buildExpenseTrackerSpec(
        requestedWorkspaceId?.trim() ? slugifyId(requestedWorkspaceId.trim()) : 'expense-tracker-web',
      ),
      clarificationQuestions: [],
      detectedTemplate: 'expense_tracker_web',
    };
  }

  if (/สินค้า|สต็อก|ร้านค้า|คลังสินค้า|inventory|product|shop|stock/i.test(prompt)) {
    return {
      ambiguous: false,
      spec: buildInventorySpec(
        requestedWorkspaceId?.trim() ? slugifyId(requestedWorkspaceId.trim()) : 'shop-inventory-web',
      ),
      clarificationQuestions: [],
      detectedTemplate: 'inventory_web',
    };
  }

  // Ambiguous request — NEVER guess and build blindly!
  return {
    ambiguous: true,
    spec: null,
    clarificationQuestions: [
      'ชื่อแอปและข้อมูลหลัก (Entity) ที่ต้องการจัดการคืออะไร? เช่น "รายรับรายจ่าย" หรือ "สินค้าในร้านค้า"',
      'ต้องการฟิลด์ข้อมูลใดบ้าง พร้อมชนิดข้อมูล (text / number / date / select / boolean)?',
      'ต้องการหน้าใดบ้าง (Dashboard สรุป / รายการ / ฟอร์มเพิ่ม-แก้ไข / ค้นหาและกรอง)?',
    ],
    detectedTemplate: 'ambiguous',
  };
}

function tsTypeForField(field: AppSpecField): string {
  switch (field.type) {
    case 'number':
      return 'number';
    case 'boolean':
      return 'boolean';
    default:
      return 'string';
  }
}

function defaultStateValue(field: AppSpecField): string {
  switch (field.type) {
    case 'number':
      return "''";
    case 'boolean':
      return 'true';
    case 'date':
      return "new Date().toISOString().slice(0, 10)";
    case 'select':
      return `'${escapeSingleQuoted(field.options?.[0] ?? 'ทั่วไป')}'`;
    default:
      return "''";
  }
}

export function generateCrudAppFiles(spec: AppSpec): GeneratedFile[] {
  const pkg = {
    name: slugifyId(spec.workspaceId),
    private: true,
    version: '0.1.0',
    type: 'module',
    scripts: {
      dev: 'vite',
      build: 'vite build',
      preview: 'vite preview',
      lint: 'tsc --noEmit',
    },
    dependencies: {
      react: '^19.0.1',
      'react-dom': '^19.0.1',
    },
    devDependencies: {
      '@types/react': '^19.0.0',
      '@types/react-dom': '^19.0.0',
      '@vitejs/plugin-react': '^4.3.4',
      typescript: '^5.7.2',
      vite: '^6.0.5',
    },
  };

  const storageKey = `zyrquen_${slugifyId(spec.workspaceId).replace(/-/g, '_')}_v1`;
  const appTitleEscaped = escapeSingleQuoted(spec.appName);
  const appTitleHtml = escapeHtml(spec.appName);
  const entityType = spec.entityName;

  const typeFields = spec.fields
    .map((f) => `  ${f.name}: ${tsTypeForField(f)};`)
    .join('\n');

  const formInitialLines = spec.fields
    .map((f) => `  ${f.name}: ${defaultStateValue(f)},`)
    .join('\n');

  const formEditLines = spec.fields
    .map((f) => {
      if (f.type === 'number') return `      ${f.name}: String(item.${f.name}),`;
      if (f.type === 'boolean') return `      ${f.name}: item.${f.name},`;
      return `      ${f.name}: item.${f.name},`;
    })
    .join('\n');

  const formStateTypeLines = spec.fields
    .map((f) => `  ${f.name}: ${f.type === 'boolean' ? 'boolean' : 'string'};`)
    .join('\n');

  const validationLines = spec.fields
    .map((f) => {
      const labelEsc = escapeSingleQuoted(f.label);
      if (f.type === 'number') {
        if (f.required) {
          return `    if (form.${f.name}.trim() === '' || !Number.isFinite(Number(form.${f.name})) || Number(form.${f.name}) <= 0) { errs.push('กรุณากรอก ${labelEsc} เป็นตัวเลขมากกว่า 0'); }`;
        }
        return `    if (form.${f.name}.trim() !== '' && !Number.isFinite(Number(form.${f.name}))) { errs.push('${labelEsc} ต้องเป็นตัวเลข'); }`;
      }
      if (f.required && f.type !== 'boolean') {
        return `    if (!form.${f.name}.trim()) { errs.push('กรุณากรอก ${labelEsc}'); }`;
      }
      return '';
    })
    .filter(Boolean)
    .join('\n');

  const recordAssignLines = spec.fields
    .map((f) => {
      if (f.type === 'number') return `      ${f.name}: Number(form.${f.name} || 0),`;
      if (f.type === 'boolean') return `      ${f.name}: form.${f.name},`;
      return `      ${f.name}: form.${f.name}.trim(),`;
    })
    .join('\n');

  const searchFields = spec.fields.filter((f) => f.type === 'text' || f.type === 'select');
  const searchMatchExpr =
    searchFields.length > 0
      ? searchFields.map((f) => `item.${f.name}.toLowerCase().includes(q)`).join(' || ')
      : 'true';

  const firstSelectField = spec.fields.find((f) => f.type === 'select');
  const firstBoolField = spec.fields.find((f) => f.type === 'boolean');
  const sumFields = spec.fields.filter((f) => f.type === 'number' && f.summaryRole !== 'none').slice(0, 2);

  const summaryCalcLines = sumFields
    .map((f) => `    const sum_${f.name} = items.reduce((acc, it) => acc + (Number.isFinite(it.${f.name}) ? it.${f.name} : 0), 0);`)
    .join('\n');

  const summaryCardsJsx = [
    `        <div className="card"><h2>จำนวน${escapeHtml(spec.entityLabel)}ทั้งหมด</h2><p>{items.length}</p></div>`,
    ...sumFields.map(
      (f) =>
        `        <div className="card"><h2>รวม${escapeHtml(f.label)}</h2><p>{formatNumber(summary.sum_${f.name})}</p></div>`,
    ),
    ...(firstBoolField
      ? [
          `        <div className="card"><h2>${escapeHtml(firstBoolField.label)} (เปิด)</h2><p>{summary.activeCount}</p></div>`,
        ]
      : []),
  ].join('\n');

  const formInputsJsx = spec.fields
    .map((f) => {
      const labelHtml = escapeHtml(f.label);
      if (f.type === 'select') {
        const opts = (f.options ?? ['ทั่วไป'])
          .map((o) => `<option value="${escapeHtml(o)}">${escapeHtml(o)}</option>`)
          .join('');
        return `          <label className="field"><span>${labelHtml}${f.required ? ' *' : ''}</span><select value={form.${f.name}} onChange={(e) => setForm((p) => ({ ...p, ${f.name}: e.target.value }))}>${opts}</select></label>`;
      }
      if (f.type === 'boolean') {
        return `          <label className="field check"><input type="checkbox" checked={form.${f.name}} onChange={(e) => setForm((p) => ({ ...p, ${f.name}: e.target.checked }))} /><span>${labelHtml}</span></label>`;
      }
      if (f.type === 'number') {
        return `          <label className="field"><span>${labelHtml}${f.required ? ' *' : ''}</span><input type="number" step="any" value={form.${f.name}} onChange={(e) => setForm((p) => ({ ...p, ${f.name}: e.target.value }))} placeholder="${labelHtml}" /></label>`;
      }
      if (f.type === 'date') {
        return `          <label className="field"><span>${labelHtml}${f.required ? ' *' : ''}</span><input type="date" value={form.${f.name}} onChange={(e) => setForm((p) => ({ ...p, ${f.name}: e.target.value }))} /></label>`;
      }
      return `          <label className="field"><span>${labelHtml}${f.required ? ' *' : ''}</span><input type="text" value={form.${f.name}} onChange={(e) => setForm((p) => ({ ...p, ${f.name}: e.target.value }))} placeholder="${labelHtml}" /></label>`;
    })
    .join('\n');

  const titleField = spec.fields.find((f) => f.type === 'text') ?? spec.fields[0];
  const metaFields = spec.fields.filter((f) => f.name !== titleField.name);

  const itemMetaExpr = metaFields
    .map((f) => {
      if (f.type === 'boolean') {
        return `<span>${escapeHtml(f.label)}: {item.${f.name} ? 'ใช่' : 'ไม่'}</span>`;
      }
      if (f.type === 'number') {
        return `<span>${escapeHtml(f.label)}: {formatNumber(item.${f.name})}</span>`;
      }
      return `<span>${escapeHtml(f.label)}: {item.${f.name} || '-'}</span>`;
    })
    .join('\n                    ');

  const appTsx = `import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { loadRecords, saveRecords } from './storage';
import type { ${entityType} } from './types';

interface FormState {
${formStateTypeLines}
}

function emptyForm(): FormState {
  return {
${formInitialLines}
  };
}

function formatNumber(value: number): string {
  return new Intl.NumberFormat('th-TH', { maximumFractionDigits: 2 }).format(value);
}

export default function App() {
  const [items, setItems] = useState<${entityType}[]>(() => loadRecords());
  const [form, setForm] = useState<FormState>(() => emptyForm());
  const [editingId, setEditingId] = useState<string | null>(null);
  const [errors, setErrors] = useState<string[]>([]);
  const [search, setSearch] = useState('');
  ${firstSelectField ? `const [filterSelect, setFilterSelect] = useState('all');` : ''}
  ${firstBoolField ? `const [filterBool, setFilterBool] = useState<'all' | 'true' | 'false'>('all');` : ''}

  useEffect(() => {
    saveRecords(items);
  }, [items]);

  const summary = useMemo(() => {
${summaryCalcLines}
    const activeCount = ${firstBoolField ? `items.filter((it) => it.${firstBoolField.name}).length` : '0'};
    return {
${sumFields.map((f) => `      sum_${f.name},`).join('\n')}
      activeCount,
    };
  }, [items]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return items.filter((item) => {
      ${firstSelectField ? `if (filterSelect !== 'all' && item.${firstSelectField.name} !== filterSelect) return false;` : ''}
      ${firstBoolField ? `if (filterBool === 'true' && !item.${firstBoolField.name}) return false;\n      if (filterBool === 'false' && item.${firstBoolField.name}) return false;` : ''}
      if (!q) return true;
      return ${searchMatchExpr};
    });
  }, [items, search${firstSelectField ? ', filterSelect' : ''}${firstBoolField ? ', filterBool' : ''}]);

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    const errs: string[] = [];
${validationLines}
    if (errs.length > 0) {
      setErrors(errs);
      return;
    }
    setErrors([]);
    const payload = {
${recordAssignLines}
    };
    if (editingId) {
      setItems((prev) =>
        prev.map((item) =>
          item.id === editingId ? { ...item, ...payload, updatedAt: new Date().toISOString() } : item,
        ),
      );
      setEditingId(null);
    } else {
      const created: ${entityType} = {
        id: typeof crypto !== 'undefined' && crypto.randomUUID ? crypto.randomUUID() : String(Date.now()),
        ...payload,
        updatedAt: new Date().toISOString(),
      };
      setItems((prev) => [created, ...prev]);
    }
    setForm(emptyForm());
  };

  const startEdit = (item: ${entityType}) => {
    setEditingId(item.id);
    setErrors([]);
    setForm({
${formEditLines}
    });
  };

  return (
    <main className="app-shell">
      <header className="hero">
        <h1>${appTitleHtml}</h1>
        <p>${escapeHtml(spec.description ?? `จัดการข้อมูล${spec.entityLabel} บันทึกถาวรในเครื่อง (localStorage)`)}</p>
      </header>

${
  spec.views.dashboard
    ? `      <section className="cards" aria-label="Dashboard สรุปข้อมูล">
${summaryCardsJsx}
      </section>`
    : ''
}

${
  spec.views.form
    ? `      <section className="panel">
        <div className="panel-head">
          <h2>{editingId ? 'แก้ไข${escapeHtml(spec.entityLabel)}' : 'เพิ่ม${escapeHtml(spec.entityLabel)}'}</h2>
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
${formInputsJsx}
          <button type="submit" className="primary">
            {editingId ? 'บันทึกการแก้ไข' : 'เพิ่มรายการ'}
          </button>
        </form>
      </section>`
    : ''
}

${
  spec.views.list
    ? `      <section className="panel">
        ${
          spec.views.search
            ? `<div className="toolbar">
          <input
            className="search-input"
            placeholder="ค้นหา${escapeHtml(spec.entityLabel)}..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          ${
            firstSelectField
              ? `<select value={filterSelect} onChange={(e) => setFilterSelect(e.target.value)}>
            <option value="all">ทุก${escapeHtml(firstSelectField.label)}</option>
            ${(firstSelectField.options ?? []).map((o) => `<option value="${escapeHtml(o)}">${escapeHtml(o)}</option>`).join('\n            ')}
          </select>`
              : ''
          }
          ${
            firstBoolField
              ? `<select value={filterBool} onChange={(e) => setFilterBool(e.target.value as 'all' | 'true' | 'false')}>
            <option value="all">ทุกสถานะ</option>
            <option value="true">${escapeHtml(firstBoolField.label)}: ใช่</option>
            <option value="false">${escapeHtml(firstBoolField.label)}: ไม่</option>
          </select>`
              : ''
          }
        </div>`
            : ''
        }
        <div className="list">
          {filtered.length === 0 ? (
            <p className="empty">ยังไม่มีข้อมูล${escapeHtml(spec.entityLabel)}ที่ตรงกับเงื่อนไข</p>
          ) : (
            filtered.map((item) => (
              <article key={item.id} className="item">
                <div className="item-body">
                  <strong>{String(item.${titleField.name})}</strong>
                  <div className="item-meta">
                    ${itemMetaExpr}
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
      </section>`
    : ''
}
    </main>
  );
}
`;

  return [
    {
      path: 'package.json',
      language: 'json',
      content: JSON.stringify(pkg, null, 2) + '\n',
    },
    {
      path: 'tsconfig.json',
      language: 'json',
      content:
        JSON.stringify(
          {
            compilerOptions: {
              target: 'ES2022',
              lib: ['ES2022', 'DOM', 'DOM.Iterable'],
              module: 'ESNext',
              moduleResolution: 'Bundler',
              jsx: 'react-jsx',
              strict: true,
              noEmit: true,
              skipLibCheck: true,
            },
            include: ['src'],
          },
          null,
          2,
        ) + '\n',
    },
    {
      path: 'vite.config.ts',
      language: 'typescript',
      content: `import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
});
`,
    },
    {
      path: 'capacitor.config.ts',
      language: 'typescript',
      content: `// โครง Capacitor รองรับการ Build Android APK ในขั้นตอนถัดไป (ต้องติดตั้ง Java/Android SDK/Gradle บน Worker จริง)
const config = {
  appId: 'app.zyrquen.${slugifyId(spec.workspaceId).replace(/[^a-z0-9]/g, '')}',
  appName: '${appTitleEscaped}',
  webDir: 'dist',
  server: { androidScheme: 'https' },
};

export default config;
`,
    },
    {
      path: 'index.html',
      language: 'html',
      content: `<!doctype html>
<html lang="th">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>${appTitleHtml}</title>
  </head>
  <body>
    <div id="root"></div>
    <script type="module" src="/src/main.tsx"></script>
  </body>
</html>
`,
    },
    {
      path: 'src/types.ts',
      language: 'typescript',
      content: `export interface ${entityType} {
  id: string;
${typeFields}
  updatedAt: string;
}
`,
    },
    {
      path: 'src/storage.ts',
      language: 'typescript',
      content: `import type { ${entityType} } from './types';

const STORAGE_KEY = '${storageKey}';

export function loadRecords(): ${entityType}[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return [];
    const parsed: unknown = JSON.parse(raw);
    return Array.isArray(parsed) ? (parsed as ${entityType}[]) : [];
  } catch {
    return [];
  }
}

export function saveRecords(records: ${entityType}[]): void {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(records));
}
`,
    },
    {
      path: 'src/index.css',
      language: 'css',
      content: `:root {
  color-scheme: dark;
  font-family: system-ui, -apple-system, sans-serif;
  background: #0b1020;
  color: #eef2ff;
}
* { box-sizing: border-box; }
body { margin: 0; background: #0b1020; }
.app-shell { max-width: 960px; margin: 0 auto; padding: 16px 14px 40px; }
.hero h1 { margin: 0; font-size: 24px; }
.hero p { margin: 6px 0 16px; color: #94a3b8; font-size: 13px; }
.cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; margin-bottom: 14px; }
.card { background: #121a33; border: 1px solid rgba(148,163,214,0.2); border-radius: 14px; padding: 12px; }
.card h2 { margin: 0 0 6px; font-size: 11px; color: #a5b4fc; font-weight: 500; }
.card p { margin: 0; font-size: 20px; font-weight: 700; }
.panel { background: #10172e; border: 1px solid rgba(148,163,214,0.18); border-radius: 14px; padding: 14px; margin-bottom: 14px; }
.panel-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 10px; }
.panel-head h2 { margin: 0; font-size: 16px; }
.error-box { background: rgba(127,29,29,0.35); border: 1px solid rgba(248,113,113,0.45); color: #fecaca; border-radius: 10px; padding: 8px 12px; font-size: 12px; margin-bottom: 10px; }
.grid-form { display: grid; grid-template-columns: repeat(auto-fit, minmax(155px, 1fr)); gap: 10px; align-items: end; }
.field { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: #cbd5e1; }
.field.check { flex-direction: row; align-items: center; gap: 8px; min-height: 38px; }
input, select, button { border-radius: 10px; border: 1px solid rgba(148,163,214,0.28); background: #0a0f20; color: #eef2ff; padding: 8px 10px; font-size: 13px; }
button { cursor: pointer; }
button.primary { background: #6d4aff; border-color: #7c5cff; font-weight: 600; }
button.danger { border-color: rgba(248,113,113,0.4); color: #fca5a5; }
.toolbar { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }
.search-input { flex: 1; min-width: 170px; }
.list { display: grid; gap: 8px; }
.item { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 10px; background: #0a0f20; border: 1px solid rgba(148,163,214,0.14); border-radius: 10px; padding: 10px 12px; }
.item-body { min-width: 0; flex: 1; }
.item-meta { display: flex; flex-wrap: wrap; gap: 6px 12px; margin-top: 4px; font-size: 12px; color: #94a3b8; }
.item-actions { display: flex; gap: 6px; flex-shrink: 0; }
.empty { color: #94a3b8; text-align: center; font-size: 13px; }
`,
    },
    {
      path: 'src/main.tsx',
      language: 'typescript',
      content: `import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import App from './App';
import './index.css';

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
`,
    },
    {
      path: 'src/App.tsx',
      language: 'typescript',
      content: appTsx,
    },
    {
      path: 'app.spec.json',
      language: 'json',
      content: JSON.stringify(spec, null, 2) + '\n',
    },
    {
      path: 'README.md',
      language: 'markdown',
      content: `# ${spec.appName}

สร้างจากตัวสร้างแอป deterministic ของ ZYRQUEN App Builder (\`planSource: deterministic_template\`, \`isAiGenerated: false\`)

- ข้อมูลหลัก (Entity): \`${spec.entityName}\` (${spec.entityLabel})
- จำนวนฟิลด์: ${spec.fields.length} (${spec.fields.map((f) => `${f.name}:${f.type}`).join(', ')})
- Web Build: React + Vite + TypeScript (ต้องรันผ่าน Worker ที่ผ่านประตูความปลอดภัย)
- Android APK: วาง \`capacitor.config.ts\` ไว้รองรับขั้นตอนถัดไป (ต้องมี Java + Android SDK + Gradle บน Worker จริง)
- ความปลอดภัย: ไม่มี Secret ฝังในโค้ด ใช้เฉพาะ dependency ใน allowlist
`,
    },
  ];
}
