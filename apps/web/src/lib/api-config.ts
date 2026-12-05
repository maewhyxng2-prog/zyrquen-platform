const METADATA_HOSTNAMES = new Set([
  "metadata",
  "metadata.google.internal",
  "metadata.goog",
  "instance-data",
]);

function normalizeHost(hostname: string): string {
  return hostname.toLowerCase().replace(/^\[|\]$/g, "").replace(/\.$/, "");
}

function isLoopbackHostname(hostname: string): boolean {
  const host = normalizeHost(hostname);
  return (
    host === "localhost" ||
    host.endsWith(".localhost") ||
    host === "::1" ||
    host === "0.0.0.0" ||
    host.startsWith("127.")
  );
}

function isIpv4Literal(hostname: string): boolean {
  const host = normalizeHost(hostname);
  const match = host.match(/^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/);
  if (!match) return false;
  return match.slice(1).every((octet) => Number(octet) <= 255);
}

function isIpv6Literal(hostname: string): boolean {
  return normalizeHost(hostname).includes(":");
}

function isPrivateOrLinkLocalIp(hostname: string): boolean {
  const host = normalizeHost(hostname);
  if (host.startsWith("169.254.") || host.startsWith("10.")) return true;
  if (host.startsWith("192.168.")) return true;
  const match172 = host.match(/^172\.(\d{1,3})\./);
  if (match172) {
    const second = Number(match172[1]);
    if (second >= 16 && second <= 31) return true;
  }
  const matchCgnat = host.match(/^100\.(\d{1,3})\./);
  if (matchCgnat) {
    const second = Number(matchCgnat[1]);
    if (second >= 64 && second <= 127) return true;
  }
  if (
    host.startsWith("fe80:") ||
    host.startsWith("fc") ||
    host.startsWith("fd") ||
    host === "::"
  ) {
    return true;
  }
  return false;
}

export function isSsrfRestrictedUrl(url: URL, allowLoopback: boolean): boolean {
  if (url.username || url.password) return true;
  const host = normalizeHost(url.hostname);
  if (!host) return true;
  if (
    METADATA_HOSTNAMES.has(host) ||
    host.endsWith(".local") ||
    host.endsWith(".internal") ||
    host.endsWith(".test") ||
    host.endsWith(".invalid")
  ) return true;
  if (host.startsWith("169.254.") || host.startsWith("fe80:")) return true;
  if (!allowLoopback && isLoopbackHostname(host)) return true;
  return false;
}

export function resolveApiBaseUrl(
  configuredUrl: string | undefined,
): string | null {
  const value = configuredUrl?.trim();

  if (!value) return null;

  try {
    const url = new URL(value);
    if (url.protocol !== "https:") return null;
    const host = normalizeHost(url.hostname);
    // The Cloud Core endpoint must be a public DNS hostname, not an IP literal
    // or an internal single-label service name.
    if (
      !host.includes(".") ||
      isIpv6Literal(host) ||
      isIpv4Literal(host)
    ) return null;
    if (isSsrfRestrictedUrl(url, false)) return null;
    if (isPrivateOrLinkLocalIp(url.hostname)) return null;
    return url.toString().replace(/\/+$/, "");
  } catch {
    return null;
  }
}

export function hasExplicitExternalApiUrl(
  configuredUrl: string | undefined,
): boolean {
  const value = configuredUrl?.trim();
  if (!value) return false;
  try {
    const url = new URL(value);
    if (url.protocol !== "http:" && url.protocol !== "https:") return false;
    const host = normalizeHost(url.hostname);
    if (
      !host.includes(".") ||
      isIpv6Literal(host) ||
      isIpv4Literal(host) ||
      isSsrfRestrictedUrl(url, false) ||
      isPrivateOrLinkLocalIp(url.hostname)
    ) return false;
    return true;
  } catch {
    return false;
  }
}

export function validateOutboundResearchUrl(rawUrl: string): {
  valid: boolean;
  reason: string;
} {
  const trimmed = rawUrl.trim();
  if (!trimmed) {
    return { valid: false, reason: "empty_url" };
  }
  try {
    const url = new URL(trimmed);
    if (url.protocol !== "http:" && url.protocol !== "https:") {
      return { valid: false, reason: "unsupported_protocol" };
    }
    const host = normalizeHost(url.hostname);
    if (
      !host ||
      !host.includes(".") ||
      isLoopbackHostname(host) ||
      isPrivateOrLinkLocalIp(host) ||
      METADATA_HOSTNAMES.has(host) ||
      host.endsWith(".local") ||
      host.endsWith(".internal") ||
      host.endsWith(".invalid") ||
      host.endsWith(".test") ||
      url.username ||
      url.password
    ) {
      return { valid: false, reason: "ssrf_or_untrusted_host" };
    }
    return { valid: true, reason: "ok" };
  } catch {
    return { valid: false, reason: "malformed_url" };
  }
}

