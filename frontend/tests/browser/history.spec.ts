import { expect, test } from "@playwright/test";

const user = { id: "17000000-0000-4000-8000-000000000001", role: "analyst", display_name: "Learner", email: "learner@example.test", status: "active" };
const summary = {
  user_id: user.id,
  display_name: "Learner",
  levels: [
    { level_id: "17000000-0000-4000-8000-000000000101", ordinal: 1, title: "เริ่มต้น", unlocked: true, lessons_total: 3, lessons_completed: 3, exam_case_count: 3, passed_attempt_count: 1 },
    { level_id: "17000000-0000-4000-8000-000000000102", ordinal: 2, title: "กลาง", unlocked: false, lessons_total: 3, lessons_completed: 0, exam_case_count: 2, passed_attempt_count: 0 },
  ],
  practice: { cases_answered: 4, submissions: 5, classification_correct: 3, evidence_correct: 2 },
  written: { submissions: 1 },
  runs: { training_total: 2, training_completed: 1 },
  exams: [
    { attempt_id: "17000000-0000-4000-8000-000000000201", level_id: "17000000-0000-4000-8000-000000000101", level_title: "เริ่มต้น", status: "needs_review", score: null, max_score: null, started_at: "2026-12-01T01:00:00Z", submitted_at: "2026-12-01T01:30:00Z", finalized_at: null },
    { attempt_id: "17000000-0000-4000-8000-000000000202", level_id: "17000000-0000-4000-8000-000000000101", level_title: "<img src=x onerror=alert(1)>", status: "passed", score: 6, max_score: 8, started_at: "2026-11-30T01:00:00Z", submitted_at: "2026-11-30T01:30:00Z", finalized_at: "2026-11-30T01:31:00Z" },
  ],
};

test("history shows own progress, escapes titles, scores only finalized exams and fits small screens", async ({ page }) => {
  let dialogs = 0;
  page.on("dialog", (dialog) => {
    dialogs += 1;
    void dialog.dismiss();
  });
  await page.route("**/api/v1/**", (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/auth/session")) return route.fulfill({ json: { data: { csrf_token: "test-only", user, expires_at: "2099-01-01T00:00:00Z" } } });
    if (path.endsWith("/me/progress")) return route.fulfill({ json: { data: summary } });
    return route.fulfill({ status: 404, json: { error: { code: "NOT_FOUND" } } });
  });
  await page.goto("/history");
  await expect(page.getByRole("heading", { name: "ประวัติการเรียนของฉัน" })).toBeVisible();
  await expect(page.getByText("ระดับ 1: เริ่มต้น")).toBeVisible();
  await expect(page.getByText("ฝึกอ่านหลักฐาน 4 เคส (5 ครั้ง)", { exact: false })).toBeVisible();
  const rows = page.getByRole("row");
  await expect(rows.nth(1)).toContainText("รอผู้สอนตรวจ");
  await expect(rows.nth(1)).toContainText("—");
  await expect(rows.nth(2)).toContainText("6/8");
  await expect(page.getByText("<img src=x onerror=alert(1)>")).toBeVisible();
  await expect(page.getByRole("link", { name: "ดาวน์โหลด CSV" })).toHaveAttribute("href", "/api/v1/me/progress/export");
  await expect(page.getByRole("link", { name: "ประวัติของฉัน" })).toHaveAttribute("aria-current", "page");
  for (const width of [375, 768, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  }
  expect(dialogs).toBe(0);
});

test("history reports an expired session instead of an empty page", async ({ page }) => {
  await page.route("**/api/v1/**", (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/auth/session")) return route.fulfill({ json: { data: { csrf_token: "test-only", user, expires_at: "2099-01-01T00:00:00Z" } } });
    if (path.endsWith("/me/progress")) return route.fulfill({ status: 401, json: { error: { code: "AUTH_REQUIRED" } } });
    return route.fulfill({ status: 404, json: { error: { code: "NOT_FOUND" } } });
  });
  await page.goto("/history");
  // Next.js also renders an empty route announcer with role=alert; target the page's own message.
  await expect(page.getByRole("main").getByRole("alert")).toHaveText("เซสชันหมดอายุ กรุณาเข้าสู่ระบบใหม่");
});
