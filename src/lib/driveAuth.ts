import { getApp, getApps, initializeApp, type FirebaseApp } from 'firebase/app';
import {
  getAuth,
  GoogleAuthProvider,
  onAuthStateChanged,
  signInWithPopup,
  type Auth,
  type User as FirebaseUser,
} from 'firebase/auth';
import firebaseConfig from '../../firebase-applet-config.json';

export const PREFERRED_DRIVE_ACCOUNT = {
  displayName: 'Maewhyxng 001',
  email: 'maewhyxng2@gmail.com',
} as const;

export const SCOPES = [
  'https://www.googleapis.com/auth/drive',
  'https://www.googleapis.com/auth/drive.activity',
  'https://www.googleapis.com/auth/drive.activity.readonly',
  'https://www.googleapis.com/auth/drive.appdata',
  'https://www.googleapis.com/auth/drive.apps.readonly',
  'https://www.googleapis.com/auth/drive.file',
  'https://www.googleapis.com/auth/drive.install',
  'https://www.googleapis.com/auth/drive.meet.readonly',
  'https://www.googleapis.com/auth/drive.metadata',
  'https://www.googleapis.com/auth/drive.metadata.readonly',
  'https://www.googleapis.com/auth/drive.photos.readonly',
  'https://www.googleapis.com/auth/drive.readonly',
  'https://www.googleapis.com/auth/drive.scripts',
] as const;

function getFirebaseApp(): FirebaseApp {
  return getApps().length > 0 ? getApp() : initializeApp(firebaseConfig);
}

let cachedAuth: Auth | null = null;
function getFirebaseAuth(): Auth {
  if (!cachedAuth) {
    cachedAuth = getAuth(getFirebaseApp());
  }
  return cachedAuth;
}

function createGoogleDriveProvider(options?: { loginHint?: string; forceAccountSelect?: boolean }) {
  const provider = new GoogleAuthProvider();
  for (const scope of SCOPES) {
    provider.addScope(scope);
  }
  const params: Record<string, string> = {
    include_granted_scopes: 'true',
  };
  if (options?.loginHint) {
    params.login_hint = options.loginHint;
  }
  if (options?.forceAccountSelect ?? true) {
    params.prompt = 'select_account';
  }
  provider.setCustomParameters(params);
  return provider;
}

// Strict in-memory token cache (never persisted to localStorage or sessionStorage).
let isSigningIn = false;
let cachedAccessToken: string | null = null;

export function initDriveAuth(
  onAuthSuccess?: (user: FirebaseUser, token: string) => void,
  onAuthFailure?: (user: FirebaseUser | null) => void
): () => void {
  const auth = getFirebaseAuth();
  return onAuthStateChanged(auth, (user) => {
    if (user) {
      if (cachedAccessToken) {
        onAuthSuccess?.(user, cachedAccessToken);
      } else if (!isSigningIn) {
        cachedAccessToken = null;
        onAuthFailure?.(user);
      }
    } else {
      cachedAccessToken = null;
      onAuthFailure?.(null);
    }
  });
}

export async function googleDriveSignIn(options?: {
  loginHint?: string;
  forceAccountSelect?: boolean;
}): Promise<{ user: FirebaseUser; accessToken: string }> {
  const auth = getFirebaseAuth();
  const provider = createGoogleDriveProvider({
    loginHint: options?.loginHint ?? PREFERRED_DRIVE_ACCOUNT.email,
    forceAccountSelect: options?.forceAccountSelect ?? true,
  });

  try {
    isSigningIn = true;
    const result = await signInWithPopup(auth, provider);
    const credential = GoogleAuthProvider.credentialFromResult(result);
    if (!credential?.accessToken) {
      throw new Error('ไม่ได้รับสิทธิ์เข้าถึง Google Drive จากหน้าต่างยืนยันตัวตน');
    }
    cachedAccessToken = credential.accessToken;
    return { user: result.user, accessToken: cachedAccessToken };
  } finally {
    isSigningIn = false;
  }
}

export function getDriveAccessToken(): string | null {
  return cachedAccessToken;
}

export function getCurrentDriveUser(): FirebaseUser | null {
  return getFirebaseAuth().currentUser;
}

export function clearDriveAccessToken(): void {
  cachedAccessToken = null;
}

export async function googleDriveLogout(): Promise<void> {
  cachedAccessToken = null;
  await getFirebaseAuth().signOut();
}
