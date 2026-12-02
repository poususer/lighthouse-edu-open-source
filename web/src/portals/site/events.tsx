import * as Dialog from "@radix-ui/react-dialog";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { request } from "../../shared/api-client";
import { dayjs, hhmm } from "../../shared/format";
import type { Page, S } from "../../shared/types";
import { BoardState, Skeleton } from "../../shared/ui/state";
import t from "../../shared/ui/ticket.module.css";
import { RegisterForm } from "./register-form";
import css from "./site.module.css";

type Event = S["Event"];

export const EVENT_STATUS: Record<Event["status"], string> = {
  ongoing: "进行中",
  upcoming: "即将开始",
  ended: "已结束",
  cancelled: "已取消",
};
export const EVENT_TYPE: Record<Event["event_type"], string> = { online: "线上", offline: "线下", hybrid: "线上 + 线下" };

export const seatsLeft = (e: Event) =>
  e.max_participants ? Math.max(0, e.max_participants - (e.current_participants ?? 0)) : null;
export const canJoin = (e: Event) => (e.status === "upcoming" || e.status === "ongoing") && seatsLeft(e) !== 0;

export function useEvents() {
  return useQuery({
    queryKey: ["events", "public"],
    queryFn: async () => (await request<Page<Event>>("listEvents", { params: { page_size: 50 } })).data.items,
  });
}

/** 进行中 → 即将开始（按时间正序）→ 最近结束的两场；已取消的不在官网展示。 */
function arrange(all: Event[]) {
  const by = (s: Event["status"]) => all.filter((e) => e.status === s);
  const at = (e: Event) => +new Date(e.start_time);
  return [
    ...by("ongoing"),
    ...by("upcoming").sort((a, b) => at(a) - at(b)),
    ...by("ended").sort((a, b) => at(b) - at(a)).slice(0, 2),
  ];
}

export function Events() {
  const q = useEvents();
  const [open, setOpen] = useState<Event | null>(null);
  const items = arrange(q.data ?? []);

  return (
    <section id="events" className={css.eventsSec}>
      <div className={css.sectionHead}>
        <span className={css.num}>03</span>
        <h2>近期活动</h2>
        <p>说明会、分享会、公开课。点击任意一场，直接报名。</p>
      </div>

      <div className={css.eBoard} role="table" aria-label="近期活动">
        <div className={css.eHead} role="row">
          <span>日期</span>
          <span className={css.hideSm}>时间</span>
          <span>活动</span>
          <span className={css.hideSm}>形式</span>
          <span className={css.hideMd}>地点</span>
          <span className={css.hideSm}>剩余名额</span>
          <span>状态</span>
        </div>

        {q.isPending && [0, 1, 2].map((i) => <div key={i} className={css.eRow}><Skeleton h={24} /></div>)}
        {q.isError && <BoardState code="加载失败" title="活动信息暂时取不到" hint="请稍后刷新重试。" />}
        {q.data && items.length === 0 && <BoardState code="暂无" title="近期没有安排活动" hint="新活动发布后会出现在这里。" />}

        {items.map((e, i) => {
          const left = seatsLeft(e);
          const ok = canJoin(e);
          return (
            <button
              key={e.id}
              role="row"
              className={css.eRow}
              data-status={e.status}
              disabled={!ok}
              onClick={() => setOpen(e)}
              aria-label={`${e.event_name}，${EVENT_STATUS[e.status]}${ok ? "，点击报名" : ""}`}
            >
              <span className={css.eDate} style={{ animationDelay: `${i * 70}ms` }}>
                <small>{dayjs(e.start_time).format("M月")}</small>
                <b>{dayjs(e.start_time).format("D")}</b>
                <small>{dayjs(e.start_time).format("ddd")}</small>
              </span>
              <span className={css.hideSm + " " + css.eTime}>
                <b>{hhmm(e.start_time)}</b>
                {e.end_time && <small>至 {hhmm(e.end_time)}</small>}
              </span>
              <span className={css.eName}>
                <b>{e.event_name}</b>
                {e.description && <small>{e.description}</small>}
              </span>
              <span className={css.hideSm}>{EVENT_TYPE[e.event_type]}</span>
              <span className={css.hideMd + " " + css.eLoc}>{e.location || "—"}</span>
              <span className={css.hideSm + " " + css.eSeats}>{left == null ? "不限" : `${left} 个`}</span>
              <span className={css.eStatus} data-status={e.status}>{EVENT_STATUS[e.status]}</span>
            </button>
          );
        })}
      </div>

      <Dialog.Root open={!!open} onOpenChange={(o) => !o && setOpen(null)}>
        <Dialog.Portal>
          <Dialog.Overlay className={css.overlay} />
          <Dialog.Content className={`${t.ticket} ${css.dialog}`} aria-describedby={undefined}>
            {open && (
              <>
                <div className={css.dialogBand}>
                  <span>活动报名</span>
                  <Dialog.Close className={css.close} aria-label="关闭">×</Dialog.Close>
                </div>
                <div className={css.dialogBody}>
                  <Dialog.Title className={css.dialogTitle}>{open.event_name}</Dialog.Title>
                  <EventMeta e={open} />
                  <RegisterForm key={open.id} event={open} onClose={() => setOpen(null)} />
                </div>
              </>
            )}
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </section>
  );
}

export function EventMeta({ e }: { e: Event }) {
  return (
    <div className={css.eMeta}>
      <div><span className={t.label}>日期</span><span className={t.value}>{dayjs(e.start_time).format("M月D日 ddd")}</span></div>
      <div><span className={t.label}>时间</span><span className={t.value}>{hhmm(e.start_time)}{e.end_time ? `–${hhmm(e.end_time)}` : ""}</span></div>
      <div><span className={t.label}>形式</span><span className={t.value}>{EVENT_TYPE[e.event_type]}</span></div>
      <div><span className={t.label}>地点</span><span className={t.value}>{e.location || "—"}</span></div>
    </div>
  );
}
