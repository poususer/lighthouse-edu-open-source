import * as Dialog from "@radix-ui/react-dialog";
import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { request } from "../../shared/api-client";
import { dayjs, hhmm, money } from "../../shared/format";
import type { Page, S } from "../../shared/types";
import { barcode } from "../../shared/ui/barcode";
import { BoardState, Skeleton } from "../../shared/ui/state";
import t from "../../shared/ui/ticket.module.css";
import { canJoin, EVENT_STATUS, EventMeta, useEvents } from "./events";
import { RegisterForm } from "./register-form";
import css from "./site.module.css";

type Course = S["Course"];

/** 由课程标签推出目的地，用于登机牌上的「前往」和配色。 */
export function dest(c: Course) {
  const tags = [...(c.tags ?? []), c.category ?? ""].join(" ");
  if (tags.includes("新加坡")) return { city: "新加坡", key: "新加坡", tone: "orange" };
  if (tags.includes("德国")) return { city: "德国", key: "德国", tone: "navy" };
  if (tags.includes("研学")) return { city: "海外研学", key: "研学", tone: "sky" };
  return { city: "全球院校", key: "留学", tone: "sky" };
}

export function Courses({ line, onLine }: { line: string | null; onLine: (v: string | null) => void }) {
  const q = useQuery({
    queryKey: ["courses", "public"],
    queryFn: async () => (await request<Page<Course>>("listCourses", { params: { status: 1, page_size: 50 } })).data,
  });
  const [open, setOpen] = useState<Course | null>(null);

  const lines = useMemo(() => Array.from(new Set((q.data?.items ?? []).map((c) => dest(c).city))), [q.data]);
  const items = (q.data?.items ?? []).filter((c) => !line || dest(c).city === line);

  return (
    <section id="courses" className={css.section}>
      <div className={css.sectionHead}>
        <span className={css.num}>02</span>
        <h2>课程与项目</h2>
        <p>从广州出发，去往你选定的学历和职业。点开任意一张，查看详情或预约说明会。</p>
      </div>

      <div className={css.chips} role="tablist" aria-label="按方向筛选">
        <button role="tab" aria-selected={!line} onClick={() => onLine(null)}>全部</button>
        {lines.map((l) => (
          <button key={l} role="tab" aria-selected={line === l} onClick={() => onLine(l)}>{l}</button>
        ))}
        {q.data && <span className={css.count}>共 {items.length} 个项目</span>}
      </div>

      {q.isPending && (
        <div className={css.grid}>
          {[0, 1].map((i) => <div key={i} className={`${t.ticket} ${css.pass}`}><Skeleton h={220} /></div>)}
        </div>
      )}
      {q.isError && <div className={css.pad}><BoardState code="加载失败" title="课程信息暂时取不到" hint="请稍后刷新重试。" /></div>}
      {q.data && items.length === 0 && <div className={css.pad}><BoardState code="暂无" title="这个方向暂时没有在招项目" /></div>}

      {items.length > 0 && (
        <div className={css.grid}>
          {items.map((c, i) => {
            const d = dest(c);
            const fare = money(c.price);
            return (
              <button
                key={c.id}
                className={`${t.ticket} ${css.pass}`}
                data-tone={d.tone}
                style={{ animationDelay: `${(i % 6) * 60}ms` }}
                onClick={() => setOpen(c)}
                aria-label={`查看 ${c.project_name} 详情`}
              >
                <span className={css.passBand}>
                  <span>{c.category}</span>
                  <span className={css.passDur}>学制 {c.duration || "—"}</span>
                </span>
                <span className={css.passBody}>
                  <span className={css.passMain}>
                    <span className={css.route}>
                      <span><small>出发</small><b>广州</b></span>
                      <span className={css.plane} aria-hidden>✈</span>
                      <span><small>前往</small><b>{d.city}</b></span>
                    </span>
                    <span className={css.passTitle}>{c.project_name}</span>
                    <span className={css.passDesc}>{c.description}</span>
                    <span className={css.passMeta}>
                      <span className={t.label}>适合人群</span>
                      <span className={css.stubVal}>{c.target_audience || "—"}</span>
                    </span>
                  </span>
                  <span className={css.passStub}>
                    <span className={t.label}>参考费用</span>
                    <span className={css.fare}>{fare ?? "咨询报价"}</span>
                    <span className={css.tags}>
                      {(c.tags ?? []).slice(0, 3).map((tag) => <span key={tag}>{tag}</span>)}
                    </span>
                    <span className={t.barcode} style={{ ["--bars" as string]: barcode(c.id) }} />
                    <span className={css.more}>查看详情 <span aria-hidden>→</span></span>
                  </span>
                </span>
                <span className={t.perfV} />
              </button>
            );
          })}
        </div>
      )}

      <CourseDialog course={open} onClose={() => setOpen(null)} />
    </section>
  );
}

