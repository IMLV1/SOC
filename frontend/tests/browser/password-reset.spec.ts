import { expect, test } from "@playwright/test";

const csrf = { csrf_token: "test-only" };

function mockAnonymous(page: import("@playwright/test").Page, handlers: Record<string, (body: unknown) => { status: number; json: unknown }>) {
  const seen: Array<{ path: string; body: unknown; headers: Record<string, string> }> = [];
  void page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path.endsWith("/auth/session")) return route.fulfill({ status: 401, json: { error: { code: "AUTH_REQUIRED" } } });
    if (path.endsWith("/auth/csrf")) return route.fulfill({ json: { data: csrf } });
    const handler = Object.entries(handlers).find(([suffix]) => path.endsWith(suffix));
    if (handler) {
      const body = request.postDataJSON();
      seen.push({ path, body, headers: request.headers() });
      const result = handler[1](body);
      return route.fulfill(result.status === 204 ? { status: 204, body: "" } : { status: result.status, json: result.json });
    }
    return route.fulfill({ status: 404, json: { error: { code: "NOT_FOUND" } } });
  });
  return seen;
}

test("login links to forgot password; request shows a neutral message", async ({ page }) => {
  const seen = mockAnonymous(page, {
    "/auth/password-reset/request": () => ({ status: 202, json: { data: { status: "requested", message: "x" } } }),
  });
  await page.goto("/login");
  await page.getByRole("link", { name: "ลืมรหัสผ่าน?" }).click();
  await expect(page).toHaveURL(/\/forgot-password$/);
  await page.getByLabel("อีเมลของบัญชี").fill("someone@example.test");
  await page.getByRole("button", { name: "ส่งลิงก์ตั้งรหัสผ่าน" }).click();
  await expect(page.getByRole("status")).toContainText("หากอีเมลนี้มีบัญชีที่รองรับ");
  expect(seen[0].body).toEqual({ email: "someone@example.test" });
  expect(seen[0].headers["x-csrf-token"]).toBe("test-only");
});

test("reset page strips the token fragment, sends tokens only in the POST body, and does not sign in", async ({ page }) => {
  const seen = mockAnonymous(page, { "/auth/password-reset/confirm": () => ({ status: 204, json: null }) });
  await page.goto("/reset-password#access_token=AT.secret.sig&refresh_token=RT-secret&type=recovery&expires_in=3600");
  await expect(page.getByLabel("รหัสผ่านใหม่", { exact: true })).toBeVisible();
  expect(page.url()).not.toContain("secret");
  expect(page.url()).not.toContain("#");
  await page.getByLabel("รหัสผ่านใหม่", { exact: true }).fill("New1234");
  await page.getByLabel("ยืนยันรหัสผ่านใหม่").fill("Other99");
  await page.getByRole("button", { name: "ตั้งรหัสผ่านใหม่" }).click();
  await expect(page.getByRole("main").getByRole("alert")).toHaveText("รหัสผ่านทั้งสองช่องไม่ตรงกัน");
  expect(seen).toHaveLength(0);
  await page.getByLabel("ยืนยันรหัสผ่านใหม่").fill("New1234");
  await page.getByRole("button", { name: "ตั้งรหัสผ่านใหม่" }).click();
  await expect(page.getByRole("status")).toContainText("ออกจากระบบทุกอุปกรณ์");
  expect(seen[0].body).toEqual({ access_token: "AT.secret.sig", refresh_token: "RT-secret", password: "New1234" });
  expect(seen[0].path).not.toContain("secret");
  await expect(page.getByRole("link", { name: "เข้าสู่ระบบด้วยรหัสใหม่" })).toHaveAttribute("href", "/login");
  for (const width of [375, 768, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  }
});

test("expired, missing and rejected links offer a new link", async ({ page }) => {
  mockAnonymous(page, {
    "/auth/password-reset/confirm": () => ({ status: 400, json: { error: { code: "RESET_LINK_INVALID" } } }),
  });
  await page.goto("/reset-password#error=access_denied&error_code=otp_expired");
  await expect(page.getByRole("main").getByRole("alert")).toContainText("ลิงก์หมดอายุแล้ว");
  // Email links always open a fresh document; same-path hash changes would not reload.
  await page.goto("about:blank");
  await page.goto("/reset-password");
  await expect(page.getByRole("main").getByRole("alert")).toContainText("ลิงก์ไม่ถูกต้อง");
  await page.goto("about:blank");
  await page.goto("/reset-password#access_token=a.b.c&refresh_token=r&type=recovery");
  await page.getByLabel("รหัสผ่านใหม่", { exact: true }).fill("New1234");
  await page.getByLabel("ยืนยันรหัสผ่านใหม่").fill("New1234");
  await page.getByRole("button", { name: "ตั้งรหัสผ่านใหม่" }).click();
  await expect(page.getByRole("main").getByRole("link", { name: "ขอลิงก์ใหม่" })).toHaveAttribute("href", "/forgot-password");
});
