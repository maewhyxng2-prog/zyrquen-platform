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
  accentPreset: 'purple-blue',
  density: 'comfortable',
  sidebarCollapsed: true,
  showWorkspaceSidebar: false,
  showWorkspaceSecondaryBar: false,
  language: 'bilingual',
  showHeroEmblem: true,
  showQuickActions: false,
  ambientGlow: true,
  heroTitle: 'ZYRQUEN Ω∞',
  heroSubtitle: 'Think · Reason · Act',
  composerPlaceholder: 'Describe what you want ZYRQUEN to engineer...',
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
    label: 'Orbital Teal–Sky',
    swatch: 'linear-gradient(135deg, #0F766E 0%, #2DD4BF 55%, #7DD3FC 100%)',
    dark: {
      primary: '#2DD4BF',
      primaryHover: '#5EEAD4',
      accent: '#7DD3FC',
      accentHover: '#BAE6FD',
      focus: '#5EEAD4',
      gradientBrand: 'linear-gradient(120deg, #0F766E 0%, #2DD4BF 52%, #7DD3FC 100%)',
      gradientAurora: 'linear-gradient(120deg, #164E63 0%, #0F766E 48%, #2DD4BF 100%)',
    },
    light: {
      primary: '#0F766E',
      primaryHover: '#115E59',
      accent: '#0369A1',
      accentHover: '#075985',
      focus: '#0F766E',
      gradientBrand: 'linear-gradient(120deg, #115E59 0%, #0F766E 52%, #0369A1 100%)',
      gradientAurora: 'linear-gradient(120deg, #155E75 0%, #0F766E 50%, #0369A1 100%)',
    },
  },
  'indigo-cyan': {
    id: 'indigo-cyan',
    label: 'Indigo–Cyan',
    swatch: 'linear-gradient(135deg, #5865F2 0%, #21D4FD 100%)',
    dark: {
      primary: '#5865F2',
      primaryHover: '#6F7CFF',
      accent: '#21D4FD',
      accentHover: '#65E2FF',
      focus: '#21D4FD',
      gradientBrand: 'linear-gradient(120deg, #5865F2 0%, #21D4FD 100%)',
      gradientAurora: 'linear-gradient(120deg, #5865F2 0%, #21D4FD 55%, #B47AFF 100%)',
    },
    light: {
      primary: '#4654E8',
      primaryHover: '#3846D6',
      accent: '#0E7490',
      accentHover: '#155E75',
      focus: '#4654E8',
      gradientBrand: 'linear-gradient(120deg, #4654E8 0%, #0891B2 100%)',
      gradientAurora: 'linear-gradient(120deg, #4654E8 0%, #0891B2 55%, #7C3AED 100%)',
    },
  },
  'royal-violet': {
    id: 'royal-violet',
    label: 'Royal Violet',
    swatch: 'linear-gradient(135deg, #8B5CF6 0%, #6366F1 100%)',
    dark: {
      primary: '#7C3AED',
      primaryHover: '#8E52FA',
      accent: '#A78BFA',
      accentHover: '#C4B5FD',
      focus: '#8B5CF6',
      gradientBrand: 'linear-gradient(120deg, #7C3AED 0%, #5B4BFF 100%)',
      gradientAurora: 'linear-gradient(120deg, #C084FC 0%, #7C3AED 50%, #60A5FA 100%)',
    },
    light: {
      primary: '#6D28D9',
      primaryHover: '#5B21B6',
      accent: '#4338CA',
      accentHover: '#3730A3',
      focus: '#6D28D9',
      gradientBrand: 'linear-gradient(120deg, #6D28D9 0%, #4338CA 100%)',
      gradientAurora: 'linear-gradient(120deg, #7C3AED 0%, #6D28D9 50%, #2563EB 100%)',
    },
  },
};

const STORAGE_KEY = 'zyrquen_ui_prefs_v1';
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
    showWorkspaceSidebar: Boolean(raw.showWorkspaceSidebar),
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
    ambientGlow:
      typeof raw.ambientGlow === 'boolean'
        ? raw.ambientGlow
        : DEFAULT_UI_PREFERENCES.ambientGlow,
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
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return DEFAULT_UI_PREFERENCES;
    return sanitizePrefs(JSON.parse(raw) as Partial<UiPreferences>);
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
