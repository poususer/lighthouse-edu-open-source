import { useQuery } from "@tanstack/react-query";
import { Link, useOutletContext } from "react-router-dom";
import { request } from "../../shared/api-client";
import type { Me } from "../../shared/auth";
import { dayjs, daysUntil } from "../../shared/format";
import type { Page, S } from "../../shared/types";
import { barcode } from "../../shared/ui/barcode";
import { SplitFlap } from "../../shared/ui/split-flap";
import { BoardState, Skeleton } from "../../shared/ui/state";
import { Stamp } from "../../shared/ui/stamp";
import t from "../../shared/ui/ticket.module.css";
import css from "./student.module.css";

type Progress = S["ApplicationProgress"];
type Deadline = S["Deadline"];

const STAGES: { key: Progress["stage"]; zh: string }[] = [
  { key: "document_prep", zh: "材料准备" },
  { key: "submitted", zh: "已递交" },
  { key: "under_review", zh: "审核中" },
  { key: "offer_received", zh: "获得录取" },
  { key: "visa_processing", zh: "签证办理" },
  { key: "enrolled", zh: "已入学" },
];
const stageIndex = (s: Progress["stage"]) => STAGES.findIndex((x) => x.key === s);

const DL_TYPE: Record<Deadline["deadline_type"], string> = { paper: "论文", exam: "考试", application: "申请", visa: "签证", other: "事项" };

/** 主申请：还没入学、且截止最近的那一条。 */
function primary(list: Progress[]) {
  const open = list.filter((p) => p.stage !== "enrolled");
  const pool = open.length ? open : list;
  return [...pool].sort((a, b) => (a.deadline ? +new Date(a.deadline) : Infinity) - (b.deadline ? +new Date(b.deadline) : Infinity))[0];
}

