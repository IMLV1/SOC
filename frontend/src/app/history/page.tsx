"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ApiError, read } from "../../lib/api";
import { useSession } from "../session-provider";

type LevelProgress = {
  level_id: string;
  ordinal: number;
  title: string;
  unlocked: boolean;
  lessons_total: number;
  lessons_completed: number;
  exam_case_count: number;
  passed_attempt_count: number;
};

type ExamHistoryItem = {
  attempt_id: string;
  level_id: string;
  level_title: string;
  status: string;
  score: number | null;
  max_score: number | null;
  started_at: string;
  submitted_at: string | null;
  finalized_at: string | null;
};

export type ProgressSummary = {
  user_id: string;
  display_name: string;
  levels: LevelProgress[];
  practice: { cases_answered: number; submissions: number; classification_correct: number; evidence_correct: number };
  written: { submissions: number };
  runs: { training_total: number; training_completed: number };
  exams: ExamHistoryItem[];
};

export const EXAM_STATUS: Record<string, string> = {
  in_progress: "กำลังทำ",
  submitted: "ส่งแล้ว · รอตรวจ",
  needs_review: "รอผู้สอนตรวจ",
  passed: "ผ่าน",
  failed: "ยังไม่ผ่าน",
  expired: "หมดเวลา",
  reset: "รีเซ็ตโดยผู้ดูแล",
};

const when = (value: string | null) => (value ? new Date(value).toLocaleString("th-TH") : "—");

export function ProgressView({ summary }: { summary: ProgressSummary }) {
  return (
    <>
      <section aria-labelledby="levels-title">
        <h2 id="levels-title">ระดับและบทเรียน</h2>
        <ul className="run-list">
          {summary.levels.map((level) => (
            <li key={level.level_id}>
              <strong>
                ระดับ {level.ordinal}: {level.title}
              </strong>{" "}
              · {level.unlocked ? "ปลดล็อกแล้ว" : "ยังล็อก"} · บทเรียน {level.lessons_completed}/{level.lessons_total} · สอบผ่าน{" "}
              {level.passed_attempt_count}/{level.exam_case_count} ครั้ง
            </li>
          ))}
        </ul>
      </section>
      <section aria-labelledby="practice-title">
        <h2 id="practice-title">การฝึก</h2>
        <ul className="run-list">
          <li>
            ฝึกอ่านหลักฐาน {summary.practice.cases_answered} เคส ({summary.practice.submissions} ครั้ง) · จัดประเภทถูก{" "}
            {summary.practice.classification_correct} · เลือกหลักฐานถูก {summary.practice.evidence_correct}
          </li>
          <li>ส่งข้อเขียน {summary.written.submissions} ครั้ง</li>
          <li>
            รอบฝึกจำลอง {summary.runs.training_total} รอบ (จบแล้ว {summary.runs.training_completed})
          </li>
        </ul>
      </section>
      <section aria-labelledby="exams-title">
        <h2 id="exams-title">ประวัติข้อสอบ</h2>
        {summary.exams.length === 0 ? (
          <p>ยังไม่เคยเริ่มข้อสอบ</p>
        ) : (
          <div className="table-scroll">
            <table className="history-table">
              <caption className="sr-only">ประวัติข้อสอบทุกครั้ง เรียงจากล่าสุด</caption>
              <thead>
                <tr>
                  <th scope="col">ระดับ</th>
                  <th scope="col">สถานะ</th>
                  <th scope="col">คะแนน</th>
                  <th scope="col">เริ่ม</th>
                  <th scope="col">ส่ง</th>
                </tr>
              </thead>
              <tbody>
                {summary.exams.map((exam) => (
                  <tr key={exam.attempt_id}>
                    <td>{exam.level_title}</td>
                    <td>{EXAM_STATUS[exam.status] ?? exam.status}</td>
                    <td>{exam.score === null ? "—" : `${exam.score}/${exam.max_score}`}</td>
                    <td>{when(exam.started_at)}</td>
                    <td>{when(exam.submitted_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <p className="notice">คะแนนแสดงเฉพาะข้อสอบที่ตรวจเสร็จแล้ว และไม่เปิดเฉลยของเคส</p>
      </section>
    </>
  );
}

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
