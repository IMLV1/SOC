"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ApiError, read } from "../lib/api";

type LearnerOverview = {
  user_id: string;
  display_name: string;
  lessons_total: number;
  lessons_completed: number;
  highest_unlocked_ordinal: number;
  exams_in_progress: number;
  exams_awaiting_review: number;
  exams_passed: number;
  exams_failed: number;
  last_activity_at: string | null;
};

type Dashboard = { learners: LearnerOverview[]; needs_review_total: number };

export default function InstructorDashboard() {
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    read<Dashboard>("/admin/learners")
      .then(setDashboard)
      .catch((cause) =>
        setError(cause instanceof ApiError && cause.status === 401 ? "เซสชันหมดอายุ" : "โหลดภาพรวมผู้เรียนไม่สำเร็จ"),
      );
  }, []);
  if (error) return <p role="alert">{error}</p>;
  if (!dashboard) return <p role="status">กำลังโหลดภาพรวมผู้เรียน…</p>;
  return (
    <section aria-labelledby="learners-title">
      <h2 id="learners-title">ภาพรวมผู้เรียนที่ได้รับมอบหมาย</h2>
      <p>
        ข้อสอบรอตรวจ <strong>{dashboard.needs_review_total}</strong> ฉบับ ·{" "}
        <Link href="/instructor/exams">ไปหน้าตรวจข้อสอบ</Link> ·{" "}
        <a href="/api/v1/admin/learners/export" download>
          ดาวน์โหลด CSV
        </a>
      </p>
      {dashboard.learners.length === 0 ? (
        <p>ยังไม่มีผู้เรียนที่ได้รับมอบหมาย</p>
      ) : (
        <div className="table-scroll">
          <table className="history-table">
            <caption className="sr-only">ผู้เรียนที่ได้รับมอบหมาย เรียงตามจำนวนข้อสอบที่รอตรวจ</caption>
            <thead>
              <tr>
                <th scope="col">ผู้เรียน</th>
                <th scope="col">บทเรียน</th>
                <th scope="col">ระดับสูงสุด</th>
                <th scope="col">รอตรวจ</th>
                <th scope="col">ผ่าน / ไม่ผ่าน</th>
                <th scope="col">กิจกรรมล่าสุด</th>
              </tr>
            </thead>
            <tbody>
              {dashboard.learners.map((item) => (
                <tr key={item.user_id}>
                  <td>
                    <Link href={`/instructor/learners/${item.user_id}`}>{item.display_name}</Link>
                  </td>
                  <td>
                    {item.lessons_completed}/{item.lessons_total}
                  </td>
                  <td>ระดับ {item.highest_unlocked_ordinal}</td>
                  <td>{item.exams_awaiting_review > 0 ? `${item.exams_awaiting_review} ฉบับ` : "—"}</td>
                  <td>
                    {item.exams_passed} / {item.exams_failed}
                  </td>
                  <td>{item.last_activity_at ? new Date(item.last_activity_at).toLocaleString("th-TH") : "ยังไม่มี"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
