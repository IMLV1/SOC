"use client";

import Link from "next/link";
import { type FormEvent, useState } from "react";
import { ApiError, mutate } from "../../lib/api";

const GENERIC = "หากอีเมลนี้มีบัญชีที่รองรับ ระบบจะส่งลิงก์ตั้งรหัสผ่านใหม่ให้ ตรวจกล่องจดหมาย (รวมถึงสแปม)";

export default function ForgotPasswordPage() {
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const email = String(new FormData(event.currentTarget).get("email") ?? "");
    setBusy(true);
    setError("");
    try {
      await mutate("/auth/password-reset/request", { email });
      setDone(true);
    } catch (cause) {
      setError(
        cause instanceof ApiError && cause.status === 429
          ? "ขอลิงก์บ่อยเกินไป รอสักครู่แล้วลองใหม่"
          : cause instanceof ApiError && cause.status === 503
            ? "ระบบลืมรหัสผ่านยังไม่เปิดใช้งานในสภาพแวดล้อมนี้"
            : "ส่งคำขอไม่สำเร็จ ลองใหม่อีกครั้ง",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="auth-page">
      <section className="auth-card" aria-labelledby="forgot-title">
        <p className="eyebrow">RESET PASSWORD</p>
        <h1 id="forgot-title">ลืมรหัสผ่าน</h1>
        {done ? (
          <p role="status">{GENERIC}</p>
        ) : (
          <form onSubmit={submit}>
            <label>
              อีเมลของบัญชี
              <input name="email" type="email" autoComplete="email" required maxLength={254} />
            </label>
            <p className="form-help">บัญชีที่สมัครด้วย Google อย่างเดียวให้เข้าสู่ระบบด้วย Google ต่อไป</p>
            <button disabled={busy} type="submit">
              {busy ? "กำลังส่ง…" : "ส่งลิงก์ตั้งรหัสผ่าน"}
            </button>
            {error && <p role="alert">{error}</p>}
          </form>
        )}
        <p className="auth-links">
          <Link href="/login">กลับไปหน้าเข้าสู่ระบบ</Link>
        </p>
      </section>
    </main>
  );
}
