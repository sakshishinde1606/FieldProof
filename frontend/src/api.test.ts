import { afterEach, describe, expect, it, vi } from "vitest";

async function loadApiBase(value: string): Promise<string> {
  vi.resetModules();
  vi.stubEnv("VITE_API_BASE_URL", value);
  const { API_BASE } = await import("./api");
  return API_BASE;
}

describe("API_BASE", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
    vi.resetModules();
  });

  it("defaults to the relative versioned path", async () => {
    expect(await loadApiBase("")).toBe("/api/v1");
  });

  it("appends the version prefix to an API origin", async () => {
    expect(await loadApiBase("https://fieldproof-api.onrender.com")).toBe("https://fieldproof-api.onrender.com/api/v1");
  });

  it("does not duplicate an existing version prefix", async () => {
    expect(await loadApiBase("https://fieldproof-api.onrender.com/api/v1/")).toBe("https://fieldproof-api.onrender.com/api/v1");
  });
});
