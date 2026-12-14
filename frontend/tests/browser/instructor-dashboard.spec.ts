import { expect, test } from "@playwright/test";

const instructor = { id: "18000000-0000-4000-8000-000000000001", role: "instructor", display_name: "Coach", email: "coach@example.test", status: "active" };
const learnerId = "18000000-0000-4000-8000-000000000002";
const dashboard = {
  learners: [
    { user_id: learnerId, display_name: "<b>Learner</b>", lessons_total: 9, lessons_completed: 4, highest_unlocked_ordinal: 2, exams_in_progress: 0, exams_awaiting_review: 2, exams_passed: 3, exams_failed: 1, last_activity_at: "2026-12-10T03:00:00Z" },
  ],
  needs_review_total: 2,
};
const summary = {
  user_id: learnerId,
  display_name: "<b>Learner</b>",
  levels: [{ level_id: "18000000-0000-4000-8000-000000000101", ordinal: 1, title: "เริ่มต้น", unlocked: true, lessons_total: 3, lessons_completed: 3, exam_case_count: 3, passed_attempt_count: 3 }],
  practice: { cases_answered: 1, submissions: 1, classification_correct: 1, evidence_correct: 0 },
  written: { submissions: 0 },
  runs: { training_total: 0, training_completed: 0 },
  exams: [],
};

function mock(page: import("@playwright/test").Page, detailStatus = 200) {
  return page.route("**/api/v1/**", (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/auth/session")) return route.fulfill({ json: { data: { csrf_token: "test-only", user: instructor, expires_at: "2099-01-01T00:00:00Z" } } });
    if (path.endsWith("/admin/learners")) return route.fulfill({ json: { data: dashboard } });
    if (path.endsWith("/admin/runs")) return route.fulfill({ json: { data: [] } });
    if (path.endsWith(`/admin/learners/${learnerId}/progress`))
      return detailStatus === 200 ? route.fulfill({ json: { data: summary } }) : route.fulfill({ status: detailStatus, json: { error: { code: "NOT_FOUND" } } });
    return route.fulfill({ status: 404, json: { error: { code: "NOT_FOUND" } } });
  });
}

test("instructor dashboard lists assigned learners with review counts and fits small screens", async ({ page }) => {
  await mock(page);
  await page.goto("/instructor");
  await expect(page.getByText("ข้อสอบรอตรวจ")).toContainText("2");
  const row = page.getByRole("row").nth(1);
  await expect(row).toContainText("4/9");
  await expect(row).toContainText("ระดับ 2");
  await expect(row).toContainText("2 ฉบับ");
  await expect(row.getByRole("link", { name: "<b>Learner</b>" })).toHaveAttribute("href", `/instructor/learners/${learnerId}`);
  await expect(page.getByRole("link", { name: "ดาวน์โหลด CSV" })).toHaveAttribute("href", "/api/v1/admin/learners/export");
  for (const width of [375, 768, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  }
});

test("instructor learner detail shows the allowlisted summary", async ({ page }) => {
  await mock(page);
  await page.goto(`/instructor/learners/${learnerId}`);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("ความคืบหน้า: <b>Learner</b>");
  await expect(page.getByText("ระดับ 1: เริ่มต้น")).toBeVisible();
  await expect(page.getByText("ยังไม่เคยเริ่มข้อสอบ")).toBeVisible();
});

test("unassigned learner detail says out of scope", async ({ page }) => {
  await mock(page, 404);
  await page.goto(`/instructor/learners/${learnerId}`);
  await expect(page.getByRole("main").getByRole("alert")).toHaveText("ไม่พบผู้เรียนนี้ในขอบเขตที่คุณได้รับมอบหมาย");
});
