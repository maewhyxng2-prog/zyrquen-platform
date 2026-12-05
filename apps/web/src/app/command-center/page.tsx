"use client";

import { FormEvent, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Icon, type IconName } from "@/components/Icon";
import { StatusBadge } from "@/components/StatusBadge";
import { usePlatformHealth } from "@/hooks/usePlatformHealth";
import styles from "./page.module.css";

type Destination = {
  href: string;
  eyebrow: string;
  title: string;
  description: string;
  icon: IconName;
};

const destinations: Destination[] = [
  {
    href: "/workspace",
    eyebrow: "NATIVE INTELLIGENCE",
    title: "Intelligence Workspace",
    description: "ส่งคำสั่ง วิเคราะห์ปัญหา และทำงานกับ Native Model",
    icon: "sparkles",
  },
  {
    href: "/capabilities",
    eyebrow: "MODEL EVALUATION",
    title: "Evaluation & Capabilities",
    description: "ดูขอบเขตความสามารถและผลประเมินที่ระบบเปิดเผยจริง",
    icon: "gauge",
  },
  {
    href: "/knowledge",
    eyebrow: "KNOWLEDGE",
    title: "Knowledge Center",
    description: "เข้าถึงพื้นที่ความรู้และข้อมูลของแพลตฟอร์ม",
    icon: "book",
  },
  {
    href: "/system",
    eyebrow: "OPERATIONS",
    title: "System Health",
    description: "ตรวจสอบ API, Native Runtime และบริการที่เชื่อมต่อ",
    icon: "activity",
  },
  {
    href: "/developer",
    eyebrow: "DEVELOPER",
    title: "API Management",
    description: "จัดการเครื่องมือสำหรับนักพัฒนาและการเชื่อมต่อ",
    icon: "code",
  },
];

function healthLabel(ready: boolean, loading: boolean, error?: string | null) {
  if (loading) return "กำลังตรวจสอบ";
  if (ready) return "พร้อมใช้งาน";
  if (error) return "ตรวจสอบไม่สำเร็จ";
  return "ยังไม่พร้อมใช้งาน";
}

