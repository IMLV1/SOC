# แผนแก้ bug จากการตรวจโค้ด — 14 ธ.ค. 2026

ตรวจบน branch `codex/infra-bug-plan` (ฐาน `main` ที่ `b33b0d8` + PR #25) เป็นการอ่านโค้ดและรัน checks ในเครื่อง
**อัปเดต 14 ธ.ค. 2026:** BUG-1–3 แก้แล้วบน branch `codex/exam-grading-fixes` (ผู้ใช้เลือกทางเลือก A ของ BUG-2)

| Bug | แก้ที่ | Regression test |
|---|---|---|
| BUG-1 | `evaluation/__main__.py` จับ exception แล้ว `settle` job; `grading/exam_ai.py::fail_exhausted_exam_grades` ย้าย attempt ที่ job หมด retry ไป `needs_review` + audit | `test_evaluator_survives_handler_failure_and_retries_job`, `test_exhausted_grading_job_moves_attempt_to_needs_review[running_exhausted,failed_by_worker]` |
| BUG-2 | `tutor/quota.py::try_reserve_logical_request` ตรวจโควตาก่อนเพิ่ม ledger; `exams/routes.py` submit คืน `needs_review` + `AI_QUOTA_EXCEEDED` | `test_exhausted_ai_quota_still_freezes_exam_answer_for_review` |
| BUG-3 | `learning/access.py::grant_next_level_if_earned` (`>=`, นับเฉพาะ case ที่ enabled) ใช้ทั้ง AI grading และ Instructor review; lazy backfill ใช้นิยามเดียวกัน | `test_next_level_unlocks_when_passes_exceed_shrunken_case_bank` |

Tests ทั้ง 5 ตัว (`backend/tests/test_exam_grading_fixes.py`) fail บนโค้ดก่อนแก้และผ่านหลังแก้ บน PostgreSQL 17.11 ที่ทิ้งได้
ส่วนด้านล่างคือแผนเดิม เก็บไว้เป็นบันทึกเหตุผล

## ผลตรวจที่ใช้ประกอบ

| ส่วน | ผล |
|---|---|
| Backend ruff check/format, mypy | ผ่าน |
| Backend unit (`-m 'not integration'`) | 327 passed, 110 deselected |
| Frontend Node tests / lint / typecheck / build / asset guard | 15 passed / ผ่าน / ผ่าน / ผ่าน / 1 passed |
| Compose integration + E2E (`scripts/ci-compose.sh`) | ดูหัวข้อ “Integration” ด้านล่าง |

## Bug ที่พบ (เรียงตามความรุนแรง)

### BUG-1 (สูง) — Evaluator ล้มทั้ง process เมื่อ job ใด job หนึ่ง raise และ attempt ค้าง `submitted` ถาวร

- ตำแหน่ง: `backend/app/evaluation/__main__.py:51-75` เรียก `process_exam_grade`/`finalize` โดยไม่มี `try/except`
  ต่างจาก worker (`backend/app/worker/jobs.py:263-286`) ที่ `settle` job เมื่อ handler raise
- ผล: exception ใดก็ตาม (เช่น `.one()` ไม่พบ truth, DB error, `LeaseLost`) หลุดถึง `main()` → evaluator exit 2
  งาน finalize ของผู้ใช้อื่นหยุดตามจน container restart. job ถูก reclaim สูงสุด 3 ครั้งแล้ว worker ทำ `LEASE_EXHAUSTED`
  (`jobs.py:43-47`) แต่ **ไม่มีใครเปลี่ยน `exam_attempts.status` จาก `submitted`** และ `exam_ai_grades` ค้าง `queued/running`
- ผลต่อผู้เรียน: `require_no_exam` (`learning/access.py:86-94`) ถือ `submitted` เป็น active → ล็อก practice/tutor/สอบใหม่ไม่มีกำหนด
  ทางออก reset ของ operator (migration 0027) รองรับเฉพาะ `needs_review` + `DIFY_CONFIGURATION_INVALID`
- แผนแก้:
  1. เขียน integration test: บังคับ `process_exam_grade` raise แล้วยืนยันว่า evaluator ไม่ตาย, job settle และ attempt ไป `needs_review`
  2. ห่อ dispatch ใน evaluator ด้วย `try/except Exception` แล้ว settle แบบเดียวกับ worker (fenced ด้วย lease token)
  3. เมื่อ `exam_grade` หมด attempts ให้ transaction เดียวกันตั้ง `exam_ai_grades.status='needs_review'`,
     `error_code='EXAM_GRADE_JOB_EXHAUSTED'`, usage `unknown` ถ้า `dispatch_started_at` ไม่ว่าง และ attempt → `needs_review`
     (ตาม SRS: provider/ระบบล้ม → `needs_review` ไม่ auto-pass)
  4. ทดสอบบน PostgreSQL จริงรวม lease หมดระหว่างเรียก Dify และ evaluator สองตัวแย่ง job เดียวกัน

### BUG-2 (สูง) — ส่งข้อสอบไม่ได้ (429) ถ้าใช้โควตา AI รายวันครบแล้ว

- ตำแหน่ง: `backend/app/exams/routes.py:623-631` เรียก `reserve_logical_request` ใน transaction ของ submit;
  `backend/app/tutor/quota.py:38-39` raise `AuthError(429, "AI_QUOTA_EXCEEDED")` → rollback คำตอบทั้งหมด
- ผล: ผู้เรียนที่ใช้ Tutor/practice AI/ข้อเขียนครบ 20 ครั้งในวันนั้นส่งข้อสอบไม่ได้ และ attempt หมดอายุใน 24 ชม.
  หน้า exam ไม่มีข้อความสำหรับ `AI_QUOTA_EXCEEDED` (มีเฉพาะ `frontend/src/features/lesson-tutor.tsx:15`)
  ไม่มี test ครอบกรณีนี้. ขัดกับ SRS §4 ที่ submit ต้อง freeze คำตอบ และ D-02 ที่แยกโควตา AI จากการสอบ
- ข้อสังเกตรอง: `reserve_logical_request` เพิ่ม ledger `system` ก่อนตรวจ ledger ผู้ใช้ ถ้าเปลี่ยนไปจับ 429 แล้วทำต่อ
  ตัวนับ system จะเกินจริง
- แผนแก้ (**ต้องให้ผู้ใช้เลือก policy ก่อน** เพราะกระทบโควตา/การให้คะแนน):
  - ทางเลือก A (เสนอ): submit สำเร็จเสมอ; ถ้าโควตาหมดให้ attempt เป็น `needs_review` พร้อม `error_code='AI_QUOTA_EXCEEDED'` ไม่ dispatch Dify
  - ทางเลือก B: ไม่นับ `exam_grade` เป็น logical request ของผู้เรียน (ใช้ cap ระดับระบบแทน)
  - ทั้งสองทาง: เพิ่ม `try_reserve_logical_request` ที่ตรวจ ledger ผู้ใช้ก่อนเพิ่มทั้งสอง ledger, test 20 ครั้งแล้ว submit, และ UI message

### BUG-3 (กลาง) — เงื่อนไขปลดล็อกใช้ `==` ทำให้พลาดได้เมื่อจำนวนเคสเปลี่ยน และนับไม่ตรงกับ UI

- ตำแหน่ง: `backend/app/grading/exam_ai.py:418` และ `backend/app/exams/routes.py:942` ใช้ `cases == passed_attempts`
  ขณะที่ `learning/access.py:58` ใช้ `passed_count < case_count` (เท่ากับ `>=`). `learning/routes.py:108-115` นับเฉพาะ attempt ของ case ที่ `enabled`
  แต่เส้นทางปลดล็อกนับทุก attempt
- ผล: ถ้า operator ลด/ปิด case หลังผู้เรียนผ่านบางส่วน การผ่านครั้งถัดไปจะข้ามค่าที่เท่ากันและไม่ปลดล็อกทันที
  (lazy backfill ใน `require_level` ช่วยได้เฉพาะเมื่อมีการเรียก endpoint ของระดับถัดไป ส่วน `level_statuses` ใน UI ยังแสดงว่าล็อก)
  และ UI แสดง X/3 ไม่ตรงกับตัวนับที่ใช้ปลดล็อก
- แผนแก้: ย้ายการคำนวณไปที่ฟังก์ชันเดียว (เช่น reuse `materialize_level_unlock`) ใช้ `>=` และนิยามการนับเดียวกันทุกที่
  เพิ่ม test เปลี่ยนจำนวน case ระหว่างทาง และ test ว่า `passed_case_count` เท่ากับตัวนับที่ใช้ปลดล็อก

## Infra / เอกสารที่ไม่ตรงกัน (แก้แล้วหรือรอยืนยัน)

- เครื่องพัฒนา macOS ไม่มี Docker/Node/uv/Python ตาม pin: ติดตั้งแล้ว และบันทึกขั้นตอนใน [getting-started](getting-started.md#macos-apple-silicon-ด้วย-homebrew--ตรวจ-14-ธค-2026)
- `docs/getting-started.md` ระบุ Next.js 16.4.0 แต่ lockfile เป็น 16.4.1: แก้แล้ว
- `compose.yaml` mount `dify_app_key` ให้ worker/evaluator เสมอ ขณะที่ `compose.dify.yaml` ระบุว่าเป็น opt-in:
  ไม่ใช่ bug (ไฟล์ว่างจาก `init-local.py` และ provider ยัง `mock`) แต่ควรแก้คำอธิบายให้ตรง **รอยืนยันว่าตั้งใจ**
- `frontend/next-env.d.ts` ที่ commit ไว้ (`bdc087b`) อ้าง `.next/dev/types/*` ซึ่ง `next dev` สร้าง แต่ `npm run build`/`typecheck`
  เขียนกลับเป็น `.next/types/*` ทำให้ working tree สกปรกทุกครั้งที่ build (และ hook auto-commit จะเก็บไฟล์ generated)
  ข้อเสนอ: เอาไฟล์ออกจาก git และเพิ่มใน `.gitignore` ตามคำแนะนำของ Next.js เพราะ `typecheck` รัน `next typegen` สร้างให้อยู่แล้ว
  **ผู้ใช้ยืนยันแล้ว 14 ธ.ค. 2026:** เอาออกจาก git และเพิ่มใน `.gitignore` (branch `codex/untrack-next-env`)
  ตรวจบน tree ที่ไม่มีไฟล์: `npm run lint` ผ่าน และ `npm run typecheck` สร้างไฟล์ใหม่ให้เอง

## ลำดับที่เสนอ

1. BUG-1 → ป้องกันผู้เรียนติดล็อกถาวรและ evaluator ล่มทั้งตัว (ไม่ต้องรอ policy)
2. BUG-2 → รอผู้ใช้เลือกทางเลือก A/B แล้วทำพร้อม test และ UI
3. BUG-3 → refactor การนับและการปลดล็อกให้ใช้ที่เดียว
4. งานเอกสารสถานะที่ค้างจากการอ่านเอกสารรอบก่อน (current-system, D-05, auto-login) แยก PR

แต่ละข้อทำใน branch `codex/<ชื่องาน>` ของตัวเอง เริ่มจาก failing test บน PostgreSQL จริงก่อนแก้
