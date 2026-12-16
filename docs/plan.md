# ZYRQUEN Verified Repository Repair Platform — UI Implementation Plan

## Scope
ปรับ frontend เดิมให้สื่อสารผลิตภัณฑ์ Verified Repository Repair & Software Engineering Platform โดยรักษา React 19, Vite, TypeScript, Tailwind CSS, lucide-react, motion, Vitest และ API/Auth/monitoring เดิม ไม่แตะ Training Pipeline, Checkpoint 10056, Dataset, Governance Records หรือ Native Model Weights

## Implementation approach
- Reuse `App.tsx` query-parameter routing, `AppShell`, existing view components, `apiRequest`, auth/health checks, online/offline handling, theme and performance monitoring.
- Add repository-repair information architecture around existing routes without inventing backend contracts. Existing API-backed values remain the only source of truth; unavailable repository/test/evidence/approval data render as `BLOCKED`, `PENDING`, `NOT RUN`, `NO EVIDENCE` or `UNVERIFIED`.
- Make Home a compact operational dashboard, Projects a repository center, and Workspace the repair flow. Add clearly labeled UI states for Inspect, Analyze, Repair, Review Diff, Test, Evidence and Approval where backend capability exists or is explicitly unavailable.
- Preserve direct URL refresh behavior by extending the existing query-parameter route parser rather than replacing it with a second router.
- Use responsive layout tiers: 320–359 small mobile, 360–767 mobile, 768–1023 tablet, 1024–1439 desktop, 1440+ wide desktop. Mobile uses bottom navigation and full-screen workspace; desktop uses professional sidebar, project context, split panels and keyboard shortcuts.
- Keep all touch targets at least 44px on compact screens, use safe-area utilities, focus-visible states, semantic landmarks, and prevent horizontal overflow.

## Design system
- **Design movement:** operational dark-console minimalism with restrained indigo accents.
- **Core principles:** evidence before confidence; dense but legible information; progressive disclosure; mobile-first touch clarity.
- **Color philosophy:** graphite/deep navy surfaces establish trust and reduce visual noise; indigo/electric violet identify actions and active context; green/yellow/red/gray are reserved for verified status semantics.
- **Layout paradigm:** persistent navigation and context rail on desktop; stacked status cards and bottom actions on mobile; split-view only when width supports it.
- **Signature elements:** repository context rail, status chips with explicit provenance, and an evidence timeline/stepper for the repair workflow.
- **Interaction philosophy:** every primary action either calls an existing API or visibly explains why it is blocked; no silent fallbacks or decorative controls without actions.
- **Animation:** short compositor-only transitions for route changes and status updates; respect `prefers-reduced-motion`; no excessive glow.
- **Typography:** existing Noto Sans Thai / system sans for UI and existing monospace for code, logs and hashes; use tabular numerals for counts.
- **Brand essence:** a verified repair cockpit for engineers who need auditable repository changes. Personality: precise, calm, accountable.
- **Brand voice:** direct and evidence-led. Example: “ตรวจจาก repository จริง” and “ยังยืนยันไม่ได้ — ไม่มีหลักฐานจาก backend”.

## Project structure
- `src/App.tsx`: route state, auth/health, API-backed data orchestration.
- `src/components/AppShell.tsx`: responsive navigation, project context and global chrome.
- `src/components/HomeView.tsx`: operational dashboard and real API states.
- `src/components/IntelligenceWorkspaceViews.tsx` / `WorkspaceView.tsx`: project and repair workspaces, reused and relabeled for engineering workflow.
- `src/index.css`: shared tokens, responsive tiers, safe areas, focus and overflow rules.
- `public/manus-routes.json`: source route manifest for preview and direct-route verification.

## Required validation
Run the existing `npm run typecheck`, `npm run lint`, `npm run test`, and `npm run build` commands. Start the real app through the declared Webdev runtime and capture source-rendered screenshots at mobile, tablet and desktop widths. Report backend-connected behavior and blocked states separately; never report an unrun check as PASS.
