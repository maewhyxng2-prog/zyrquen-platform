import { useCallback, useEffect, useState } from 'react';
import type { ZyrquenTheme } from './theme';

export type AccentPresetId = 'purple-blue' | 'indigo-cyan' | 'royal-violet';
export type UiDensity = 'comfortable' | 'compact';
export type UiLanguage = 'bilingual' | 'th' | 'en';

export interface UiPreferences {
  accentPreset: AccentPresetId;
  density: UiDensity;
  sidebarCollapsed: boolean;
  showWorkspaceSidebar: boolean;
  showWorkspaceSecondaryBar: boolean;
  language: UiLanguage;
  showHeroEmblem: boolean;
  showQuickActions: boolean;
  ambientGlow: boolean;
  heroTitle: string;
  heroSubtitle: string;
  composerPlaceholder: string;
}

export const DEFAULT_UI_PREFERENCES: UiPreferences = {
  accentPreset: 'indigo-cyan',
  density: 'comfortable',
  sidebarCollapsed: false,
  showWorkspaceSidebar: true,
  showWorkspaceSecondaryBar: false,
  language: 'bilingual',
  showHeroEmblem: false,
  showQuickActions: false,
  ambientGlow: false,
  heroTitle: 'ZYRQUEN Ω∞',
  heroSubtitle: '',
  composerPlaceholder: 'สั่งงาน ZYRQUEN หรือพิมพ์ /research, /training, /evidence...',
};

export interface AccentPresetConfig {
  id: AccentPresetId;
  label: string;
  swatch: string;
  dark: {
    primary: string;
    primaryHover: string;
    accent: string;
    accentHover: string;
    focus: string;
    gradientBrand: string;
    gradientAurora: string;
  };
  light: {
    primary: string;
    primaryHover: string;
    accent: string;
    accentHover: string;
    focus: string;
    gradientBrand: string;
    gradientAurora: string;
  };
}

export const ACCENT_PRESETS: Record<AccentPresetId, AccentPresetConfig> = {
  'purple-blue': {
    id: 'purple-blue',
    label: 'Electric Blue · Cyan',
    swatch: '#1D6BFF',
    dark: {
      primary: '#1D6BFF',
      primaryHover: '#2E7BFF',
      accent: '#38BDF8',
      accentHover: '#7DD3FC',
      focus: '#38BDF8',
      gradientBrand: 'linear-gradient(135deg, #1D6BFF 0%, #38BDF8 100%)',
      gradientAurora: 'linear-gradient(90deg, #16305B 0%, #1D6BFF 50%, #38BDF8 100%)',
    },
    light: {
      primary: '#1D4ED8',
      primaryHover: '#1E40AF',
      accent: '#0284C7',
      accentHover: '#0369A1',
      focus: '#1D4ED8',
      gradientBrand: 'linear-gradient(135deg, #1D4ED8 0%, #0284C7 100%)',
      gradientAurora: 'linear-gradient(90deg, #C3D6F0 0%, #1D4ED8 50%, #0284C7 100%)',
    },
  },
  'indigo-cyan': {
    id: 'indigo-cyan',
    label: 'Deep Indigo · Ice Cyan',
    swatch: '#22D3EE',
    dark: {
      primary: '#2563EB',
      primaryHover: '#3B82F6',
      accent: '#22D3EE',
      accentHover: '#67E8F9',
      focus: '#22D3EE',
      gradientBrand: 'linear-gradient(135deg, #2563EB 0%, #22D3EE 100%)',
      gradientAurora: 'linear-gradient(90deg, #172554 0%, #2563EB 50%, #22D3EE 100%)',
    },
    light: {
      primary: '#2563EB',
      primaryHover: '#1D4ED8',
      accent: '#0891B2',
      accentHover: '#0E7490',
      focus: '#2563EB',
      gradientBrand: 'linear-gradient(135deg, #2563EB 0%, #0891B2 100%)',
      gradientAurora: 'linear-gradient(90deg, #BFDBFE 0%, #2563EB 50%, #0891B2 100%)',
    },
  },
  'royal-violet': {
    id: 'royal-violet',
    label: 'Arctic Silver · Cobalt',
    swatch: '#60A5FA',
    dark: {
      primary: '#0284C7',
      primaryHover: '#0EA5E9',
      accent: '#93C5FD',
      accentHover: '#DBEAFE',
      focus: '#60A5FA',
      gradientBrand: 'linear-gradient(135deg, #0284C7 0%, #93C5FD 100%)',
      gradientAurora: 'linear-gradient(90deg, #0C2340 0%, #0284C7 50%, #93C5FD 100%)',
    },
    light: {
      primary: '#0369A1',
      primaryHover: '#075985',
      accent: '#2563EB',
      accentHover: '#1D4ED8',
      focus: '#0369A1',
      gradientBrand: 'linear-gradient(135deg, #0369A1 0%, #2563EB 100%)',
      gradientAurora: 'linear-gradient(90deg, #DBEAFE 0%, #0369A1 50%, #2563EB 100%)',
    },
  },
};

