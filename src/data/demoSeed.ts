import type { ZyrquenSnapshot } from '../types/zyrquen';

const MB = 1024 * 1024;
const KB = 1024;

export const DEMO_SEED_SNAPSHOT: ZyrquenSnapshot = {
  preferences: {
    displayName: 'ผู้ใช้งานต้นแบบ',
    roleLabel: 'Product Workspace',
    defaultRoute: 'home',
    sidebarCollapsedByDefault: false,
    compactDensity: false,
    reduceMotion: false,
    storageQuotaBytes: 5 * 1024 * MB, // 5 GB Demo Quota
  },
  projects: [
    {
      id: 'proj-ops-portal',
      name: 'พอร์ทัลจัดการขั้นตอนงานทีม',
      description: 'ออกแบบโครงสร้างหน้าจอ เอกสารคู่มือ และชุดข้อมูลต้นแบบสำหรับติดตามงานภายในองค์กร',
      category: 'ออกแบบผลิตภัณฑ์',
      status: 'active',
      owner: 'ทีมผลิตภัณฑ์',
      createdAt: '2026-12-08T09:15:00+07:00',
      updatedAt: '2026-12-27T14:20:00+07:00',
      isDemoData: true,
    },
    {
      id: 'proj-doc-standard',
      name: 'มาตรฐานเอกสารและไฟล์ส่งมอบ',
      description: 'รวบรวมโครงร่างรายงาน ตารางรายการตรวจสอบ และแบบฟอร์มส่งต่อระหว่างฝ่ายออกแบบและพัฒนา',
      category: 'เอกสารและกระบวนการ',
      status: 'active',
      owner: 'ทีมปฏิบัติการ',
      createdAt: '2026-12-12T10:30:00+07:00',
      updatedAt: '2026-12-26T17:45:00+07:00',
      isDemoData: true,
    },
    {
      id: 'proj-customer-research',
      name: 'สรุปผลการสัมภาษณ์ผู้ใช้รอบแรก',
      description: 'จัดเก็บประเด็นปัญหาที่พบบ่อย ตารางเปรียบเทียบความต้องการ และรายการสมมติฐานที่ต้องตรวจสอบ',
      category: 'วิจัยผู้ใช้',
      status: 'draft',
      owner: 'ทีมวิจัยผลิตภัณฑ์',
      createdAt: '2026-12-18T11:00:00+07:00',
      updatedAt: '2026-12-24T16:10:00+07:00',
      isDemoData: true,
    },
    {
      id: 'proj-vendor-sheet',
      name: 'ทะเบียนคู่ค้าและข้อมูลอ้างอิง',
      description: 'ตารางข้อมูลตัวอย่างสำหรับทดสอบการจัดหมวดหมู่ไฟล์ ค้นหา และตรวจสอบความครบถ้วนก่อนเชื่อมต่อระบบจริง',
      category: 'จัดการข้อมูล',
      status: 'paused',
      owner: 'ทีมบริหารงาน',
      createdAt: '2026-11-28T08:45:00+07:00',
      updatedAt: '2026-12-19T13:05:00+07:00',
      isDemoData: true,
    },
  ],
  files: [
    {
      id: 'file-ops-brief',
      projectId: 'proj-ops-portal',
      name: 'project-brief.md',
      folder: 'documents',
      format: 'markdown',
      sizeBytes: 184 * KB,
      createdAt: '2026-12-08T09:20:00+07:00',
      updatedAt: '2026-12-27T14:12:00+07:00',
      isDemoData: true,
      content: `# สรุปขอบเขตงาน: พอร์ทัลจัดการขั้นตอนงานทีม

เอกสารนี้เป็นข้อมูลตัวอย่าง (Demo Data) เพื่อทดสอบการอ่าน แก้ไข และบันทึกเอกสารภายใน Workspace ของ ZYRQUEN

## เป้าหมายหลัก
- รวมเอกสารงาน ตารางข้อมูล และรายการตรวจสอบไว้ในหน้าจอเดียว
- ลดความสับสนของเวอร์ชันไฟล์ระหว่างทีมออกแบบและทีมพัฒนา
- เตรียมโครงสร้างข้อมูลให้พร้อมเชื่อมต่อ Backend API ในระยะถัดไป

## ขอบเขตระยะแรก
1. โครงสร้าง Sidebar แบบเปิด–ปิดได้ รองรับ Desktop, Tablet และ Mobile
2. ระบบจัดการโปรเจกต์และการสลับหน้าแบบไม่ต้องโหลดใหม่
3. หน้าต่าง Workspace ที่เปิด–ปิดแผงเครื่องมือและกิจกรรมได้ตามต้องการ`,
    },
    {
      id: 'file-ops-checklist',
      projectId: 'proj-ops-portal',
      name: 'design-review-checklist',
      folder: 'templates',
      format: 'checklist',
      sizeBytes: 42 * KB,
      createdAt: '2026-12-10T10:00:00+07:00',
      updatedAt: '2026-12-27T11:30:00+07:00',
      isDemoData: true,
      content: 'รายการตรวจสอบก่อนส่งมอบต้นแบบหน้าจอ (Demo Data)',
      checklist: [
        { id: 'chk-1', text: 'ตรวจสอบความคมชัดตัวอักษรภาษาไทยบนพื้นหลังสีเข้ม', done: true },
        { id: 'chk-2', text: 'ทดสอบการยุบและขยาย Sidebar บนหน้าจอ 1440px และ 1280px', done: true },
        { id: 'chk-3', text: 'ทดสอบ Drawer พร้อม Overlay และปุ่มปิดบนมือถือ 390px', done: false },
        { id: 'chk-4', text: 'ยืนยันว่าทุกปุ่มและเมนูมีพฤติกรรมรองรับครบถ้วน', done: false },
        { id: 'chk-5', text: 'จัดเตรียมสัญญาข้อมูล (API Schema) สำหรับเชื่อมต่อเซิร์ฟเวอร์ภายหลัง', done: false },
      ],
    },
    {
      id: 'file-ops-sample-csv',
      projectId: 'proj-ops-portal',
      name: 'sample-tasks-export.csv',
      folder: 'datasets',
      format: 'csv',
      sizeBytes: 640 * KB,
      createdAt: '2026-12-14T15:10:00+07:00',
      updatedAt: '2026-12-26T10:40:00+07:00',
      isDemoData: true,
      content: `รหัสงาน,หัวข้อ,ผู้รับผิดชอบ,สถานะ,กำหนดส่ง
T-101,ออกแบบโครงสร้างหน้าหลัก,ฝ่ายออกแบบ,เสร็จสิ้น,2026-12-20
T-102,กำหนดมาตรฐานสีและตัวอักษร,ฝ่ายออกแบบ,เสร็จสิ้น,2026-12-22
T-103,พัฒนา Sidebar แบบ Drawer มือถือ,ฝ่ายพัฒนา,กำลังดำเนินการ,2026-12-29
T-104,ออกแบบตารางข้อมูลตัวอย่าง,ฝ่ายข้อมูล,รอดำเนินการ,2026-12-30
T-105,เตรียมเอกสารเชื่อมต่อ API,ฝ่ายระบบ,แบบร่าง,2027-01-05
T-106,ทดสอบการใช้งานจริงบน Tablet,ฝ่ายคุณภาพ,รอดำเนินการ,2027-01-06`,
    },
    {
      id: 'file-ops-config',
      projectId: 'proj-ops-portal',
      name: 'workspace-schema-draft.json',
      folder: 'notes',
      format: 'json',
      sizeBytes: 96 * KB,
      createdAt: '2026-12-19T13:20:00+07:00',
      updatedAt: '2026-12-25T09:15:00+07:00',
      isDemoData: true,
      content: `{
  "schemaNote": "Demo Data — ตัวอย่างโครงสร้างข้อมูลสำหรับเชื่อมต่อ API ในอนาคต",
  "version": "draft-1",
  "entities": [
    "projects",
    "workspace_files",
    "resources",
    "activity_logs"
  ],
  "backendConnected": false
}`,
    },
    {
      id: 'file-doc-guideline',
      projectId: 'proj-doc-standard',
      name: 'handoff-standard.md',
      folder: 'documents',
      format: 'markdown',
      sizeBytes: 256 * KB,
      createdAt: '2026-12-12T11:00:00+07:00',
      updatedAt: '2026-12-26T17:40:00+07:00',
      isDemoData: true,
      content: `# มาตรฐานการส่งมอบไฟล์ (Demo Data)

## การตั้งชื่อไฟล์
- ใช้ตัวพิมพ์เล็กภาษาอังกฤษและขีดกลาง (-) เพื่อให้ใช้งานข้ามระบบได้สะดวก
- หลีกเลี่ยงการใช้ช่องว่างและอักขระพิเศษในชื่อไฟล์ชุดข้อมูล

## โครงสร้างโฟลเดอร์แนะนำ
- documents: เอกสารสรุปโครงการและข้อตกลง
- datasets: ไฟล์ตาราง CSV หรือ JSON สำหรับตรวจสอบ
- templates: แบบฟอร์มและรายการตรวจสอบที่ใช้ซ้ำ
- notes: บันทึกการประชุมและข้อสังเกตระหว่างทำงาน`,
    },
    {
      id: 'file-research-summary',
      projectId: 'proj-customer-research',
      name: 'interview-notes-batch-01.md',
      folder: 'notes',
      format: 'markdown',
      sizeBytes: 312 * KB,
      createdAt: '2026-12-18T14:00:00+07:00',
      updatedAt: '2026-12-24T16:10:00+07:00',
      isDemoData: true,
      content: `# บันทึกการสัมภาษณ์ผู้ใช้ (Demo Data)

ข้อมูลตัวอย่างเพื่อแสดงรูปแบบการจัดเก็บเอกสารวิจัยภายในโปรเจกต์

## ประเด็นที่พบซ้ำ
- ผู้ใช้ต้องการเห็นภาพรวมโปรเจกต์และไฟล์ล่าสุดทันทีหลังเปิดหน้าหลัก
- บนมือถือควรสลับระหว่างรายการไฟล์และพื้นที่ทำงานได้ง่ายโดยไม่บังหน้าจอ
- ข้อมูลตัวอย่างต้องแยกออกจากข้อมูลจริงอย่างชัดเจน`,
    },
    {
      id: 'file-vendor-csv',
      projectId: 'proj-vendor-sheet',
      name: 'reference-vendors-demo.csv',
      folder: 'datasets',
      format: 'csv',
      sizeBytes: 1.2 * MB,
      createdAt: '2026-11-28T09:10:00+07:00',
      updatedAt: '2026-12-19T13:05:00+07:00',
      isDemoData: true,
      content: `รหัส,หมวดหมู่,ชื่อตัวอย่าง,สถานะข้อมูล
V-01,บริการคลาวด์,ตัวอย่างผู้ให้บริการ A,Demo Data
V-02,ออกแบบระบบ,ตัวอย่างสตูดิโอ B,Demo Data
V-03,ตรวจสอบคุณภาพ,ตัวอย่างทีม C,Demo Data
V-04,โลจิสติกส์,ตัวอย่างพาร์ตเนอร์ D,Demo Data`,
    },
  ],
  resources: [
    {
      id: 'res-1',
      name: 'คู่มือโครงสร้าง UI และระบบกริด.pdf',
      category: 'document',
      format: 'PDF',
      sizeBytes: 4.8 * MB,
      description: 'เอกสารตัวอย่างกำหนดระยะห่าง ขนาดฟอนต์ และมาตรฐานการวางองค์ประกอบบน Desktop และ Mobile',
      projectId: 'proj-ops-portal',
      contentPreview: 'เนื้อหาตัวอย่าง (Demo Data): มาตรฐาน Spacing Scale 4/8/12/16/24/32px, Touch Target ขั้นต่ำ 44px บนมือถือ และระบบ Contrast ระดับ AA',
      addedAt: '2026-12-21T10:30:00+07:00',
      isDemoData: true,
    },
    {
      id: 'res-2',
      name: 'ชุดข้อมูลรายการงานตัวอย่าง-Q4.csv',
      category: 'dataset',
      format: 'CSV',
      sizeBytes: 18.4 * MB,
      description: 'ไฟล์ตารางตัวอย่างสำหรับทดลองค้นหา กรอง และนำเข้าไปยังเครื่องมือ CSV Inspector',
      projectId: 'proj-ops-portal',
      contentPreview: 'รหัส,หัวข้อ,ทีม,สถานะ\nD-01,จัดโครงสร้างข้อมูล,Product,พร้อมใช้งาน\nD-02,ตรวจสอบหน้าจอ,Design,พร้อมใช้งาน',
      addedAt: '2026-12-23T14:20:00+07:00',
      isDemoData: true,
    },
    {
      id: 'res-3',
      name: 'เทมเพลตสรุปการประชุมรายสัปดาห์.md',
      category: 'template',
      format: 'MD',
      sizeBytes: 64 * KB,
      description: 'โครงร่าง Markdown สำหรับจดวาระการประชุม การตัดสินใจ และรายการติดตามงาน',
      projectId: 'proj-doc-standard',
      contentPreview: '# สรุปการประชุม\n- วาระที่ 1:\n- ข้อสรุป:\n- ผู้รับผิดชอบถัดไป:',
      addedAt: '2026-12-24T09:15:00+07:00',
      isDemoData: true,
    },
    {
      id: 'res-4',
      name: 'โครงร่างสัญญาข้อมูลAPI-Draft.json',
      category: 'reference',
      format: 'JSON',
      sizeBytes: 1.6 * MB,
      description: 'ไฟล์อ้างอิงตัวอย่างโครงสร้าง Request/Response สำหรับขั้นตอนเชื่อมต่อ Backend ภายหลัง',
      projectId: 'proj-doc-standard',
      contentPreview: '{\n  "note": "Demo Data — ยังไม่มีการเชื่อมต่อ API จริง",\n  "resources": ["projects", "files", "activities"]\n}',
      addedAt: '2026-12-25T16:40:00+07:00',
      isDemoData: true,
    },
    {
      id: 'res-5',
      name: 'คลังไฟล์ต้นแบบและบันทึกสำรอง.zip',
      category: 'dataset',
      format: 'ZIP',
      sizeBytes: 142.5 * MB,
      description: 'ชุดไฟล์สำรองตัวอย่างเพื่อแสดงสัดส่วนพื้นที่จัดเก็บข้อมูลบนหน้า Dashboard',
      projectId: 'proj-customer-research',
      contentPreview: 'รายการไฟล์ตัวอย่างในชุดสำรอง: notes/, transcripts/, charts-draft/ (Demo Data)',
      addedAt: '2026-12-26T11:05:00+07:00',
      isDemoData: true,
    },
    {
      id: 'res-6',
      name: 'เช็กลิสต์เตรียมเปิดทดสอบกับผู้ใช้.md',
      category: 'template',
      format: 'MD',
      sizeBytes: 92 * KB,
      description: 'รายการคำถามและขั้นตอนตรวจสอบความพร้อมก่อนส่งลิงก์ต้นแบบให้กลุ่มทดลองใช้งาน',
      projectId: 'proj-customer-research',
      contentPreview: '# เช็กลิสต์ก่อนทดสอบ\n1. เตรียมโจทย์การทดสอบ\n2. แจ้งว่าเป็น Demo Data\n3. จดบันทึกจุดที่ผู้ใช้ลังเล',
      addedAt: '2026-12-27T09:50:00+07:00',
      isDemoData: true,
    },
  ],
  activities: [
    {
      id: 'act-1',
      title: 'อัปเดตเอกสาร project-brief.md',
      detail: 'ปรับปรุงรายละเอียดขอบเขตระยะแรกในโปรเจกต์พอร์ทัลจัดการขั้นตอนงานทีม',
      category: 'file',
      projectId: 'proj-ops-portal',
      timestamp: '2026-12-27T14:12:00+07:00',
      isDemoData: true,
    },
    {
      id: 'act-2',
      title: 'เพิ่มเช็กลิสต์เตรียมเปิดทดสอบกับผู้ใช้',
      detail: 'บันทึกเป็นทรัพยากรพร้อมใช้งานใน Data & Resources',
      category: 'resource',
      projectId: 'proj-customer-research',
      timestamp: '2026-12-27T09:50:00+07:00',
      isDemoData: true,
    },
    {
      id: 'act-3',
      title: 'ปรับปรุงเอกสาร handoff-standard.md',
      detail: 'เพิ่มข้อแนะนำการตั้งชื่อไฟล์และโครงสร้างโฟลเดอร์มาตรฐาน',
      category: 'file',
      projectId: 'proj-doc-standard',
      timestamp: '2026-12-26T17:40:00+07:00',
      isDemoData: true,
    },
    {
      id: 'act-4',
      title: 'บันทึกไฟล์ชุดข้อมูลตัวอย่างสำหรับทดสอบ',
      detail: 'เพิ่มไฟล์คลังต้นแบบขนาด 142.5 MB (Demo Data)',
      category: 'resource',
      projectId: 'proj-customer-research',
      timestamp: '2026-12-26T11:05:00+07:00',
      isDemoData: true,
    },
    {
      id: 'act-5',
      title: 'สร้างโปรเจกต์สรุปผลการสัมภาษณ์ผู้ใช้รอบแรก',
      detail: 'สถานะเริ่มต้น: แบบร่าง',
      category: 'project',
      projectId: 'proj-customer-research',
      timestamp: '2026-12-18T11:00:00+07:00',
      isDemoData: true,
    },
  ],
};
