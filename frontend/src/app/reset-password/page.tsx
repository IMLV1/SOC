"use client";

import Link from "next/link";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { ApiError, mutate } from "../../lib/api";

type LinkState = "checking" | "ready" | "invalid" | "expired";
type Tokens = { access_token: string; refresh_token: string };

export default function ResetPasswordPage() {
  // Tokens live only in memory; the fragment is removed from the address bar at once
  // so it never reaches history, Referer headers, screenshots or server logs.
  const tokens = useRef<Tokens | null>(null);
  const parsed = useRef<Exclude<LinkState, "checking"> | null>(null);
  const [link, setLink] = useState<LinkState>("checking");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    // Read the fragment once: StrictMode re-runs effects after it has been stripped.
    if (parsed.current === null) {
      const params = new URLSearchParams(window.location.hash.slice(1));
      window.history.replaceState(null, "", window.location.pathname);
      const access = params.get("access_token");
      const refresh = params.get("refresh_token");
      if (params.get("type") === "recovery" && access && refresh) {
        tokens.current = { access_token: access, refresh_token: refresh };
        parsed.current = "ready";
      } else parsed.current = params.get("error_code") === "otp_expired" ? "expired" : "invalid";
    }
    const result = parsed.current;
    // Same deferred state update as other URL-driven pages (runs, practice).
    const timer = setTimeout(() => setLink(result), 0);
    return () => clearTimeout(timer);
  }, []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const password = String(data.get("password") ?? "");
    if (password !== String(data.get("confirm") ?? "")) {
      setError("รหัสผ่านทั้งสองช่องไม่ตรงกัน");
      return;
    }
    if (!tokens.current) return;
    setBusy(true);
    setError("");
    try {
      await mutate("/auth/password-reset/confirm", { ...tokens.current, password });
      tokens.current = null;
      setDone(true);
    } catch (cause) {
      if (cause instanceof ApiError && cause.code === "RESET_LINK_INVALID") {
        tokens.current = null;
        setLink("invalid");
      } else
        setError(
          cause instanceof ApiError && cause.status === 422
            ? "รหัสผ่านต้องยาว 6–12 ตัวอักษร"
            : cause instanceof ApiError && cause.status === 429
              ? "ลองบ่อยเกินไป รอสักครู่แล้วลองใหม่"
              : "ตั้งรหัสผ่านไม่สำเร็จ ลองใหม่อีกครั้ง",
        );
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="auth-page">
      <section className="auth-card" aria-labelledby="reset-title">
        <p className="eyebrow">RESET PASSWORD</p>
        <h1 id="reset-title">ตั้งรหัสผ่านใหม่</h1>
        {done ? (
          <p role="status">
            ตั้งรหัสผ่านใหม่แล้ว ระบบออกจากระบบทุกอุปกรณ์ให้ <Link href="/login">เข้าสู่ระบบด้วยรหัสใหม่</Link>
          </p>
        ) : link === "checking" ? (
          <p role="status">กำลังตรวจลิงก์…</p>
        ) : link !== "ready" ? (
          <p role="alert">
            {link === "expired" ? "ลิงก์หมดอายุแล้ว" : "ลิงก์ไม่ถูกต้องหรือถูกใช้ไปแล้ว"}{" "}
            <Link href="/forgot-password">ขอลิงก์ใหม่</Link>
          </p>
        ) : (
          <form onSubmit={submit}>
            <label>
              รหัสผ่านใหม่
              <input name="password" type="password" autoComplete="new-password" required minLength={6} maxLength={12} aria-describedby="reset-help" />
            </label>
            <label>
              ยืนยันรหัสผ่านใหม่
              <input name="confirm" type="password" autoComplete="new-password" required minLength={6} maxLength={12} />
            </label>
            <p className="form-help" id="reset-help">
              6–12 ตัวอักษร เมื่อสำเร็จระบบจะออกจากระบบทุกอุปกรณ์
            </p>
            <button disabled={busy} type="submit">
              {busy ? "กำลังบันทึก…" : "ตั้งรหัสผ่านใหม่"}
            </button>
            {error && <p role="alert">{error}</p>}
          </form>
        )}
      </section>
    </main>
  );
}