const STORAGE_KEY = 'zyrquen_ui_prefs_v6';
const V5_STORAGE_KEY = 'zyrquen_ui_prefs_v5';
const V4_STORAGE_KEY = 'zyrquen_ui_prefs_v4';
const V3_STORAGE_KEY = 'zyrquen_ui_prefs_v3';
const V2_STORAGE_KEY = 'zyrquen_ui_prefs_v2';
const LEGACY_STORAGE_KEY = 'zyrquen_ui_prefs_v1';
const PREFS_EVENT = 'zyrquen-ui-prefs-change';

function sanitizePrefs(raw: Partial<UiPreferences> | null | undefined): UiPreferences {
  if (!raw || typeof raw !== 'object') return DEFAULT_UI_PREFERENCES;
  return {
    accentPreset:
      raw.accentPreset === 'indigo-cyan' ||
      raw.accentPreset === 'royal-violet' ||
      raw.accentPreset === 'purple-blue'
        ? raw.accentPreset
        : DEFAULT_UI_PREFERENCES.accentPreset,
    density: raw.density === 'compact' ? 'compact' : 'comfortable',
    sidebarCollapsed:
      typeof raw.sidebarCollapsed === 'boolean'
        ? raw.sidebarCollapsed
        : DEFAULT_UI_PREFERENCES.sidebarCollapsed,
    showWorkspaceSidebar:
      typeof raw.showWorkspaceSidebar === 'boolean'
        ? raw.showWorkspaceSidebar
        : DEFAULT_UI_PREFERENCES.showWorkspaceSidebar,
    showWorkspaceSecondaryBar: Boolean(raw.showWorkspaceSecondaryBar),
    language:
      raw.language === 'th' || raw.language === 'en' || raw.language === 'bilingual'
        ? raw.language
        : DEFAULT_UI_PREFERENCES.language,
    showHeroEmblem:
      typeof raw.showHeroEmblem === 'boolean'
        ? raw.showHeroEmblem
        : DEFAULT_UI_PREFERENCES.showHeroEmblem,
    showQuickActions:
      typeof raw.showQuickActions === 'boolean'
        ? raw.showQuickActions
        : DEFAULT_UI_PREFERENCES.showQuickActions,
    ambientGlow: false,
    heroTitle:
      typeof raw.heroTitle === 'string' && raw.heroTitle.trim().length > 0
        ? raw.heroTitle.slice(0, 60)
        : DEFAULT_UI_PREFERENCES.heroTitle,
    heroSubtitle:
      typeof raw.heroSubtitle === 'string'
        ? raw.heroSubtitle.slice(0, 120)
        : DEFAULT_UI_PREFERENCES.heroSubtitle,
    composerPlaceholder:
      typeof raw.composerPlaceholder === 'string' && raw.composerPlaceholder.trim().length > 0
        ? raw.composerPlaceholder.slice(0, 120)
        : DEFAULT_UI_PREFERENCES.composerPlaceholder,
  };
}

