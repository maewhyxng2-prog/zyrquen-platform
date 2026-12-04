import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { NextRequest } from "next/server";
import { cookies } from "next/headers";

vi.mock("next/headers", () => ({
  cookies: vi.fn(),
}));

import { GET, POST } from "@/app/api/backend/[...path]/route";

const cloudUrl = "https://cloud-core.example.com";

function request(
  path = "health",
  headers: Record<string, string> = {},
): NextRequest {
  return new NextRequest(
    `https://app.example.com/api/backend/${path}?trace=proxy-test`,
    { method: "GET", headers },
  );
}

function context(path = "health") {
  return { params: Promise.resolve({ path: path.split("/") }) };
}

describe("Cloud Core backend proxy security", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.stubEnv("NODE_ENV", "production");
    process.env.ZYRQUEN_API_BASE_URL = cloudUrl;
    vi.mocked(cookies).mockResolvedValue({
      get: vi.fn(() => undefined),
    } as never);
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ status: "ok" }), {
          status: 200,
          headers: { "content-type": "application/json" },
        }),
      ),
    );
  });

  afterEach(() => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
  });

  it("forwards a caller-supplied Bearer Authorization and app version only to the configured Cloud Core", async () => {
    const fetchMock = vi.mocked(fetch);
    const response = await GET(
      request("health", {
        Authorization: "Bearer custom-cloud-token",
        "X-Zyrquen-App-Version": "2.4.1+android",
        Accept: "application/json",
        Cookie: "ACCESS_COOKIE=must-not-be-forwarded-as-a-cookie",
      }),
      context(),
    );

    expect(response.status).toBe(200);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe(`${cloudUrl}/health?trace=proxy-test`);
    const headers = new Headers(init.headers);
    expect(headers.get("authorization")).toBe("Bearer custom-cloud-token");
    expect(headers.get("x-zyrquen-app-version")).toBe("2.4.1+android");
    expect(headers.get("cookie")).toBeNull();
    expect(headers.get("accept")).toBe("application/json");
    expect(init.redirect).toBe("manual");
  });

  it("does not send credentials supplied by a cross-origin browser request", async () => {
    const fetchMock = vi.mocked(fetch);
    const response = await GET(
      request("health", {
        Origin: "https://attacker.example",
        "X-Forwarded-Host": "attacker.example",
        "X-Forwarded-Proto": "https",
        Authorization: "Bearer private-token",
        "X-Zyrquen-App-Version": "2.4.1",
      }),
      context(),
    );

    expect(response.status).toBe(403);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("does not forward a session cookie token on a cross-origin safe-method request", async () => {
    const fetchMock = vi.mocked(fetch);
    vi.mocked(cookies).mockResolvedValue({
      get: vi.fn((name: string) =>
        name === "zyrquen_access" ? { value: "cookie-session-secret" } : undefined,
      ),
    } as never);

    const response = await GET(
      request("health", { Origin: "https://attacker.example" }),
      context(),
    );

    expect(response.status).toBe(403);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("does not forward an existing Authorization token to the login endpoint", async () => {
    const fetchMock = vi.mocked(fetch).mockResolvedValueOnce(
      new Response(JSON.stringify({ access_token: "fresh-session-token" }), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    );
    const loginRequest = new NextRequest(
      "https://app.example.com/api/backend/auth/login",
      {
        method: "POST",
        headers: {
          Authorization: "Bearer unrelated-existing-token",
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ email: "person@example.com", password: "not-forwarded-as-header" }),
      },
    );

    const response = await POST(loginRequest, context("auth/login"));

    expect(response.status).toBe(200);
    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(new Headers(init.headers).get("authorization")).toBeNull();
  });

  it("does not forward malformed Authorization values", async () => {
    const fetchMock = vi.mocked(fetch);
    const response = await GET(
      request("health", { Authorization: "Basic user:password" }),
      context(),
    );

    expect(response.status).toBe(400);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("rejects malformed app-version values before making an upstream request", async () => {
    const fetchMock = vi.mocked(fetch);
    const response = await GET(
      request("health", { "X-Zyrquen-App-Version": "2.4.1 beta" }),
      context(),
    );

    expect(response.status).toBe(400);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("blocks upstream redirects rather than following them to an untrusted origin", async () => {
    const fetchMock = vi.mocked(fetch).mockResolvedValueOnce(
      new Response(null, {
        status: 302,
        headers: { location: "https://attacker.example/collect" },
      }),
    );
    const response = await GET(
      request("health", {
        Authorization: "Bearer private-token",
        "X-Zyrquen-App-Version": "2.4.1",
      }),
      context(),
    );

    expect(response.status).toBe(502);
    expect(await response.json()).toMatchObject({
      code: "BACKEND_REDIRECT_BLOCKED",
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect((fetchMock.mock.calls[0][1] as RequestInit).redirect).toBe("manual");
  });

  it("fails closed with 503 when Cloud Core is unreachable and never falls back locally", async () => {
    const fetchMock = vi.mocked(fetch).mockRejectedValueOnce(
      new TypeError("connection refused"),
    );
    const response = await GET(
      request("health", {
        Authorization: "Bearer private-token",
        "X-Zyrquen-App-Version": "2.4.1",
      }),
      context(),
    );

    expect(response.status).toBe(503);
    expect(await response.json()).toMatchObject({
      code: "BACKEND_UNAVAILABLE",
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it.each([
    ["missing", { id: "user-1" }],
    ["null", { id: "user-1", is_active: null }],
    ["malformed", { id: "user-1", is_active: "true" }],
    ["false", { id: "user-1", is_active: false }],
  ])("rejects protected requests when the identity activity status is %s", async (_name, identity) => {
    const fetchMock = vi.mocked(fetch).mockResolvedValueOnce(
      new Response(JSON.stringify(identity), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    );

    const response = await GET(
      request("users/me", {
        Authorization: "Bearer session-token",
        "X-Zyrquen-Expected-User-Id": "user-1",
      }),
      context("users/me"),
    );

    expect(response.status).toBe(502);
    expect(await response.json()).toMatchObject({
      detail: "ข้อมูลบัญชีจาก ZYRQUEN API ไม่สมบูรณ์",
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("continues protected requests only when the identity is explicitly active", async () => {
    const fetchMock = vi.mocked(fetch)
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({ id: "user-1", is_active: true }),
          { status: 200, headers: { "content-type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ id: "user-1" }), {
          status: 200,
          headers: { "content-type": "application/json" },
        }),
      );

    const response = await GET(
      request("users/me", {
        Authorization: "Bearer session-token",
        "X-Zyrquen-Expected-User-Id": "user-1",
      }),
      context("users/me"),
    );

    expect(response.status).toBe(200);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
});
