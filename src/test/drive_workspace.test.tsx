import { describe, expect, it, vi, afterEach } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import {
  parseDriveUrlOrId,
  PINNED_DRIVE_SOURCES,
  sanitizeWorkspaceArtifactFilename,
  scoreDriveItemImportance,
} from '../lib/driveApi';
import { GoogleDriveView } from '../components/GoogleDriveView';
import * as driveAuth from '../lib/driveAuth';
import type { User } from '../types';

const TEST_USER: User = {
  id: 'u-1',
  email: 'admin@zyrquen.local',
  display_name: 'Admin',
  role: 'admin',
  created_at: '2026-12-01T00:00:00Z',
};

const originalFetch = globalThis.fetch;

describe('Google Drive Priority Extraction & OAuth Workspace', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    globalThis.fetch = originalFetch;
  });

  it('parses all user-shared Google Drive folder and file URLs cleanly and rejects invalid hosts', () => {
    expect(PINNED_DRIVE_SOURCES).toHaveLength(4);
    expect(
      parseDriveUrlOrId('https://drive.google.com/drive/folders/1NHfC5xa-v6wsNNop5JXe2B7Rvj1DfoSU')
    ).toEqual({ id: '1NHfC5xa-v6wsNNop5JXe2B7Rvj1DfoSU', kind: 'folder' });

    expect(
      parseDriveUrlOrId(
        'https://drive.google.com/file/d/1WV1BQzQ6R2rvmtpZrm--MXbi2h3g8vRZ/view?usp=drivesdk'
      )
    ).toEqual({ id: '1WV1BQzQ6R2rvmtpZrm--MXbi2h3g8vRZ', kind: 'file' });

    expect(
      parseDriveUrlOrId('https://drive.google.com/drive/folders/1GdzQJ5CK8oHCnMNcw36-Yj3NMBHZ6Gvb')
    ).toEqual({ id: '1GdzQJ5CK8oHCnMNcw36-Yj3NMBHZ6Gvb', kind: 'folder' });

    expect(
      parseDriveUrlOrId(
        'https://drive.google.com/file/d/1G-dxPXwrQQDMaamVIpGj0uKqcsxyYagj/view?usp=drivesdk'
      )
    ).toEqual({ id: '1G-dxPXwrQQDMaamVIpGj0uKqcsxyYagj', kind: 'file' });

    expect(parseDriveUrlOrId('https://evil.example.com/file/d/123456789012')).toBeNull();
    expect(parseDriveUrlOrId('../etc/passwd')).toBeNull();
  });

  it('scores pinned target files and high-signal specs higher than generic binary files', () => {
    const pinned = scoreDriveItemImportance(
      {
        id: '1WV1BQzQ6R2rvmtpZrm--MXbi2h3g8vRZ',
        name: 'ZYRQUEN_core_spec.md',
        mimeType: 'text/markdown',
        modifiedTime: new Date().toISOString(),
      },
      { sourceLabel: 'Pinned' }
    );
    const genericImg = scoreDriveItemImportance(
      {
        id: '99999999999999999999',
        name: 'random_photo.png',
        mimeType: 'image/png',
        modifiedTime: '2020-01-01T00:00:00Z',
      },
      { sourceLabel: 'Folder' }
    );

    expect(pinned.isImportant).toBe(true);
    expect(pinned.priorityScore).toBeGreaterThan(genericImg.priorityScore);
    expect(genericImg.isImportant).toBe(false);
  });

  it('sanitizes Drive filenames safely into ZYRQUEN artifact filenames', () => {
    expect(
      sanitizeWorkspaceArtifactFilename('../../แผนงาน ZYRQUEN (Final)', 'application/vnd.google-apps.document')
    ).toMatch(/^ZYRQUEN-Final.*\.txt$/);
    expect(
      sanitizeWorkspaceArtifactFilename('metrics_sheet', 'application/vnd.google-apps.spreadsheet')
    ).toBe('metrics_sheet.csv');
  });

  it('renders Sign in with Google onboarding and fetches priority items + confirms before saving knowledge', async () => {
    vi.spyOn(driveAuth, 'initDriveAuth').mockImplementation((_ok, fail) => {
      fail?.(null);
      return () => {};
    });
    vi.spyOn(driveAuth, 'getDriveAccessToken').mockReturnValue(null);
    vi.spyOn(driveAuth, 'googleDriveSignIn').mockResolvedValue({
      user: {
        email: 'maewhyxng2@gmail.com',
        displayName: 'Maewhyxng 001',
      } as never,
      accessToken: 'ya29.mock-drive-token',
    });

    globalThis.fetch = vi.fn(async (input) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url.includes('/about')) {
        return new Response(
          JSON.stringify({
            user: { displayName: 'Maewhyxng 001', emailAddress: 'maewhyxng2@gmail.com' },
            storageQuota: { usage: '327080000', limit: '5368709120' },
          }),
          { status: 200 }
        );
      }
      if (url.includes('/files/1WV1BQzQ6R2rvmtpZrm--MXbi2h3g8vRZ?alt=media')) {
        return new Response('# ZYRQUEN Important Spec\nReady for analysis', { status: 200 });
      }
      if (url.includes('/files/1WV1BQzQ6R2rvmtpZrm--MXbi2h3g8vRZ')) {
        return new Response(
          JSON.stringify({
            id: '1WV1BQzQ6R2rvmtpZrm--MXbi2h3g8vRZ',
            name: 'ZYRQUEN_Important_Spec.md',
            mimeType: 'text/markdown',
            size: '1024',
            modifiedTime: new Date().toISOString(),
          }),
          { status: 200 }
        );
      }
      if (url.includes('/files/1G-dxPXwrQQDMaamVIpGj0uKqcsxyYagj')) {
        return new Response(
          JSON.stringify({
            id: '1G-dxPXwrQQDMaamVIpGj0uKqcsxyYagj',
            name: 'dataset_manifest.json',
            mimeType: 'application/json',
            size: '512',
            modifiedTime: new Date().toISOString(),
          }),
          { status: 200 }
        );
      }
      if (url.includes('/files?q=')) {
        return new Response(JSON.stringify({ files: [] }), { status: 200 });
      }
      if (url.endsWith('/api/knowledge')) {
        return new Response(JSON.stringify({ ok: true }), { status: 201 });
      }
      return new Response(JSON.stringify({}), { status: 200 });
    }) as typeof fetch;

    render(
      <GoogleDriveView
        token="zyrq-jwt"
        user={TEST_USER}
        onStartPrompt={vi.fn()}
        onNavigate={vi.fn()}
      />
    );

    const signInBtn = screen.getByRole('button', {
      name: /Sign in with Google \(maewhyxng2@gmail\.com\)/i,
    });
    fireEvent.click(signInBtn);

    await waitFor(() => {
      expect(screen.getByText('ZYRQUEN_Important_Spec.md')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByText('ZYRQUEN_Important_Spec.md'));
    await waitFor(() => {
      expect(screen.getByText(/# ZYRQUEN Important Spec/)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: 'บันทึกความรู้' }));
    expect(
      screen.getByRole('dialog')
    ).toBeInTheDocument();
    expect(screen.getByText(/บันทึก "ZYRQUEN_Important_Spec\.md" เข้าสู่ Knowledge Graph\?/)).toBeInTheDocument();
  });
});
