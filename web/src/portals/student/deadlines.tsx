import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { request } from "../../shared/api-client";
import { dayjs, daysUntil } from "../../shared/format";
import { DEADLINE_STATUS, DEADLINE_TYPE } from "../../shared/labels";
import type { S } from "../../shared/types";
import { Chip, errMsg, PageHead, Segmented, Toolbar } from "../../shared/ui/kit";
import { BoardState, Skeleton } from "../../shared/ui/state";
import pg from "./pages.module.css";

type Deadline = S["Deadline"];
type Filter = "open" | "done" | "missed" | "all";

const isOpen = (d: Deadline) => d.status === "pending" || d.status === "reminded";
const EMPTY: Record<Filter, string> = { open: "没有待完成的节点", done: "还没有已完成的节点", missed: "没有错过的节点", all: "还没有任何节点" };

/** 未完成的按时间从近到远排在前；已完成/已错过的按时间倒序排在后。 */
const order = (xs: Deadline[]) => {
  const open = xs.filter(isOpen).sort((a, b) => +new Date(a.deadline) - +new Date(b.deadline));
  const closed = xs.filter((d) => !isOpen(d)).sort((a, b) => +new Date(b.deadline) - +new Date(a.deadline));
  return [...open, ...closed];
};

const remain = (n: number) => (n > 0 ? `还有 ${n} 天` : n === 0 ? "今天截止" : `已过期 ${-n} 天`);

export function Component() {
  const [filter, setFilter] = useState<Filter>("open");
  // 一次取全部，前端分组；与首页共用缓存。
  const q = useQuery({ queryKey: ["student", "deadlines"], queryFn: async () => (await request<Deadline[]>("listMyDeadlines")).data });
  const all = q.data ?? [];
  const count = (f: Filter) => all.filter((d) => (f === "open" ? isOpen(d) : f === "all" ? true : d.status === f)).length;
  const list = order(all.filter((d) => (filter === "open" ? isOpen(d) : filter === "all" ? true : d.status === filter)));
  const soon = all.filter((d) => isOpen(d) && daysUntil(d.deadline) >= 0 && daysUntil(d.deadline) <= 7).length;

  return (
    <div className={pg.page}>
      <PageHead
        title="学业节点"
        sub={q.data ? (soon ? <>未来 7 天内有 <b className={pg.em}>{soon}</b> 个节点到期，请留意。</> : "未来 7 天内没有到期的节点。") : "论文、考试、申请、签证等关键截止时间。"}
      />
      <Toolbar>
        <Segmented<Filter>
          value={filter}
          onChange={setFilter}
          options={[
            { value: "open", label: "待完成", count: q.data ? count("open") : undefined },
            { value: "done", label: "已完成" },
            { value: "missed", label: "已错过" },
            { value: "all", label: "全部" },
          ]}
        />
      </Toolbar>

      {q.isPending && <Skeleton h={160} />}
      {q.isError && <BoardState code="加载失败" title={errMsg(q.error, "节点暂时取不到")} hint="请稍后刷新重试。" />}
      {q.data && list.length === 0 && <BoardState code="暂无" title={EMPTY[filter]} />}

      {list.length > 0 && (
        <ol className={pg.line}>
          {list.map((d) => {
            const n = daysUntil(d.deadline);
            const open = isOpen(d);
            const at = dayjs(d.deadline);
            return (
              <li key={d.id} data-soon={(open && n >= 0 && n <= 7) || undefined} data-closed={!open || undefined} data-late={(open && n < 0) || undefined}>
                <time className={pg.when} dateTime={d.deadline}>
                  <small>{at.format("M月")}</small>
                  <b>{at.format("D")}</b>
                  <small>{at.format("ddd")}</small>
                </time>
                <div className={pg.dl}>
                  <div className={pg.dlHead}>
                    <b>{d.title}</b>
                    {open ? <span className={pg.remain}>{remain(n)}</span> : <Chip tone={DEADLINE_STATUS[d.status].tone}>{DEADLINE_STATUS[d.status].zh}</Chip>}
                  </div>
                  {d.description && <p>{d.description}</p>}
                  <div className={pg.dlMeta}>
                    <Chip tone={(d.source ?? "personal") === "general" ? "neutral" : "navy"}>
                      {(d.source ?? "personal") === "general" ? "通用 DDL" : "个人节点"}
                    </Chip>
                    <Chip>{DEADLINE_TYPE[d.deadline_type]}</Chip>
                    <span>{at.format("YYYY年M月D日 HH:mm")} 截止</span>
                    {d.status === "reminded" && <Chip tone="orange">已提醒</Chip>}
                  </div>
                </div>
              </li>
            );
          })}
        </ol>
      )}
    </div>
  );
}
