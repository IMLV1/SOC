# ที่มาของ skills ในโฟลเดอร์นี้

คัดลอกจาก <https://github.com/thananon/9arm-skills> commit `a1fc303b274ed06c32d405ba5a6db00ded6e5663`
(bucket `engineering/` และ `productivity/` ตาม `.claude-plugin/plugin.json` ของต้นทาง) แก้เฉพาะ relative link ใน `post-mortem` ให้ตรงโครงสร้างแบน (`../management-talk/SKILL.md`)

| Skill | ใช้เมื่อ | หมายเหตุใน repo นี้ |
|---|---|---|
| `debug-mantra` | เริ่ม debug: reproduce → fail path → falsify → breadcrumb ledger | |
| `post-mortem` | เขียนบันทึกหลังแก้ bug ที่ validate แล้ว | ไม่มี JIRA ใน repo นี้; ใช้ PR หรือไฟล์ใน `docs/` แทน |
| `scrutinize` | review plan/PR/diff แบบคนนอก | |
| `qwen-agent` | ส่งงานง่ายให้ `claude-9arm` | ต้องมี alias `claude-9arm` ในเครื่องก่อน; ห้ามส่งงานที่แตะ secrets/เฉลย/สิทธิ์ |
| `management-talk` | เขียนสรุปให้ผู้บริหาร/อาจารย์ | |
| `qwenchance` | กันวนลูป/คุม context ในงานยาว | อ้างถึง skill `handoff` ที่ยังไม่มีใน repo นี้ |

ต้นทางไม่ได้ระบุ license ไว้ ถ้าจะเผยแพร่ต่อนอกทีม ให้ตรวจสิทธิ์กับเจ้าของ repo ก่อน
อัปเดต: clone ต้นทางใหม่ อ่าน diff ทุกไฟล์ก่อนคัดลอกทับ แล้วแก้ commit SHA ด้านบน
