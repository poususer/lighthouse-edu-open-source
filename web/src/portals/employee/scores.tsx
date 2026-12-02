import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { request } from "../../shared/api-client";
import { dayjs } from "../../shared/format";
import { useStaffNames } from "../../shared/labels";
import type { S } from "../../shared/types";
import { Button, Card, errMsg, Field, FormGrid, inputCls, Modal, PageHead, toast } from "../../shared/ui/kit";
import { BoardState, Skeleton } from "../../shared/ui/state";
import p from "../../shared/ui/page.module.css";
import css from "./employee.module.css";

type Score = S["Score"];

/** 2025-2026-1 → 2025–2026 学年第一学期 */
export function semesterName(s: string) {
  const m = /^(\d{4})-(\d{4})-(\d)$/.exec(s);
  if (!m) return s;
  return `${m[1]}–${m[2]} 学年第${m[3] === "1" ? "一" : m[3] === "2" ? "二" : m[3]}学期`;
}

/** 按学分加权平均；没有学分的按 1 计。 */
export function weighted(rows: Score[]) {
  const w = rows.reduce((a, r) => a + (r.credit ?? 1), 0);
  return w ? rows.reduce((a, r) => a + r.score * (r.credit ?? 1), 0) / w : 0;
}

function currentSemester() {
  const d = dayjs();
  const y = d.year();
  return d.month() >= 7 ? `${y}-${y + 1}-1` : d.month() <= 0 ? `${y - 1}-${y}-1` : `${y - 1}-${y}-2`;
}

export function Component() {
  const { id } = useParams();
  const nav = useNavigate();
  const qc = useQueryClient();
  const { name } = useStaffNames();
  const [editing, setEditing] = useState<Score | "new" | null>(null);

  const q = useQuery({
    queryKey: ["scores", id],
    queryFn: async () => (await request<S["ScoreList"]>("listStudentScores", { path: { student_id: id! } })).data.items,
  });
  const profile = useQuery({
    queryKey: ["student", id],
    queryFn: async () => (await request<S["StudentProfile"]>("getStudentProfile", { path: { student_id: id! } })).data,
  });
  const studentName = profile.data?.real_name;

  const groups = new Map<string, Score[]>();
  (q.data ?? []).forEach((s) => groups.set(s.semester, [...(groups.get(s.semester) ?? []), s]));
  const semesters = Array.from(groups.keys()).sort().reverse();
  const all = q.data ?? [];

  return (
    <div className={p.page}>
      <div><Button size="sm" kind="accent" onClick={() => nav(-1)}>← 返回</Button></div>
      <PageHead
        title={studentName ? `${studentName}的成绩` : `学生 #${id} 的成绩`}
        sub="录入和修正学生成绩。学生在学生端能看到同样的数据。"
        actions={<Button kind="accent" onClick={() => setEditing("new")}>录入成绩</Button>}
      />

      {q.isPending && <Skeleton h={200} />}
      {q.isError && <BoardState code="加载失败" title={errMsg(q.error, "成绩暂时取不到")} />}
      {q.data && all.length === 0 && <BoardState code="暂无" title="这位学生还没有成绩记录" />}

      {all.length > 0 && (
        <div className={p.stats}>
          <div className={p.stat}><small>总加权平均</small><b style={{ fontSize: 24 }}>{weighted(all).toFixed(1)}</b></div>
          <div className={p.stat}><small>总学分</small><b style={{ fontSize: 24 }}>{all.reduce((a, r) => a + (r.credit ?? 0), 0)}</b></div>
          <div className={p.stat}><small>课程数</small><b style={{ fontSize: 24 }}>{all.length}</b></div>
          <div className={p.stat}><small>不及格</small><b style={{ fontSize: 24, color: all.some((r) => r.score < 60) ? "var(--red)" : undefined }}>{all.filter((r) => r.score < 60).length}</b></div>
        </div>
      )}

      {semesters.map((sem) => {
        const rows = groups.get(sem)!;
        return (
          <Card key={sem} title={semesterName(sem)} extra={<span className={p.small}>加权平均 {weighted(rows).toFixed(1)}</span>}>
            <div className={css.semester}>
              {rows.map((r) => (
                <div key={r.id} className={p.spread} style={{ padding: "8px 0", borderTop: "1px solid var(--rule)" }}>
                  <span style={{ flex: 1, minWidth: 0 }}>
                    <b>{r.course_name}</b>
                    <span className={p.small}> · {r.credit != null ? `${r.credit} 学分` : "未记学分"} · 录入人 {name(r.recorded_by)}</span>
                    <span className={css.scoreBar} data-low={r.score < 60 || undefined} style={{ display: "block", marginTop: 6, maxWidth: 360 }}>
                      <i style={{ width: `${Math.min(100, r.score)}%` }} />
                    </span>
                  </span>
                  <b style={{ fontSize: 20, color: r.score < 60 ? "var(--red)" : "var(--navy)", minWidth: "3em", textAlign: "right" }}>{r.score}</b>
                  <Button size="sm" onClick={() => setEditing(r)}>修改</Button>
                </div>
              ))}
            </div>
          </Card>
        );
      })}

      <ScoreForm
        studentId={id!}
        score={editing}
        onClose={() => setEditing(null)}
        onSaved={() => {
          setEditing(null);
          qc.invalidateQueries({ queryKey: ["scores", id] });
        }}
      />
    </div>
  );
}

