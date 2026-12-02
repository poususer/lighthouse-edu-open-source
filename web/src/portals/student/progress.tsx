import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { request } from "../../shared/api-client";
import { dayjs, daysUntil } from "../../shared/format";
import { STAGES, stageIndex } from "../../shared/labels";
import type { S } from "../../shared/types";
import { Button, Chip, errMsg, PageHead, toast } from "../../shared/ui/kit";
import { BoardState, Skeleton } from "../../shared/ui/state";
import { Stamp } from "../../shared/ui/stamp";
import t from "../../shared/ui/ticket.module.css";
import css from "./student.module.css";
import pg from "./pages.module.css";

type Progress = S["ApplicationProgress"];

/** 在办的排前面，按截止日期从近到远；已入学的放最后。 */
const order = (list: Progress[]) =>
  [...list].sort((a, b) => {
    const done = Number(a.stage === "enrolled") - Number(b.stage === "enrolled");
    if (done) return done;
    return (a.deadline ? +new Date(a.deadline) : Infinity) - (b.deadline ? +new Date(b.deadline) : Infinity);
  });

const left = (date: string) => {
  const n = daysUntil(date);
  return n > 0 ? `还有 ${n} 天` : n === 0 ? "今天截止" : `已过 ${-n} 天`;
};

export function Component() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["student", "progress"], queryFn: async () => (await request<Progress[]>("listMyProgress")).data });
  const ack = useMutation({
    mutationFn: async (id: number) =>
      (await request<Progress>("acknowledgeMyProgress", { path: { progress_id: id } })).data,
    onSuccess: () => {
      toast("已记录知悉");
      qc.invalidateQueries({ queryKey: ["student", "progress"] });
      qc.invalidateQueries({ queryKey: ["student", "today"] });
    },
    onError: (e) => toast(errMsg(e), "err"),
  });
  const list = q.data ? order(q.data) : [];

  return (
    <div className={pg.page}>
      <PageHead title="申请进度" sub="每一条申请走到了哪一步、接下来要做什么。进度由负责顾问更新。" />

      {q.isPending && <div className={`${t.ticket} ${pg.app}`}><Skeleton h={220} /></div>}
      {q.isError && <BoardState code="加载失败" title={errMsg(q.error, "申请进度暂时取不到")} hint="请稍后刷新重试。" />}
      {q.data && list.length === 0 && <BoardState code="暂无" title="还没有申请记录" hint="顾问为你建立申请后会显示在这里。" />}

      {list.map((a, i) => {
        const idx = stageIndex(a.stage);
        const n = a.deadline ? daysUntil(a.deadline) : null;
        return (
          <article key={a.id} className={`${t.ticket} ${pg.app}`}>
            <div className={css.band}>
              <span>申请 {i + 1} / {list.length}</span>
              <span>{STAGES[idx]?.zh}</span>
            </div>
            <div className={pg.appBody}>
              <div className={pg.appMain}>
                <div>
                  <span className={t.label}>目标院校</span>
                  <b className={pg.school}>{a.target_school}</b>
                  {a.target_major && <span className={pg.major}>{a.target_major}</span>}
                </div>
                <ol className={css.stages} style={{ ["--at" as string]: idx / (STAGES.length - 1) }}>
                  {STAGES.map((st, k) => (
                    <li key={st.key} data-state={k < idx ? "past" : k === idx ? "now" : "next"}>
                      <small>{st.zh}</small>
                    </li>
                  ))}
                  <span className={css.plane} aria-hidden>✈</span>
                </ol>
                <div>
                  <span className={t.label}>进度说明</span>
                  <p className={pg.detail}>{a.progress_detail || "顾问还没有填写进度说明。"}</p>
                </div>
              </div>

              <div className={pg.appStub}>
                <div>
                  <span className={t.label}>截止日期</span>
                  {a.deadline ? (
                    <>
                      <b className={pg.date}>{dayjs(a.deadline).format("YYYY年M月D日")}</b>
                      {a.stage !== "enrolled" && <span className={pg.left} data-soon={(n! >= 0 && n! <= 7) || undefined} data-late={n! < 0 || undefined}>{left(a.deadline)}</span>}
                    </>
                  ) : (
                    <b className={pg.date}>未设定</b>
                  )}
                </div>
                <div>
                  <span className={t.label}>下一步</span>
                  <span className={t.value}>{a.next_action || "暂无"}</span>
                </div>
                <div>
                  <span className={t.label}>负责顾问</span>
                  <span className={t.value}>{a.handler_name || "待分配"}</span>
                </div>
                <div>
                  <span className={t.label}>知悉</span>
                  {a.acknowledged ? (
                    <span className={t.value}>
                      <Chip tone="green">已知悉</Chip>
                      {a.ack_time ? ` ${dayjs(a.ack_time).format("M月D日 HH:mm")}` : ""}
                    </span>
                  ) : (
                    <Button kind="primary" size="sm" disabled={ack.isPending}
                            onClick={() => ack.mutate(a.id)}>
                      已知悉
                    </Button>
                  )}
                </div>
              </div>
            </div>
            <span className={`${t.perfV} ${pg.perf}`} />

            {idx >= stageIndex("offer_received") && (
              <Stamp
                className={pg.appStamp}
                label={a.stage === "enrolled" ? "已入学" : "已录取"}
                tone={a.stage === "enrolled" ? "blue" : "red"}
                size="md"
              />
            )}
          </article>
        );
      })}
    </div>
  );
}