export function getStoredUiPreferences(): UiPreferences {
  if (typeof window === 'undefined') return DEFAULT_UI_PREFERENCES;
  try {
    const currentRaw = window.localStorage.getItem(STORAGE_KEY);
    if (currentRaw) {
      return sanitizePrefs(JSON.parse(currentRaw) as Partial<UiPreferences>);
    }

    const v5Raw = window.localStorage.getItem(V5_STORAGE_KEY);
    const priorRaw =
      v5Raw ||
      window.localStorage.getItem(V4_STORAGE_KEY) ||
      window.localStorage.getItem(V3_STORAGE_KEY) ||
      window.localStorage.getItem(V2_STORAGE_KEY) ||
      window.localStorage.getItem(LEGACY_STORAGE_KEY);
    if (!priorRaw) return DEFAULT_UI_PREFERENCES;

    const priorPrefs = JSON.parse(priorRaw) as Partial<UiPreferences>;
    const migrated = sanitizePrefs({
      ...priorPrefs,
      accentPreset: DEFAULT_UI_PREFERENCES.accentPreset,
      ...(v5Raw
        ? {}
        : {
            sidebarCollapsed: false,
            showWorkspaceSidebar: true,
            ambientGlow: false,
            showHeroEmblem: false,
            heroSubtitle: '',
            composerPlaceholder: DEFAULT_UI_PREFERENCES.composerPlaceholder,
          }),
    });
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(migrated));
    return migrated;
  } catch {
    return DEFAULT_UI_PREFERENCES;
  }
}

export function applyUiPreferencesToDocument(
  prefs: UiPreferences,
  theme: ZyrquenTheme
): void {
  if (typeof document === 'undefined') return;
  const root = document.documentElement;
  const palette = ACCENT_PRESETS[prefs.accentPreset][theme];
  root.style.setProperty('--color-primary', palette.primary);
  root.style.setProperty('--color-primary-hover', palette.primaryHover);
  root.style.setProperty('--color-accent', palette.accent);
  root.style.setProperty('--color-accent-hover', palette.accentHover);
  root.style.setProperty('--color-focus', palette.focus);
  root.style.setProperty('--gradient-brand', palette.gradientBrand);
  root.style.setProperty('--gradient-aurora', palette.gradientAurora);
  root.dataset.density = prefs.density;
  root.dataset.accent = prefs.accentPreset;
}

export function useUiPreferences(theme: ZyrquenTheme = 'dark') {
  const [preferences, setPreferencesState] = useState<UiPreferences>(() =>
    getStoredUiPreferences()
  );

  useEffect(() => {
    applyUiPreferencesToDocument(preferences, theme);
  }, [preferences, theme]);

  useEffect(() => {
    const onEvent = (ev: Event) => {
      const detail = (ev as CustomEvent<UiPreferences>).detail;
      if (detail) {
        setPreferencesState(sanitizePrefs(detail));
      }
    };
    window.addEventListener(PREFS_EVENT, onEvent);
    return () => window.removeEventListener(PREFS_EVENT, onEvent);
  }, []);

  const persistAndBroadcast = useCallback(
    (next: UiPreferences) => {
      setPreferencesState(next);
      applyUiPreferencesToDocument(next, theme);
      try {
        window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
      } catch {
        // ignore storage quota errors
      }
      window.dispatchEvent(new CustomEvent<UiPreferences>(PREFS_EVENT, { detail: next }));
    },
    [theme]
  );

  const updatePreferences = useCallback(
    (patch: Partial<UiPreferences>) => {
      const next = sanitizePrefs({ ...preferences, ...patch });
      persistAndBroadcast(next);
    },
    [persistAndBroadcast, preferences]
  );

  const resetPreferences = useCallback(() => {
    persistAndBroadcast(DEFAULT_UI_PREFERENCES);
  }, [persistAndBroadcast]);

  return {
    preferences,
    updatePreferences,
    resetPreferences,
  };
}
