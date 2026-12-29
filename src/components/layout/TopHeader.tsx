import { Menu, Plus } from 'lucide-react';
import type { RouteKey } from '../../types/zyrquen';
import { NAV_ITEMS } from './Sidebar';
import { ZyrquenLogo } from '../brand/ZyrquenLogo';

interface TopHeaderProps {
  activeRoute: RouteKey;
  activeProjectName?: string;
  onOpenMobileMenu: () => void;
  onCreateProject: () => void;
  onNavigateHome: () => void;
}

export function TopHeader({
  activeRoute,
  activeProjectName,
  onOpenMobileMenu,
  onCreateProject,
  onNavigateHome,
}: TopHeaderProps) {
  const currentItem = NAV_ITEMS.find((item) => item.key === activeRoute);
  const pageTitle = currentItem?.label ?? 'หน้าหลัก';

  return (
    <header className="sticky top-0 z-30 h-14 bg-[#0b111d]/95 backdrop-blur-md border-b border-[rgba(148,163,184,0.12)] px-4 sm:px-6 flex items-center justify-between gap-4 shrink-0">
      <div className="flex items-center gap-3 min-w-0">
        <button
          type="button"
          onClick={onOpenMobileMenu}
          className="lg:hidden w-10 h-10 -ml-1.5 rounded-lg flex items-center justify-center text-[#9aa7b8] hover:text-[#edf2f7] hover:bg-[#131c2c] transition-colors shrink-0"
          aria-label="เปิดเมนูนำทาง"
        >
          <Menu className="w-5 h-5" />
        </button>

        <button
          type="button"
          onClick={onNavigateHome}
          className="lg:hidden shrink-0 rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#22d3ee]"
          aria-label="ZYRQUEN หน้าหลัก"
        >
          <ZyrquenLogo size={40} className="w-10 h-7" title="ZYRQUEN logo" />
        </button>
        <nav aria-label="Breadcrumb" className="flex items-center gap-2 text-sm min-w-0">
          <button
            type="button"
            onClick={onNavigateHome}
            className="text-[#8796a9] hover:text-[#edf2f7] transition-colors whitespace-nowrap shrink-0 font-medium hidden sm:inline"
            style={{ fontFamily: 'var(--font-display)' }}
          >
            ZYRQUEN
          </button>
          <span className="text-[#4f5d70] hidden sm:inline" aria-hidden="true">
            /
          </span>
          <span className="text-[#edf2f7] font-semibold whitespace-nowrap truncate">
            {pageTitle}
          </span>
          {(activeRoute === 'workspace' || activeRoute === 'terminal') && activeProjectName && (
            <>
              <span className="text-[#4f5d70] hidden md:inline" aria-hidden="true">
                /
              </span>
              <span className="text-[#9aa7b8] hidden md:inline truncate max-w-[260px]">
                {activeProjectName}
              </span>
            </>
          )}
        </nav>
      </div>

      <button
        type="button"
        onClick={onCreateProject}
        className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg bg-[#7aa7d9] hover:bg-[#90b9e5] text-[#07101c] text-xs sm:text-[13px] font-semibold transition-colors whitespace-nowrap shrink-0 cursor-pointer"
      >
        <Plus className="w-4 h-4 shrink-0" />
        <span className="hidden sm:inline">สร้างโปรเจกต์ใหม่</span>
        <span className="sm:hidden">สร้างใหม่</span>
      </button>
    </header>
  );
}
