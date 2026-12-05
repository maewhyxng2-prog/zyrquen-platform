import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cookies } from "next/headers";
import { NextRequest } from "next/server";

vi.mock("next/headers", () => ({
  cookies: vi.fn(),
}));

import { GET } from "./route";

const cloudUrl = "https://cloud-core.example.com";
const accessToken = "test-session-token";

function makeRequest(headers?: HeadersInit): NextRequest {
  return new NextRequest(
    "https://app.example.com/api/v1/workflows/logs",
    { headers },
  );
}

describe("GET /api/v1/workflows/logs", () => {
  beforeEach(() => {
    vi.stubEnv("ZYRQUEN_API_BASE_URL", cloudUrl);
    vi.mocked(cookies).mockResolvedValue({
      get: vi.fn(() => undefined),
    } as never);
  });

  afterEach(() => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
    vi.clearAllMocks();
  });

  it.each([
    ["missing", ""],
    ["invalid IP-literal", "https://8.8.8.8"],
  ])("returns 401 for an unauthenticated request with %s backend configuration", async (_label, configuredUrl) => {
    vi.stubEnv("ZYRQUEN_API_BASE_URL", configuredUrl);
    const fetchMock = vi.fn<typeof fetch>();
    vi.stubGlobal("fetch", fetchMock);

    const response = await GET(makeRequest());

    expect(response.status).toBe(401);
    expect(await response.json()).toEqual({ detail: "Not authenticated" });
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("uses the configured HTTPS backend for an authenticated request", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(
      new Response(JSON.stringify({ items: [], active_runs: [] }), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    const response = await GET(
      makeRequest({ authorization: `Bearer ${accessToken}` }),
    );

    expect(response.status).toBe(200);
    expect(await response.json()).toEqual({ items: [], active_runs: [] });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, options] = fetchMock.mock.calls[0]!;
    expect(String(url)).toBe(
      `${cloudUrl}/v1/workflows/logs?active_only=true&limit=100`,
    );
    expect(new Headers(options?.headers).get("authorization")).toBe(
      `Bearer ${accessToken}`,
    );
  });

  it("returns the documented 503 response when the backend fetch fails", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockRejectedValue(new TypeError("connection refused"));
    vi.stubGlobal("fetch", fetchMock);

    const response = await GET(
      makeRequest({ authorization: `Bearer ${accessToken}` }),
    );

    expect(response.status).toBe(503);
    expect(await response.json()).toEqual({
      status: "blocked",
      code: "BACKEND_UNAVAILABLE",
      detail:
        "BLOCKED: ไม่สามารถเชื่อมต่อกับ ZYRQUEN API เพื่อดึง Execution Logs ได้",
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});
