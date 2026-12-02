import { useQuery } from "@tanstack/react-query";
import { request } from "../../shared/api-client";
import type { S } from "../../shared/types";
import { errMsg, PageHead } from "../../shared/ui/kit";
import { BoardState, Skeleton } from "../../shared/ui/state";
import pg from "./pages.module.css";

type Score = S["Score"];

const NTH = ["", "一", "二", "三", "四"];
/** 2025-2026-1 → 2025–2026 学年第一学期；格式不符时原样显示。 */
const semesterName = (s: string) => {
  const m = /^(\d{4})-(\d{4})-(\d)$/.exec(s);
  return m && NTH[+m[3]] ? `${m[1]}–${m[2]} 学年第${NTH[+m[3]]}学期` : s;
};

/** 按学分加权；没有学分的课程按 1 学分计。 */
const weighted = (xs: Score[]) => {
  const w = xs.reduce((n, x) => n + (x.credit ?? 1), 0);
  return w ? xs.reduce((n, x) => n + x.score * (x.credit ?? 1), 0) / w : null;
};
const credits = (xs: Score[]) => xs.reduce((n, x) => n + (x.credit ?? 0), 0);
const num = (v: number | null, d = 1) => (v == null ? "—" : Number.isInteger(v) ? String(v) : v.toFixed(d));

export function Component() {
  const q = useQuery({ queryKey: ["student", "scores"], queryFn: async () => (await request<S["ScoreList"]>("listMyScores")).data.items });
  const items = q.data ?? [];

  const groups = new Map<string, Score[]>();
  [...items].sort((a, b) => b.semester.localeCompare(a.semester) || a.course_name.localeCompare(b.course_name, "zh-CN"))
    .forEach((s) => groups.set(s.semester, [...(groups.get(s.semester) ?? []), s]));
  const anyNoCredit = items.some((s) => s.credit == null);

  return (
    <div className={pg.page}>
      <PageHead title="成绩" sub="各学期课程成绩，由学院或班主任录入。" />

      {q.isPending && <Skeleton h={180} />}
      {q.isError && <BoardState code="加载失败" title={errMsg(q.error, "成绩暂时取不到")} hint="请稍后刷新重试。" />}
      {q.data && items.length === 0 && <BoardState code="暂无" title="还没有成绩记录" hint="成绩录入后会按学期显示在这里。" />}

      {items.length > 0 && (
        <>
          <section className={pg.overview} aria-label="成绩概览">
            <div data-main>
              <small>总加权平均分</small>
              <b>{num(weighted(items), 2)}</b>
            </div>
            <div>
              <small>总学分</small>
              <b>{num(credits(items))}</b>
            </div>
            <div>
              <small>课程</small>
              <b>{items.length}<i>门</i></b>
            </div>
            <div>
              <small>学期</small>
              <b>{groups.size}<i>个</i></b>
            </div>
          </section>

          {Array.from(groups, ([sem, xs]) => (
            <section key={sem} className={pg.term}>
              <header>
                <div>
                  <h2>{semesterName(sem)}</h2>
                  <small>{xs.length} 门课程 · {num(credits(xs))} 学分</small>
                </div>
                <div className={pg.termAvg}>
                  <small>加权平均</small>
                  <b>{num(weighted(xs), 2)}</b>
                </div>
              </header>
              <ul className={pg.courses}>
                {xs.map((s) => (
                  <li key={s.id}>
                    <span className={pg.course}>
                      <b>{s.course_name}</b>
                      <small>{s.credit != null ? `${num(s.credit)} 学分` : "未登记学分"}</small>
                    </span>
                    <span className={pg.bar} aria-hidden><span style={{ width: `${Math.min(100, Math.max(0, s.score))}%` }} /></span>
                    <span className={pg.score} data-fail={s.score < 60 || undefined}>{num(s.score)}</span>
                  </li>
                ))}
              </ul>
            </section>
          ))}

          {anyNoCredit && <p className={pg.foot}>未登记学分的课程按 1 学分计入加权平均。</p>}
        </>
      )}
    </div>
  );
}
