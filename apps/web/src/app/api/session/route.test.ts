import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { NextRequest, type NextResponse } from "next/server";
import { cookies } from "next/headers";
import { ACCESS_COOKIE, EMAIL_COOKIE } from "@/lib/cookies";

vi.mock("next/headers", () => ({
  cookies: vi.fn(),
}));

import { GET } from "./route";

const cloudUrl = "https://cloud-core.example.com";
const accessToken = "session-secret";

function request(): NextRequest {
  return new NextRequest("https://app.example.com/api/session");
}

function upstreamResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

function expectCookiesCleared(response: NextResponse): void {
  expect(response.cookies.get(ACCESS_COOKIE)).toMatchObject({
    value: "",
    maxAge: 0,
  });
  expect(response.cookies.get(EMAIL_COOKIE)).toMatchObject({
    value: "",
    maxAge: 0,
  });
}

function expectNoStore(response: Response): void {
  expect(response.headers.get("cache-control")).toBe("no-store");
}

describe("GET /api/session fail-closed validation", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.stubEnv("NODE_ENV", "production");
    vi.stubEnv("ZYRQUEN_API_BASE_URL", cloudUrl);
    vi.mocked(cookies).mockResolvedValue({
      get: vi.fn((name: string) =>
        name === ACCESS_COOKIE ? { value: accessToken } : { value: "stale-email" },
      ),
    } as never);
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        upstreamResponse({
          id: "user-1",
          email: "person@example.com",
          is_active: true,
          email_verified: true,
        }),
      ),
    );
  });

  afterEach(() => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
  });

  it.each([
    ["both activity aliases missing", {}],
    ["activity status is null", { is_active: null }],
    ["activity status is malformed", { isActive: "true" }],
    ["activity status is explicitly false", { is_active: false }],
    [
      "null activity alias conflicts with explicit true",
      { is_active: null, isActive: true },
    ],
    [
      "malformed activity alias conflicts with explicit true",
      { is_active: "true", isActive: true },
    ],
  ])("rejects a session when %s", async (_name, statuses) => {
    vi.mocked(fetch).mockResolvedValueOnce(
      upstreamResponse({
        id: "user-1",
        email: "person@example.com",
        email_verified: true,
        ...statuses,
      }),
    );

    const response = await GET(request());
    const body = await response.json();

    expect(response.status).toBe(200);
    expect(body).toMatchObject({
      authenticated: false,
      userId: null,
      email: null,
      verified: false,
      emailVerified: false,
    });
    expectCookiesCleared(response);
    expectNoStore(response);
  });

  it.each([
    ["snake-case activity status", { is_active: true }],
    [
      "camel-case activity status when snake-case is missing",
      { isActive: true },
    ],
  ])("accepts an explicitly active account with %s", async (_name, status) => {
    vi.mocked(fetch).mockResolvedValueOnce(
      upstreamResponse({
        id: "user-1",
        email: "person@example.com",
        email_verified: true,
        ...status,
      }),
    );

    const response = await GET(request());
    const body = await response.json();

    expect(response.status).toBe(200);
    expect(body).toMatchObject({
      authenticated: true,
      userId: "user-1",
      email: "person@example.com",
      verified: true,
      emailVerified: true,
    });
    expect(response.cookies.getAll()).toEqual([]);
    expectNoStore(response);
  });

  it.each([
    ["both verification aliases missing", {}],
    ["verification status is null", { email_verified: null }],
    ["verification status is malformed", { emailVerified: "true" }],
    ["verification status is explicitly false", { email_verified: false }],
    [
      "null verification alias conflicts with explicit true",
      { email_verified: null, emailVerified: true },
    ],
    [
      "malformed verification alias conflicts with explicit true",
      { email_verified: "true", emailVerified: true },
    ],
  ])("keeps an active session unverified when %s", async (_name, statuses) => {
    vi.mocked(fetch).mockResolvedValueOnce(
      upstreamResponse({
        id: "user-1",
        email: "person@example.com",
        is_active: true,
        ...statuses,
      }),
    );

    const response = await GET(request());
    const body = await response.json();

    expect(response.status).toBe(200);
    expect(body).toMatchObject({
      authenticated: true,
      userId: "user-1",
      verified: false,
      emailVerified: false,
    });
    expect(response.cookies.getAll()).toEqual([]);
    expectNoStore(response);
  });

  it.each([
    ["snake-case verification status", { email_verified: true }],
    [
      "camel-case verification status when snake-case is missing",
      { emailVerified: true },
    ],
  ])("reports verified only with explicit true from %s", async (_name, status) => {
    vi.mocked(fetch).mockResolvedValueOnce(
      upstreamResponse({
        id: "user-1",
        email: "person@example.com",
        is_active: true,
        ...status,
      }),
    );

    const response = await GET(request());
    const body = await response.json();

    expect(body).toMatchObject({
      authenticated: true,
      verified: true,
      emailVerified: true,
    });
  });

  it("does not let a conflicting true alias override explicit false statuses", async () => {
    vi.mocked(fetch).mockResolvedValueOnce(
      upstreamResponse({
        id: "user-1",
        email: "person@example.com",
        is_active: false,
        isActive: true,
        email_verified: false,
        emailVerified: true,
      }),
    );

    const response = await GET(request());
    const body = await response.json();

    expect(body).toMatchObject({
      authenticated: false,
      verified: false,
      emailVerified: false,
    });
    expectCookiesCleared(response);
  });

  it.each([
    ["user ID", { email: "person@example.com" }],
    ["email", { id: "user-1" }],
    ["blank user ID", { id: "  ", email: "person@example.com" }],
    ["non-string user ID", { id: 123, email: "person@example.com" }],
    ["blank email", { id: "user-1", email: "  " }],
    ["non-string email", { id: "user-1", email: 123 }],
  ])(
    "rejects and clears cookies when the upstream response is missing %s",
    async (_name, identity) => {
      vi.mocked(fetch).mockResolvedValueOnce(
        upstreamResponse({
          is_active: true,
          email_verified: true,
          ...identity,
        }),
      );

      const response = await GET(request());
      const body = await response.json();

      expect(body.authenticated).toBe(false);
      expectCookiesCleared(response);
      expectNoStore(response);
    },
  );

  it.each([
    [401, true],
    [403, false],
  ])("preserves rejected-session behavior for upstream %i", async (status, expired) => {
    vi.mocked(fetch).mockResolvedValueOnce(
      upstreamResponse({ detail: "Rejected" }, status),
    );

    const response = await GET(request());
    const body = await response.json();

    expect(response.status).toBe(200);
    expect(body).toMatchObject({
      authenticated: false,
      expired,
      userId: null,
    });
    expectCookiesCleared(response);
    expectNoStore(response);
    expect(JSON.stringify(body)).not.toContain(accessToken);
  });

  it("maps upstream 5xx to 503 without clearing cookies", async () => {
    vi.mocked(fetch).mockResolvedValueOnce(
      upstreamResponse({ detail: "Unavailable" }, 503),
    );

    const response = await GET(request());

    expect(response.status).toBe(503);
    expect((await response.json()).authenticated).toBe(false);
    expect(response.cookies.getAll()).toEqual([]);
    expectNoStore(response);
  });

  it("rejects invalid upstream JSON and clears the unusable session", async () => {
    vi.mocked(fetch).mockResolvedValueOnce(
      new Response("not-json", { status: 200 }),
    );

    const response = await GET(request());

    expect(response.status).toBe(200);
    expect((await response.json()).authenticated).toBe(false);
    expectCookiesCleared(response);
    expectNoStore(response);
  });

  it("returns 503 on network failure without clearing cookies", async () => {
    vi.mocked(fetch).mockRejectedValueOnce(new TypeError("connection refused"));

    const response = await GET(request());
    const body = await response.text();

    expect(response.status).toBe(503);
    expect(JSON.parse(body).authenticated).toBe(false);
    expect(response.cookies.getAll()).toEqual([]);
    expectNoStore(response);
    expect(body).not.toContain(accessToken);
  });
});
