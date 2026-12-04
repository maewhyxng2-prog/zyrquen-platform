import { useEffect, useRef, useState } from 'react';

export interface VisualViewportState {
  height: number;
  width: number;
  offsetTop: number;
  keyboardOpen: boolean;
  keyboardHeight: number;
  isMobileViewport: boolean;
}

const KEYBOARD_HEIGHT_THRESHOLD = 110;
const MOBILE_BREAKPOINT_PX = 768;

function readViewportMetrics(baselineRef: { current: { width: number; height: number } }): VisualViewportState {
  if (typeof window === 'undefined') {
    return {
      height: 0,
      width: 0,
      offsetTop: 0,
      keyboardOpen: false,
      keyboardHeight: 0,
      isMobileViewport: false,
    };
  }

  const vv = window.visualViewport;
  const innerWidth = window.innerWidth || 0;
  const innerHeight = window.innerHeight || 0;
  const currentWidth = Math.round(vv?.width ?? innerWidth);
  const currentHeight = Math.round(vv?.height ?? innerHeight);
  const offsetTop = Math.max(0, Math.round(vv?.offsetTop ?? 0));
  const isMobileViewport = currentWidth > 0 && currentWidth < MOBILE_BREAKPOINT_PX;

  // Reset baseline on orientation / significant horizontal viewport change
  if (
    baselineRef.current.width === 0 ||
    Math.abs(baselineRef.current.width - currentWidth) > 40 ||
    currentHeight > baselineRef.current.height ||
    innerHeight > baselineRef.current.height
  ) {
    baselineRef.current = {
      width: currentWidth,
      height: Math.max(innerHeight, currentHeight),
    };
  }

  const delta = Math.max(0, baselineRef.current.height - currentHeight);
  const activeTag =
    typeof document !== 'undefined' ? document.activeElement?.tagName.toLowerCase() : '';
  const isEditableFocused =
    activeTag === 'input' ||
    activeTag === 'textarea' ||
    (typeof document !== 'undefined' &&
      document.activeElement?.getAttribute('contenteditable') === 'true');

  // Keyboard detection works both when visualViewport shrinks independently (Android Chrome)
  // and when window.innerHeight also shrinks (Android WebView adjustResize)
  const keyboardOpen =
    currentHeight > 0 &&
    delta > KEYBOARD_HEIGHT_THRESHOLD &&
    (isMobileViewport || isEditableFocused || Boolean(vv && innerHeight - currentHeight > 80));

  return {
    height: currentHeight,
    width: currentWidth,
    offsetTop,
    keyboardOpen,
    keyboardHeight: keyboardOpen ? delta : 0,
    isMobileViewport,
  };
}

function readInitialViewportMetrics(): VisualViewportState {
  if (typeof window === 'undefined') {
    return {
      height: 0,
      width: 0,
      offsetTop: 0,
      keyboardOpen: false,
      keyboardHeight: 0,
      isMobileViewport: false,
    };
  }
  const vv = window.visualViewport;
  const currentWidth = Math.round(vv?.width ?? (window.innerWidth || 0));
  const currentHeight = Math.round(vv?.height ?? (window.innerHeight || 0));
  const offsetTop = Math.max(0, Math.round(vv?.offsetTop ?? 0));
  return {
    height: currentHeight,
    width: currentWidth,
    offsetTop,
    keyboardOpen: false,
    keyboardHeight: 0,
    isMobileViewport: currentWidth > 0 && currentWidth < MOBILE_BREAKPOINT_PX,
  };
}

export function useVisualViewport(): VisualViewportState {
  const baselineRef = useRef<{ width: number; height: number }>({
    width: typeof window !== 'undefined' ? Math.round(window.innerWidth || 0) : 0,
    height: typeof window !== 'undefined' ? Math.round(window.innerHeight || 0) : 0,
  });

  const [state, setState] = useState<VisualViewportState>(readInitialViewportMetrics);
  const prevKeyboardOpenRef = useRef(state.keyboardOpen);

  useEffect(() => {
    if (typeof window === 'undefined') return undefined;

    let rafId: number | null = null;
    const sync = () => {
      if (rafId !== null) window.cancelAnimationFrame(rafId);
      rafId = window.requestAnimationFrame(() => {
        rafId = null;
        const next = readViewportMetrics(baselineRef);
        setState((prev) => {
          if (
            prev.height === next.height &&
            prev.width === next.width &&
            prev.offsetTop === next.offsetTop &&
            prev.keyboardOpen === next.keyboardOpen &&
            prev.keyboardHeight === next.keyboardHeight &&
            prev.isMobileViewport === next.isMobileViewport
          ) {
            return prev;
          }
          return next;
        });
      });
    };

    sync();

    const vv = window.visualViewport;
    vv?.addEventListener('resize', sync);
    vv?.addEventListener('scroll', sync);
    window.addEventListener('resize', sync);
    window.addEventListener('orientationchange', sync);

    return () => {
      if (rafId !== null) window.cancelAnimationFrame(rafId);
      vv?.removeEventListener('resize', sync);
      vv?.removeEventListener('scroll', sync);
      window.removeEventListener('resize', sync);
      window.removeEventListener('orientationchange', sync);
    };
  }, []);

  // Ensure focused input stays comfortably in view when the Android keyboard opens
  useEffect(() => {
    const justOpened = !prevKeyboardOpenRef.current && state.keyboardOpen;
    prevKeyboardOpenRef.current = state.keyboardOpen;
    if (!justOpened || typeof document === 'undefined') return undefined;

    const active = document.activeElement as HTMLElement | null;
    if (!active) return undefined;
    const tag = active.tagName.toLowerCase();
    if (tag !== 'textarea' && tag !== 'input') return undefined;

    const timer = window.setTimeout(() => {
      if (typeof active.scrollIntoView === 'function') {
        active.scrollIntoView({ block: 'nearest', behavior: 'auto' });
      }
    }, 40);

    return () => window.clearTimeout(timer);
  }, [state.keyboardOpen]);

  return state;
}