export function Component() {
  const me = useOutletContext<Me>();
  const info = useQuery({ queryKey: ["student", "me"], queryFn: async () => (await request<S["StudentInfo"]>("getMyStudentInfo")).data });
  const progress = useQuery({ queryKey: ["student", "progress"], queryFn: async () => (await request<Progress[]>("listMyProgress")).data });
  const deadlines = useQuery({ queryKey: ["student", "deadlines"], queryFn: async () => (await request<Deadline[]>("listMyDeadlines")).data });
  const notes = useQuery({
    queryKey: ["notifications", "latest"],
    queryFn: async () => (await request<Page<S["Notification"]>>("listNotifications", { params: { page_size: 4 } })).data.items,
  });

  const main = progress.data && progress.data.length ? primary(progress.data) : undefined;
  const others = progress.data?.filter((p) => p !== main) ?? [];
  const upcoming = (deadlines.data ?? [])
    .filter((d) => d.status === "pending" || d.status === "reminded")
    .sort((a, b) => +new Date(a.deadline) - +new Date(b.deadline));
  const next = upcoming[0];
  const nextDays = next ? daysUntil(next.deadline) : null;
  const idx = main ? stageIndex(main.stage) : -1;
  const s = info.data;

  return (
    <div className={css.home}>
      <p className={css.hello}>
        {me.real_name}，这是你的留学进度。
      </p>

      {(info.isPending || progress.isPending) && <div className={`${t.ticket} ${css.pass}`}><Skeleton h={260} /></div>}
      {info.isError && <BoardState code="加载失败" title="学籍信息暂时取不到" hint="请稍后刷新，或联系班主任。" />}

      {s && progress.data && (
        <article className={`${t.ticket} ${css.pass}`}>
          <div className={css.band}>
            <span>学生卡</span>
            <span>学号 {s.student_no ?? s.id}</span>
          </div>

          <div className={css.passBody}>
            <div className={css.passMain}>
              <div className={css.route}>
                <div>
                  <span className={t.label}>出发</span>
                  <b>广州</b>
                </div>
                <div className={css.routeLine} aria-hidden><span>✈</span></div>
                <div>
                  <span className={t.label}>前往</span>
                  <b>{s.abroad_country ?? "待定"}</b>
                </div>
              </div>

              <div className={css.meta}>
                <div><span className={t.label}>姓名</span><span className={t.value}>{me.real_name}</span></div>
                <div><span className={t.label}>院校</span><span className={t.value}>{s.school ?? "—"}</span></div>
                <div><span className={t.label}>专业</span><span className={t.value}>{s.major ?? "—"}</span></div>
                <div><span className={t.label}>年级</span><span className={t.value}>{s.grade ?? "—"}</span></div>
              </div>

              {main ? (
                <div className={css.flight}>
                  <div className={css.flightHead}>
                    <span className={t.label}>当前申请</span>
                    <b>{main.target_school}</b>
                    {main.target_major && <small>{main.target_major}</small>}
                  </div>
                  <ol className={css.stages} style={{ ["--at" as string]: idx / (STAGES.length - 1) }}>
                    {STAGES.map((st, i) => (
                      <li key={st.key} data-state={i < idx ? "past" : i === idx ? "now" : "next"}>
                        <small>{st.zh}</small>
                      </li>
                    ))}
                    <span className={css.plane} aria-hidden>✈</span>
                  </ol>
                  {main.progress_detail && <p className={css.detail}>{main.progress_detail}</p>}
                </div>
              ) : (
                <BoardState code="暂无" title="还没有在办的申请" hint="顾问为你建立申请后会显示在这里。" />
              )}
            </div>

            <div className={css.stub}>
              <span className={t.label}>最近的截止节点</span>
              {next ? (
                <>
                  <div className={css.countdown}>
                    <span>还有</span>
                    <SplitFlap text={String(Math.max(0, nextDays!))} length={String(Math.max(0, nextDays!)).length} size="lg" tone={nextDays! <= 7 ? "accent" : "light"} />
                    <span>天</span>
                  </div>
                  <b className={css.nextTitle}>{next.title}</b>
                  <small>{DL_TYPE[next.deadline_type]} · {dayjs(next.deadline).format("M月D日 HH:mm")}</small>
                </>
              ) : (
                <b className={css.nextTitle}>近期没有截止节点</b>
              )}
              {main?.next_action && (
                <div className={css.action}>
                  <span className={t.label}>下一步</span>
                  <span>{main.next_action}</span>
                  {main.handler_name && <small>顾问 {main.handler_name}</small>}
                </div>
              )}
              <div className={t.barcode} style={{ ["--bars" as string]: barcode(s.id) }} />
            </div>
          </div>
          <span className={t.perfV} />

          {main && idx >= stageIndex("offer_received") && (
            <Stamp
              className={css.passStamp}
              label={main.stage === "enrolled" ? "已入学" : "已录取"}
              tone={main.stage === "enrolled" ? "blue" : "red"}
              size="lg"
              animate
            />
          )}
        </article>
      )}

      <div className={css.cols}>
        <section className={css.card}>
          <header>
            <h2>接下来的节点</h2>
            <Link to="/student/deadlines">全部 →</Link>
          </header>
          {deadlines.isPending && <Skeleton h={80} />}
          {deadlines.data && upcoming.length === 0 && <BoardState code="暂无" title="近期没有截止节点" />}
          <ol className={css.timeline}>
            {upcoming.slice(0, 4).map((d) => {
              const n = daysUntil(d.deadline);
              return (
                <li key={d.id} data-soon={n <= 7 || undefined}>
                  <span className={css.tlDay}>{n === 0 ? "今天" : `${n} 天`}</span>
                  <span>
                    <b>{d.title}</b>
                    <small>{DL_TYPE[d.deadline_type]} · {dayjs(d.deadline).format("MM月DD日 HH:mm")}{d.status === "reminded" ? " · 已提醒" : ""}</small>
                  </span>
                </li>
              );
            })}
          </ol>
        </section>

        <section className={css.card}>
          <header>
            <h2>其他申请</h2>
            <Link to="/student/progress">全部 →</Link>
          </header>
          {progress.data && others.length === 0 && <BoardState title="只有一条在办申请" />}
          <ul className={css.others}>
            {others.map((p) => (
              <li key={p.id}>
                <span className={css.stageChip}>{STAGES[stageIndex(p.stage)]?.zh}</span>
                <span>
                  <b>{p.target_school}</b>
                  <small>{p.target_major}</small>
                </span>
              </li>
            ))}
          </ul>
        </section>

        <section className={css.card}>
          <header>
            <h2>通知</h2>
          </header>
          {notes.isPending && <Skeleton h={60} />}
          {notes.data?.length === 0 && <BoardState title="暂无通知" />}
          <ul className={css.notes}>
            {notes.data?.map((n) => (
              <li key={n.id} data-unread={!n.read_time || undefined}>
                <b>{n.title}</b>
                <p>{n.content}</p>
                {n.create_time && <small>{dayjs(n.create_time).format("M月D日 HH:mm")}</small>}
              </li>
            ))}
          </ul>
        </section>
      </div>
    </div>
  );
}