function ScoreForm({ studentId, score, onClose, onSaved }: { studentId: string; score: Score | "new" | null; onClose: () => void; onSaved: () => void }) {
  const isNew = score === "new";
  const init = score && score !== "new" ? score : null;
  const [f, setF] = useState({ course_name: "", score: "", credit: "", semester: currentSemester() });
  const [loadedFor, setLoadedFor] = useState<number | "new" | null>(null);
  const key = score === "new" ? "new" : score?.id ?? null;
  if (key !== loadedFor) {
    setLoadedFor(key);
    setF(init
      ? { course_name: init.course_name, score: String(init.score), credit: init.credit != null ? String(init.credit) : "", semester: init.semester }
      : { course_name: "", score: "", credit: "", semester: currentSemester() });
  }

  const m = useMutation({
    mutationFn: async () => {
      const credit = f.credit === "" ? undefined : Number(f.credit);
      if (isNew) {
        return (await request<Score>("createStudentScore", {
          path: { student_id: studentId },
          data: { course_name: f.course_name.trim(), score: Number(f.score), semester: f.semester.trim(), credit },
        })).data;
      }
      return (await request<Score>("updateStudentScore", { path: { score_id: init!.id }, data: { score: Number(f.score), credit } })).data;
    },
    onSuccess: () => {
      toast(isNew ? "成绩已录入" : "成绩已修改");
      onSaved();
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  const n = Number(f.score);
  const valid = f.score !== "" && n >= 0 && n <= 150 && (!isNew || (f.course_name.trim() && /^\d{4}-\d{4}-[12]$/.test(f.semester)));

  return (
    <Modal
      open={!!score}
      onClose={onClose}
      title={isNew ? "录入成绩" : `修改成绩 · ${init?.course_name ?? ""}`}
      footer={
        <>
          <Button onClick={onClose}>取消</Button>
          <Button kind="primary" disabled={!valid || m.isPending} onClick={() => m.mutate()}>{m.isPending ? "保存中…" : "保存"}</Button>
        </>
      }
    >
      <FormGrid>
        {isNew && (
          <>
            <Field label="课程名称 *" span={2}><input className={inputCls} value={f.course_name} onChange={(e) => setF({ ...f, course_name: e.target.value })} /></Field>
            <Field label="学期 *" hint={`格式如 ${currentSemester()}，即${semesterName(currentSemester())}`} span={2}>
              <input className={inputCls} value={f.semester} onChange={(e) => setF({ ...f, semester: e.target.value })} />
            </Field>
          </>
        )}
        <Field label="成绩 *" hint="0–150"><input className={inputCls} type="number" min={0} max={150} step="0.5" value={f.score} onChange={(e) => setF({ ...f, score: e.target.value })} /></Field>
        <Field label="学分"><input className={inputCls} type="number" min={0} max={20} step="0.5" value={f.credit} onChange={(e) => setF({ ...f, credit: e.target.value })} /></Field>
      </FormGrid>
    </Modal>
  );
}