export default function CommandCenterPage() {
  const router = useRouter();
  const [prompt, setPrompt] = useState("");
  const {
    apiHealth,
    nativeHealth,
    apiError,
    nativeError,
    loading,
    lastChecked,
    refresh,
  } = usePlatformHealth();

  const apiReady = apiHealth?.status === "healthy";
  const nativeReady = Boolean(nativeHealth?.inference_available);
  const overallReady = apiReady && nativeReady;
  const version = nativeHealth?.platform_version || nativeHealth?.model_version;

  function openWorkspace(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const value = prompt.trim();
    router.push(value ? `/workspace?prompt=${encodeURIComponent(value)}` : "/workspace");
  }

  return (
    <main className={styles.page}>
      <section className={styles.hero}>
        <div className={styles.heroCopy}>
          <div className={styles.eyebrow}>
            <span className={styles.liveDot} />
            ZYRQUEN Ω∞ / COMMAND CENTER
          </div>
          <h1>ศูนย์ควบคุม ZYRQUEN</h1>
          <p>
            พื้นที่เดียวสำหรับสั่งงาน Native Intelligence ตรวจสอบระบบ
            และเข้าถึงเครื่องมือหลักของแพลตฟอร์ม
          </p>
        </div>
        <div className={styles.heroStatus}>
          <StatusBadge tone={overallReady ? "good" : "warn"} icon="activity">
            {overallReady ? "Native AI พร้อมใช้งาน" : "ระบบยังไม่พร้อมครบทุกส่วน"}
          </StatusBadge>
          <span>
            {version ? `Model · ${version}` : "Model version ยังไม่รายงาน"}
          </span>
          <span>
            {lastChecked
              ? `อัปเดตล่าสุด ${lastChecked.toLocaleTimeString("th-TH", {
                  hour: "2-digit",
                  minute: "2-digit",
                })}`
              : "ยังไม่มีเวลาตรวจสอบ"}
          </span>
        </div>
      </section>

      <section className={styles.statusGrid} aria-label="สถานะบริการจริง">
        <article className={styles.statusCard}>
          <div className={styles.statusCardTop}>
            <span className={styles.statusIcon}><Icon name="server" size={18} /></span>
            <StatusBadge tone={apiReady ? "good" : "warn"}>
              {healthLabel(apiReady, loading, apiError)}
            </StatusBadge>
          </div>
          <span className={styles.cardLabel}>API SERVICE</span>
          <strong>{apiHealth?.service || "ZYRQUEN API"}</strong>
          <small>{apiError || (apiReady ? "เชื่อมต่อ API สำเร็จ" : "รอข้อมูลจาก /health")}</small>
        </article>

        <article className={styles.statusCard}>
          <div className={styles.statusCardTop}>
            <span className={styles.statusIcon}><Icon name="cpu" size={18} /></span>
            <StatusBadge tone={nativeReady ? "good" : "warn"}>
              {healthLabel(nativeReady, loading, nativeError)}
            </StatusBadge>
          </div>
          <span className={styles.cardLabel}>NATIVE MODEL RUNTIME</span>
          <strong>{nativeHealth?.runtime_status || "Native Runtime"}</strong>
          <small>{nativeError || nativeHealth?.authority || "รอข้อมูลจาก Native Health Endpoint"}</small>
        </article>
      </section>

      <section className={styles.commandPanel}>
        <div className={styles.sectionHeading}>
          <div>
            <span className={styles.cardLabel}>START A TASK</span>
            <h2>เริ่มทำงาน</h2>
          </div>
          <StatusBadge tone="info" icon="lock">Online runtime only</StatusBadge>
        </div>
        <form className={styles.promptForm} onSubmit={openWorkspace}>
          <label className={styles.srOnly} htmlFor="command-prompt">
            คำสั่งสำหรับ Native Model
          </label>
          <textarea
            id="command-prompt"
            value={prompt}
            onChange={(event) => setPrompt(event.target.value)}
            placeholder="พิมพ์เป้าหมายหรือคำสั่งที่ต้องการให้ ZYRQUEN ดำเนินการ..."
            rows={3}
            maxLength={4096}
          />
          <div className={styles.promptFooter}>
            <span>คำสั่งจะเปิดใน Intelligence Workspace</span>
            <button className={styles.primaryButton} type="submit">
              เปิด Workspace <Icon name="arrow-up-right" size={16} />
            </button>
          </div>
        </form>
      </section>

      <section className={styles.destinations}>
        <div className={styles.sectionHeading}>
          <div>
            <span className={styles.cardLabel}>PLATFORM MODULES</span>
            <h2>โมดูลของแพลตฟอร์ม</h2>
          </div>
          <button
            className={styles.refreshButton}
            disabled={loading}
            onClick={() => void refresh()}
            type="button"
          >
            <Icon name="activity" size={15} />
            {loading ? "กำลังตรวจสอบ" : "รีเฟรชสถานะ"}
          </button>
        </div>
        <div className={styles.destinationGrid}>
          {destinations.map((item) => (
            <Link className={styles.destinationCard} href={item.href} key={item.href}>
              <span className={styles.destinationIcon}><Icon name={item.icon} size={19} /></span>
              <span className={styles.destinationEyebrow}>{item.eyebrow}</span>
              <strong>{item.title}</strong>
              <span className={styles.destinationDescription}>{item.description}</span>
              <span className={styles.destinationArrow}>เปิดโมดูล <Icon name="arrow-right" size={14} /></span>
            </Link>
          ))}
        </div>
      </section>

      <footer className={styles.footer}>
        <span>ZYRQUEN Ω∞</span>
        <span>สถานะและข้อมูลแสดงจากบริการที่เชื่อมต่อจริงเท่านั้น</span>
      </footer>
    </main>
  );
}
