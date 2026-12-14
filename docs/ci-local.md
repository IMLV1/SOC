# CI ข้อ 03 — วิธีตรวจและเปิดใช้ required check

Workflow อยู่ที่ [.github/workflows/ci.yml](../.github/workflows/ci.yml)
local commands/config และ [GitHub run](https://github.com/IMLV1/SOC/actions/runs/38396418296) ผ่านแล้ว
[PR #3](https://github.com/IMLV1/SOC/pull/3) ถูก merge จาก GitHub ระหว่างการตรวจ โดย agent ไม่ได้สั่ง merge
**branch protection ยังไม่ได้ตั้ง** เพราะ API ตอบ 403 ว่า private repository ต้องใช้แพ็กเกจที่รองรับ
ผลตรวจอยู่ใน [step-03-verification.md](step-03-verification.md)

## ขอบเขตที่ implement

| Job | Checks |
|---|---|
| prototype | syntax 3 files และ model tests 18 cases; ไม่แก้ prototype |
| backend | frozen uv, Ruff lint/format, mypy, foundation tests, OpenAPI validation/approved schema drift, Python import, Markdown file links, gate regression, actionlint และ Bash syntax |
| frontend | npm ci, ESLint, typecheck, Next.js standalone build |
| integration | Compose Linux image build/start, fresh DB migration, real role/transaction tests, HTTP frontend smoke และ worker readiness |
| changes | `scripts/ci_changes.py` ตัดสินว่า PR ต้องรัน prototype/frontend/integration หรือไม่จากไฟล์ที่เปลี่ยน |
| ci-gate | ต้องได้รับ success จากทุก job; skipped ผ่านได้เฉพาะเมื่อ `changes` success และ output ของ job นั้นเป็น `false`; failure/cancelled/missing/malformed ถูกปฏิเสธ |

**อัปเดต 14 ธ.ค. 2026 (ผู้ใช้ขอให้ไม่รัน check ที่ไม่เกี่ยว):** เฉพาะ `pull_request` ที่ข้าม job ที่ไม่เกี่ยว
push main, merge_group และ manual dispatch รันทุก job เสมอ; backend รันทุก PR เพราะตรวจ links/contract/scripts
แก้ `.github/`, `scripts/ci*`, `.node-version`, `.python-version` หรือไฟล์นอกพื้นที่ที่รู้จัก → รันทุก job (fail closed)
เอกสาร/`.claude/` อย่างเดียวรันแค่ changes + backend + gate; prototype/ → prototype; frontend/ → frontend + integration;
backend/, infra/, compose*.yaml, `scripts/init-local.py` → integration. รายละเอียดอยู่ใน `scripts/ci_changes.py` และ tests ใน `scripts/tests/test_ci.py`
ตรวจ remote default branch แล้วเป็น main ไม่ใช้ continue-on-error หรือ pull_request_target
ci-gate มี always() และ needs ครบทุก job; tests ตรวจว่าเพิ่ม job แล้วต้องเพิ่ม gate dependency ด้วย
หากยกเลิกทั้ง workflow จน gate เริ่มไม่ได้ ผล cancelled/pending ต้องยัง block merge เมื่อ required check ตั้งถูกต้อง

Actions pin full commit SHA จาก official repository tags; checkout ไม่เก็บ credential
permissions เป็น contents:read ไม่มี deploy/provider/registry secrets หรือ write token
Node 24.20.0, npm 11.19.0, Python 3.12.14, uv 0.9.5 ตรง local; cache ผูก lockfile
actionlint 1.7.7 download ตรวจ SHA-256; ตรวจ workflow syntax/expressions โดยปิด optional ShellCheck
Bash ตรวจด้วย bash -n และรัน script จริง; ไม่อ้างว่าได้ตรวจ ShellCheck
Markdown checker ตรวจ local inline file targets เท่านั้น ไม่ตรวจ URL ภายนอกหรือ heading anchors
JUnit backend/integration upload 14 วัน เฉพาะ test-results/*.xml ไม่ upload .local, logs, cookies หรือ secrets

CI อัปเดตข้อ 04 เพิ่ม auth integration, generated TypeScript DTO drift และ Chromium auth/Guest E2E แล้ว
approved FastAPI contract เปรียบเทียบกับ OpenAPI แล้ว ส่วน domain schemas ยัง draft
PostgreSQL 17.11 เป็น local baseline เดิม; production/pgvector compatibility รอยืนยันในงานภายหลัง
เพิ่ม regression tests สำหรับ feature ใหม่ใน jobs เดิมต่อไป. ข้อความสถานะด้านล่างที่ผูกกับ branch/วันที่เป็น snapshot; ใช้ checklist และรายงานล่าสุดประกอบก่อนสรุปว่า runner หรือ exam ผ่านแล้ว
ข้อ 05 เพิ่ม fixture/seed/private grants/cursor/exam default-deny tests, container asset isolation,
browser catalog/error states และตรวจ browser bundle หลัง build; [ผล local](step-05-verification.md)
ไม่ใช้ผล GitHub ข้อ 04 อ้างแทน CI ของ branch ข้อ 05

## รัน local

จาก root ใช้ runtimes ตาม pin และติดตั้ง backend/frontend dependencies ก่อน:

```powershell
node --check prototype/app.js
node --check prototype/model.js
node --check prototype/server.cjs
npm --prefix prototype test
cd frontend
npm ci
npm run lint
npm run typecheck
npm run build
cd ../backend
uv sync --frozen
uv run --frozen ruff check app tests migrations ../scripts
uv run --frozen ruff format --check app tests migrations ../scripts
uv run --frozen mypy app
uv run --frozen pytest -m 'not integration' --junitxml=../test-results/backend.xml
uv run --frozen python ../scripts/check-doc-links.py
uv run --frozen python -m unittest discover -s ../scripts/tests -v
cd ..
python scripts/init-local.py
```

เปิด Docker Linux engine แล้วรันใน Bash จาก root (Windows ใช้ Git Bash):

```bash
COMPOSE_PROJECT_NAME=soc-ci-local03 bash scripts/ci-compose.sh
```

สคริปต์ยอมรับเฉพาะ project ที่ขึ้นต้น soc-ci- และมี suffix;
ใช้พอร์ต 18000/13000/55438 เพื่อแยก soc-local 8000/3000/55432
กำหนด SOC_API_PORT/SOC_WEB_PORT/SOC_DB_PORT อื่นถ้าซ้ำ
เลือกชื่อ project ใหม่ที่ไม่มีข้อมูลต้องเก็บ: script ลบ containers/network/volumes ของ project นั้นเมื่อจบ
ไม่ใช้ชื่อ soc-local; test-db เป็น tmpfs แยกจากฐาน app ใน CI อีกชั้น
ไฟล์ secrets สุ่ม local เก็บเดิม; บน GitHub runner สร้างใหม่จาก checkout ทุกครั้ง
reports ถูกเขียนโดย container non-root; test-results เป็น ignored output และไม่ควรเก็บข้อมูลจริง

## ตั้ง required check บน GitHub (ยังติดข้อจำกัดแพ็กเกจ)

1. ทำแล้ว: push f1, เปิด PR #3 เข้า main และตรวจ jobs ทุกตัวผ่านบน GitHub-hosted ubuntu-24.04
2. ที่ repository Settings → Rules → Rulesets (หรือ Branch protection) ตั้ง target main
3. บังคับ Pull Request/review และ Require status checks to pass; เลือก check ชื่อ **ci-gate** จาก GitHub Actions หลังมี run แรก
4. เปิด Require branches to be up to date หรือใช้ merge queue ตามนโยบาย repository; workflow รองรับ merge_group แล้ว
5. ตรวจด้วย PR ทดสอบที่ test fail ว่า merge ถูกกัน และ PR ที่ผ่านได้รับ gate success; ทดสอบ cancelled run ด้วย
6. ถ้า plan/สิทธิ์ repository ไม่รองรับ ruleset ที่เลือก ให้บันทึก limitation ห้ามรายงานว่า protection เปิดแล้ว

ทดสอบ GitHub failure/cancellation แล้ว ดูรายงาน; ยังไม่ได้พิสูจน์ enforced merge blocking
ต้องให้เจ้าของเลือกแพ็กเกจ/นโยบายที่รองรับก่อนทำขั้น 2–5 ไม่เปลี่ยน visibility หรือซื้อแพ็กเกจอัตโนมัติ
ไม่มี release.yml, maintenance หรือ deployment adapter ในข้อ 03

อ้างอิง [GitHub required checks](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks)
และ [workflow syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax)
