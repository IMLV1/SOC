"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ApiError, read } from "../../lib/api";
import { type ProgressSummary, ProgressView } from "../../features/progress-view";
import { useSession } from "../session-provider";

export default function HistoryPage() {
  const { session, loading } = useSession();
  const [summary, setSummary] = useState<ProgressSummary | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    if (!session) return;
    read<ProgressSummary>("/me/progress")
      .then(setSummary)
      .catch((cause) =>
        setError(cause instanceof ApiError && cause.status === 401 ? "เซสชันหมดอายุ กรุณาเข้าสู่ระบบใหม่" : "โหลดประวัติไม่สำเร็จ ลองใหม่อีกครั้ง"),
      );
  }, [session]);
  return (
    <main className="run-shell">
      <h1>ประวัติการเรียนของฉัน</h1>
      {loading ? (
        <p role="status">กำลังตรวจบัญชี…</p>
      ) : !session ? (
        <p>
          <Link href="/login">เข้าสู่ระบบ</Link> เพื่อดูประวัติ
        </p>
      ) : error ? (
        <p role="alert">{error}</p>
      ) : !summary ? (
        <p role="status">กำลังโหลดประวัติ…</p>
      ) : (
        <>
          <p>
            <a className="button button-secondary" href="/api/v1/me/progress/export" download>
              ดาวน์โหลด CSV
            </a>
          </p>
          <ProgressView summary={summary} />
        </>
      )}
    </main>
  );
}