function CourseDialog({ course, onClose }: { course: Course | null; onClose: () => void }) {
  const detail = useQuery({
    queryKey: ["course", course?.id],
    enabled: !!course,
    initialData: course ?? undefined,
    queryFn: async () => (await request<Course>("getCourse", { path: { course_id: course!.id } })).data,
  });
  const events = useEvents();
  const [pick, setPick] = useState<S["Event"] | null>(null);
  const c = detail.data;
  const d = c ? dest(c) : null;

  // 相关说明会：活动名称或介绍里提到同一方向的；没有就列出全部可报名活动。
  const joinable = (events.data ?? []).filter(canJoin).sort((a, b) => +new Date(a.start_time) - +new Date(b.start_time));
  const related = d ? joinable.filter((e) => `${e.event_name}${e.description ?? ""}`.includes(d.key)) : [];
  const list = related.length ? related : joinable;

  const close = () => {
    onClose();
    setTimeout(() => setPick(null), 200);
  };

  return (
    <Dialog.Root open={!!course} onOpenChange={(o) => !o && close()}>
      <Dialog.Portal>
        <Dialog.Overlay className={css.overlay} />
        <Dialog.Content className={`${t.ticket} ${css.dialog} ${css.dialogWide}`} aria-describedby={undefined}>
          {c && d && (
            <>
              <div className={css.dialogBand} data-tone={d.tone}>
                <span>{c.category}</span>
                <Dialog.Close className={css.close} aria-label="关闭">×</Dialog.Close>
              </div>
              <div className={css.courseBody}>
                <div className={css.courseInfo}>
                  <div className={css.route} data-size="lg">
                    <span><small>出发</small><b>广州</b></span>
                    <span className={css.plane} aria-hidden>✈</span>
                    <span><small>前往</small><b>{d.city}</b></span>
                  </div>
                  <Dialog.Title className={css.dialogTitle}>{c.project_name}</Dialog.Title>
                  <p className={css.courseDesc}>{c.description}</p>
                  <dl className={css.courseFacts}>
                    <div><dt>适合人群</dt><dd>{c.target_audience || "—"}</dd></div>
                    <div><dt>学制</dt><dd>{c.duration || "—"}</dd></div>
                    <div><dt>参考费用</dt><dd>{money(c.price) ?? "咨询报价"}</dd></div>
                  </dl>
                  {!!c.tags?.length && (
                    <div className={css.tags}>{c.tags.map((tag) => <span key={tag}>{tag}</span>)}</div>
                  )}
                  <div className={t.barcode} style={{ ["--bars" as string]: barcode(c.id) }} />
                </div>

                <div className={css.courseSide}>
                  {pick ? (
                    <>
                      <button className={css.backLink} onClick={() => setPick(null)}>← 换一场</button>
                      <h3 className={css.sideTitle}>{pick.event_name}</h3>
                      <EventMeta e={pick} />
                      <RegisterForm key={pick.id} event={pick} onClose={close} />
                    </>
                  ) : (
                    <>
                      <h3 className={css.sideTitle}>预约说明会</h3>
                      <p className={css.sideHint}>
                        {related.length ? "下面这些活动会详细介绍这个项目，选一场报名，顾问会联系你。" : "这个项目近期没有专场，下面是近期可以报名的活动。"}
                      </p>
                      {events.isPending && <Skeleton h={60} />}
                      {events.data && list.length === 0 && <BoardState code="暂无" title="近期没有可报名的活动" hint="新活动发布后会出现在官网的近期活动里。" />}
                      <ul className={css.pickList}>
                        {list.slice(0, 4).map((e) => (
                          <li key={e.id}>
                            <button onClick={() => setPick(e)}>
                              <span className={css.pickDate}>
                                <b>{dayjs(e.start_time).format("D")}</b>
                                <small>{dayjs(e.start_time).format("M月")}</small>
                              </span>
                              <span className={css.pickName}>
                                <b>{e.event_name}</b>
                                <small>{hhmm(e.start_time)} · {e.location || "—"}</small>
                              </span>
                              <span className={css.eStatus} data-status={e.status}>{EVENT_STATUS[e.status]}</span>
                            </button>
                          </li>
                        ))}
                      </ul>
                    </>
                  )}
                </div>
              </div>
            </>
          )}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
