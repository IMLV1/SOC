#!/usr/bin/env bash
# PreToolUse (Edit|Write|NotebookEdit): ห้ามแก้ไฟล์ใน repo ขณะอยู่บน main/master หรือ detached HEAD
# ให้สร้าง branch ใหม่ (codex/<ชื่องาน>) ก่อนตาม AGENTS.md
set -uo pipefail

repo="${CLAUDE_PROJECT_DIR:-$(pwd)}"
file="$(jq -r '.tool_input.file_path // .tool_input.notebook_path // empty')"

# ไฟล์นอก repo (เช่น scratchpad, memory) ไม่เกี่ยวกับ branch
case "$file" in
  "$repo"/*) ;;
  *) exit 0 ;;
esac

branch="$(git -C "$repo" symbolic-ref --quiet --short HEAD 2>/dev/null || echo DETACHED)"
case "$branch" in
  main|master|DETACHED)
    reason="กำลังอยู่บน '$branch': สร้าง branch ใหม่ก่อนแก้ไฟล์ เช่น git switch -c codex/<ชื่องาน> origin/main แล้วค่อยเปิด PR"
    jq -n --arg r "$reason" '{hookSpecificOutput:{hookEventName:"PreToolUse",permissionDecision:"deny",permissionDecisionReason:$r}}'
    ;;
esac
exit 0
