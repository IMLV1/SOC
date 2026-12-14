@AGENTS.md

# ส่วนเพิ่มสำหรับ Claude Code

กฎของ repository อยู่ใน `AGENTS.md` ด้านบน (import ไว้เพื่อให้มีแหล่งกฎที่เดียว) ส่วนนี้มีเฉพาะสิ่งที่เกี่ยวกับ Claude Code

## Workflow ที่ตั้งไว้ใน `.claude/`

- Hooks ใน `.claude/settings.json`:
  - `require-branch.sh` ปฏิเสธ Edit/Write บน `main`/`master`/detached HEAD ให้สร้าง `codex/<ชื่องาน>` ก่อน
  - `auto-commit.sh` commit ไฟล์ที่แก้ด้วย Edit/Write ทันที และไฟล์ tracked ที่ค้างเมื่อจบ prompt
  - ไฟล์ที่แก้หรือสร้างด้วยคำสั่ง shell (`sed`, `python`, `ruff format`, `npm install`) จะไม่ถูก commit ระหว่างทาง ให้ `git add <path>` แล้ว commit เองพร้อมข้อความที่อธิบายงาน
- Hooks ไม่ push และไม่เปิด PR: จบงานแล้ว push branch และ `gh pr create` เข้า `main`; merge เมื่อผู้ใช้สั่งเท่านั้น
- Skills จาก 9arm-skills อยู่ใน `.claude/skills/` (ที่มาและข้อจำกัดใน `.claude/skills/SOURCE.md`)

## เครื่องมือในเครื่อง (macOS)

- Node 24.20.0/npm 11.19.0 ผ่าน `fnm`, uv 0.9.5 ใน `~/.local/bin`, CPython 3.12.14 และ colima + docker CLI + buildx ดู `docs/getting-started.md`
- Shell เริ่มต้นเป็น zsh: ใน Bash tool ให้ `eval "$(fnm env)"` และ `export PATH="$HOME/.local/bin:$PATH"` ก่อนใช้ npm/uv; `python3` ของระบบเป็น 3.9 ให้ใช้ `uv run --frozen python` สำหรับโค้ดใน repo
- PostgreSQL ทดสอบแบบทิ้งได้: รัน image `soc-postgres-vector:local` แยก container ชื่อ `soc_test_*` แล้วตั้ง `SOC_TEST_DB_*`, `SOC_TEST_ALLOW_RESET=yes`, `SOC_TEST_SECRETS_DIR=<repo>/.local/secrets`
- Integration + E2E เต็มชุด: `COMPOSE_PROJECT_NAME=soc-ci-<ชื่อ> bash scripts/ci-compose.sh` (ลบ volumes ของ project นั้นเมื่อจบ)

## CI

- `changes` job (`scripts/ci_changes.py`) ข้าม job ที่ไม่เกี่ยวเฉพาะใน pull request; `ci-gate` ยอมรับ skip เฉพาะที่ `changes` สั่งไว้ ดู `docs/ci-local.md`
- Railway (project `prolific-nourishment`) deploy จาก `main` หลัง CI: merge หลาย PR ติดกันทำให้ CI ของ commit ก่อนหน้าถูก cancel (concurrency) และ deploy ของ commit เหล่านั้นถูกยกเลิก ให้ตรวจ deploy ของ commit สุดท้ายบน Railway จริงก่อนรายงานว่า deploy สำเร็จ
