#!/usr/bin/env bash
# Auto-commit สำหรับ Claude Code
#   auto-commit.sh file  (PostToolUse Edit|Write|NotebookEdit) — commit เฉพาะไฟล์ที่เพิ่งแก้
#   auto-commit.sh stop  (Stop)                               — commit ไฟล์ tracked ที่ยังค้างเมื่อจบแต่ละ prompt
# ไม่ commit บน main/master/detached, ระหว่าง merge/rebase, ไฟล์ ignored หรือไฟล์ที่ดูเหมือน secret
# ไม่ push และไม่เปิด PR เอง
set -uo pipefail

mode="${1:-file}"
repo="${CLAUDE_PROJECT_DIR:-$(pwd)}"
trailer="Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
input="$(cat)"

git_() { git -C "$repo" "$@"; }

branch="$(git_ symbolic-ref --quiet --short HEAD 2>/dev/null || echo DETACHED)"
case "$branch" in main|master|DETACHED) exit 0 ;; esac

gitdir="$(git_ rev-parse --absolute-git-dir 2>/dev/null)" || exit 0
for marker in MERGE_HEAD CHERRY_PICK_HEAD REVERT_HEAD rebase-merge rebase-apply; do
  [ -e "$gitdir/$marker" ] && exit 0
done

is_secret_like() {
  case "$1" in
    .env|.env.*|*/.env|*/.env.*) [[ "$1" == *.env.example ]] && return 1 || return 0 ;;
    .local/*|*/.local/*|*.pem|*.key|*.p12|*secret*|*credential*|*settings.local.json) return 0 ;;
  esac
  return 1
}

if [ "$mode" = "file" ]; then
  file="$(printf '%s' "$input" | jq -r '.tool_input.file_path // .tool_input.notebook_path // empty')"
  case "$file" in "$repo"/*) ;; *) exit 0 ;; esac
  rel="${file#"$repo"/}"
  [ -e "$file" ] || exit 0
  is_secret_like "$rel" && exit 0
  git_ check-ignore -q -- "$rel" && exit 0
  git_ add -- "$rel" || exit 0
  git_ diff --cached --quiet -- "$rel" && exit 0
  git_ commit --quiet -m "chore(claude): update $rel" -m "$trailer" -- "$rel" >/dev/null 2>&1 \
    && jq -n --arg m "auto-commit: $rel ($(git_ rev-parse --short HEAD))" '{systemMessage:$m}'
  exit 0
fi

# stop: เฉพาะไฟล์ที่ git track อยู่แล้ว (ไม่เก็บ untracked เพื่อกันหลุด secrets/ไฟล์ไม่เกี่ยวข้อง)
# bash 3.2 (macOS) ไม่มี mapfile จึงอ่านทีละบรรทัด
files=()
while IFS= read -r f; do
  [ -n "$f" ] || continue
  is_secret_like "$f" || files+=("$f")
done < <(git_ diff --name-only HEAD -- 2>/dev/null)
[ "${#files[@]}" -eq 0 ] && exit 0
git_ add -u -- "${files[@]}" || exit 0
git_ diff --cached --quiet -- "${files[@]}" && exit 0
git_ commit --quiet -m "chore(claude): end-of-prompt changes (${#files[@]} files)" -m "$trailer" -- "${files[@]}" >/dev/null 2>&1 \
  && jq -n --arg m "auto-commit: ${#files[@]} files ($(git_ rev-parse --short HEAD))" '{systemMessage:$m}'
exit 0
