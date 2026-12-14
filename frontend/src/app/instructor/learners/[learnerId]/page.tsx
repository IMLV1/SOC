"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { type ProgressSummary, ProgressView } from "../../../../features/progress-view";
import { ApiError, read } from "../../../../lib/api";
import { useSession } from "../../../session-provider";

export default function InstructorLearnerPage() {
  const { learnerId } = useParams<{ learnerId: string }>();
  const { session, loading } = useSession();
  const [summary, setSummary] = useState<ProgressSummary | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    if (!session || session.user.role !== "instructor") return;
    read<ProgressSummary>(`/admin/learners/${encodeURIComponent(learnerId)}/progress`)
      .then(setSummary)
      .catch((cause) =>
        setError(
          cause instanceof ApiError && cause.status === 404
            ? "ไม่พบผู้เรียนนี้ในขอบเขตที่คุณได้รับมอบหมาย"
            : cause instanceof ApiError && cause.status === 401
              ? "เซสชันหมดอายุ"
              : "โหลดความคืบหน้าไม่สำเร็จ",
        ),
      );
  }, [session, learnerId]);
  return (
    <main className="run-shell">
      <p>
        <Link href="/instructor">← Instructor</Link>
      </p>
      <h1>{summary ? `ความคืบหน้า: ${summary.display_name}` : "ความคืบหน้าของผู้เรียน"}</h1>
      {loading ? (
        <p role="status">กำลังตรวจบัญชี…</p>
      ) : !session ? (
        <p>
          <Link href="/login">เข้าสู่ระบบ</Link>
        </p>
      ) : session.user.role !== "instructor" ? (
        <p role="alert">หน้านี้ใช้ได้เฉพาะ Instructor</p>
      ) : error ? (
        <p role="alert">{error}</p>
      ) : !summary ? (
        <p role="status">กำลังโหลด…</p>
      ) : (
        <ProgressView summary={summary} />
      )}
    </main>
  );
}
