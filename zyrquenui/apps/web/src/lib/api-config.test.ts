import { describe, expect, it } from "vitest";
import {
  hasExplicitExternalApiUrl,
  resolveApiBaseUrl,
} from "./api-config";

describe("API base URL configuration", () => {
  it("never falls back to localhost when the Cloud Core URL is missing", () => {
    expect(resolveApiBaseUrl(undefined)).toBeNull();
    expect(resolveApiBaseUrl(undefined)).toBeNull();
  });

  it("requires a public HTTPS Cloud Core URL in every environment", () => {
    expect(resolveApiBaseUrl("http://localhost:8000")).toBeNull();
    expect(resolveApiBaseUrl("http://127.0.0.1:8000")).toBeNull();
    expect(resolveApiBaseUrl("http://[::1]:8000")).toBeNull();
    expect(resolveApiBaseUrl("https://127.0.0.1/")).toBeNull();
    expect(resolveApiBaseUrl("https://8.8.8.8/")).toBeNull();
    expect(resolveApiBaseUrl("https://[::ffff:127.0.0.1]/")).toBeNull();
    expect(resolveApiBaseUrl("https://[2606:4700:4700::1111]/")).toBeNull();
    expect(resolveApiBaseUrl("https://10.0.0.1/")).toBeNull();
    expect(resolveApiBaseUrl("https://192.168.1.1/")).toBeNull();
    expect(resolveApiBaseUrl("https://172.20.0.1/")).toBeNull();
    expect(resolveApiBaseUrl("https://api/")).toBeNull();
    expect(resolveApiBaseUrl("https://169.254.169.254/")).toBeNull();
    expect(resolveApiBaseUrl("https://service.internal/")).toBeNull();
    expect(resolveApiBaseUrl("https://service.local/")).toBeNull();
    expect(resolveApiBaseUrl("https://api.example.com/")).toBe(
      "https://api.example.com",
    );
    expect(resolveApiBaseUrl("https://example.org")).toBe(
      "https://example.org",
    );
    expect(resolveApiBaseUrl("http://api:8000")).toBeNull();
  });

  it("rejects malformed or unsupported URLs", () => {
    expect(resolveApiBaseUrl("not a URL")).toBeNull();
    expect(resolveApiBaseUrl("file:///etc/passwd")).toBeNull();
    expect(resolveApiBaseUrl("ftp://api.example.com")).toBeNull();
  });

  it("detects only a valid explicit external API URL", () => {
    expect(hasExplicitExternalApiUrl(undefined)).toBe(false);
    expect(hasExplicitExternalApiUrl("not a URL")).toBe(false);
    expect(hasExplicitExternalApiUrl("file:///etc/passwd")).toBe(false);
    expect(hasExplicitExternalApiUrl("ftp://api.example.com")).toBe(false);
    expect(hasExplicitExternalApiUrl("https://api")).toBe(false);
    expect(hasExplicitExternalApiUrl("https://8.8.8.8")).toBe(false);
    expect(hasExplicitExternalApiUrl("https://[2606:4700:4700::1111]")).toBe(false);
    expect(hasExplicitExternalApiUrl("https://localhost")).toBe(false);
    expect(hasExplicitExternalApiUrl("https://service.internal")).toBe(false);
    expect(hasExplicitExternalApiUrl("https://metadata.google.internal")).toBe(false);
    expect(hasExplicitExternalApiUrl("https://10.0.0.1")).toBe(false);
    expect(hasExplicitExternalApiUrl("https://172.20.0.1")).toBe(false);
    expect(hasExplicitExternalApiUrl("https://169.254.169.254")).toBe(false);
    expect(hasExplicitExternalApiUrl("https://api.example.com:invalid")).toBe(false);
    expect(hasExplicitExternalApiUrl("https://user:pass@api.example.com")).toBe(false);
    expect(hasExplicitExternalApiUrl("https://api.example.com:8443")).toBe(true);
    expect(hasExplicitExternalApiUrl("http://api.example.com")).toBe(true);
    expect(hasExplicitExternalApiUrl("https://api.example.com")).toBe(true);
  });
});
