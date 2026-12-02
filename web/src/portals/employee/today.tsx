import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useOutletContext } from "react-router-dom";
import { request } from "../../shared/api-client";
import type { Me } from "../../shared/auth";
import { dayjs, hhmm, useClock } from "../../shared/format";
import type { Page, S } from "../../shared/types";
import { SplitFlap } from "../../shared/ui/split-flap";
import { BoardState, Skeleton } from "../../shared/ui/state";
import { Stamp } from "../../shared/ui/stamp";
import css from "./today.module.css";

type Todo = S["Todo"];
type Alert = S["PsychAlert"];
type Lead = S["Lead"];

const total = async (op: Parameters<typeof request>[0], params: Record<string, unknown>) =>
  (await request<Page<unknown>>(op, { params: { ...params, page_size: 1 } })).data.total;

const TODO_TYPE: Record<Todo["todo_type"], { label: string; to: string }> = {
  leave_approval: { label: "请假审批", to: "/employee/leave-requests" },
  complaint_follow: { label: "反馈跟进", to: "/employee/tickets" },
  report_remind: { label: "日报提醒", to: "/employee/daily-reports" },
  custom: { label: "事项", to: "/employee/todos" },
};
const PRIORITY: Record<NonNullable<Todo["priority"]>, { rank: number; zh: string }> = {
  urgent: { rank: 0, zh: "紧急" },
  high: { rank: 1, zh: "高" },
  medium: { rank: 2, zh: "中" },
  low: { rank: 3, zh: "低" },
};
const RISK = { high: "高危", medium: "中危", low: "低危" } as const;
const LEAD_STATUS: Record<Lead["status"], string> = { new: "新线索", contacting: "沟通中", qualified: "已研判", signed: "已签约", lost: "已流失" };
const SOURCE: Record<string, string> = { event: "活动报名", site: "官网咨询" };

function due(t: Todo, now: Date) {
  if (!t.due_time) return { text: "未设期限", tone: "none" };
  const mins = dayjs(t.due_time).diff(now, "minute");
  if (mins < 0) return { text: "已逾期", tone: "late" };
  if (mins < 180) return { text: "即将到期", tone: "soon" };
  return { text: "按期", tone: "ok" };
}

function greet(h: number) {
  if (h < 6) return "夜深了";
  if (h < 11) return "早上好";
  if (h < 14) return "中午好";
  if (h < 18) return "下午好";
  return "晚上好";
}

export function Component() {
  const me = useOutletContext<Me>();
  const now = useClock();
  const today = dayjs().format("YYYY-MM-DD");

  const counts = useQuery({
    queryKey: ["today", "counts"],
    refetchInterval: 60_000,
    queryFn: async () => {
      const [leave, newLeads, tPending, tProcessing, aPending, aFollowing] = await Promise.all([
        total("listLeaveRequests", { status: "pending" }),
        total("listLeads", { status: "new" }),
        total("listFeedbackTickets", { status: "pending" }),
        total("listFeedbackTickets", { status: "processing" }),
        total("listPsychAlerts", { status: "pending" }),
        total("listPsychAlerts", { status: "following" }),
      ]);
      return { leave, newLeads, tickets: tPending + tProcessing, alerts: aPending + aFollowing };
    },
  });
  const todos = useQuery({
    queryKey: ["todos", "open"],
    refetchInterval: 60_000,
    queryFn: async () => {
      const items = (await request<Page<Todo>>("listTodos", { params: { page_size: 100 } })).data.items;
      return items
        .filter((t) => t.status === "pending" || t.status === "in_progress")
        .sort((a, b) =>
          (a.due_time ? +new Date(a.due_time) : Infinity) - (b.due_time ? +new Date(b.due_time) : Infinity) ||
          PRIORITY[a.priority ?? "medium"].rank - PRIORITY[b.priority ?? "medium"].rank);
    },
  });
  const alerts = useQuery({
    queryKey: ["psych", "active"],
    queryFn: async () => {
      const items = (await request<Page<Alert>>("listPsychAlerts", { params: { page_size: 50 } })).data.items;
      const rank = { high: 0, medium: 1, low: 2 };
      return items.filter((a) => a.status === "pending" || a.status === "following").sort((a, b) => rank[a.risk_level] - rank[b.risk_level]);
    },
  });
  const leads = useQuery({
    queryKey: ["leads", "recent"],
    queryFn: async () => {
      const items = (await request<Page<Lead>>("listLeads", { params: { page_size: 50 } })).data.items;
      return items
        .filter((l) => l.status !== "signed" && l.status !== "lost")
        .sort((a, b) => +new Date(b.last_contact_time ?? b.create_time ?? 0) - +new Date(a.last_contact_time ?? a.create_time ?? 0))
        .slice(0, 5);
    },
  });
  const report = useQuery({
    queryKey: ["daily-reports", "mine", today],
    queryFn: async () =>
      (await request<Page<S["DailyReport"]>>("listDailyReports", { params: { employee_id: me.id, from: today, to: today, page_size: 1 } })).data.items[0] ?? null,
  });

  const c = counts.data;
  const high = alerts.data?.filter((a) => a.risk_level === "high").length ?? 0;
  const COUNTERS = [
    { k: "待办", v: todos.data?.length, to: "/employee/todos" },
    { k: "待审批请假", v: c?.leave, to: "/employee/leave-requests" },
    { k: "心理预警", v: c?.alerts, to: "/employee/psych-alerts", hot: high > 0 },
    { k: "新线索", v: c?.newLeads, to: "/employee/leads" },
    { k: "待处理反馈", v: c?.tickets, to: "/employee/tickets" },
  ];

  return (
    <div className={css.page}>
      <section className={css.head}>
        <div>
          <p className={css.date}>{dayjs(now).format("M月D日 dddd")}</p>
          <h1>{me.real_name}，{greet(now.getHours())}。</h1>
          <p className={css.sub}>
            {todos.data ? (todos.data.length ? `今天有 ${todos.data.length} 件事等你处理` : "今天的事都处理完了") : "正在汇总今天的事项…"}
            {high > 0 && <>，其中 <b className={css.hotText}>{high} 条高危心理预警</b>需要优先关注</>}。
          </p>
        </div>
        <div className={css.clock}>
          <SplitFlap text={hhmm(now)} size="xl" tone="navy" />
        </div>
      </section>

      <section className={css.counters} aria-label="今日概况">
        {COUNTERS.map((x, i) => (
          <Link key={x.k} to={x.to} className={css.counter} data-hot={x.hot || undefined}>
            <SplitFlap text={x.v == null ? " " : String(x.v)} size="xl" tone={x.hot ? "accent" : "light"} delay={i * 110} />
            <span className={css.counterK}>{x.k} <span aria-hidden>→</span></span>
          </Link>
        ))}
      </section>

      <div className={css.grid}>
        <section className={css.panel + " " + css.todosPanel}>
          <header className={css.panelHead}>
            <h2>今日待办</h2>
            <Link to="/employee/todos">全部 →</Link>
          </header>
          {todos.isPending && [0, 1, 2].map((i) => <div key={i} className={css.row}><Skeleton h={22} /></div>)}
          {todos.isError && <BoardState code="加载失败" title="待办暂时取不到" />}
          {todos.data?.length === 0 && <BoardState code="暂无" title="没有待办" hint="新的请假审批和心理预警会出现在这里。" />}
          {todos.data?.map((t) => <TodoRow key={t.id} t={t} now={now} />)}
          {!!todos.data?.length && <div className={css.todoEnd}>今日待办已全部显示</div>}
        </section>

        <div className={css.side}>
          <section className={css.panel}>
            <header className={css.panelHead}>
              <h2>心理预警</h2>
              <Link to="/employee/psych-alerts">全部 →</Link>
            </header>
            {alerts.isPending && <Skeleton h={64} />}
            {alerts.data?.length === 0 && <BoardState code="暂无" title="目前没有需要跟进的预警" />}
            <ul className={css.alerts}>
              {alerts.data?.slice(0, 4).map((a) => (
                <li key={a.id} data-risk={a.risk_level}>
                  <span className={css.pulse} aria-hidden />
                  <div>
                    <div className={css.alertTop}>
                      <b>{RISK[a.risk_level]}</b>
                      <span>学生 #{a.student_id}</span>
                      <span className={css.alertState}>{a.status === "pending" ? "待跟进" : "跟进中"}</span>
                    </div>
                    <p>{a.trigger_reason}</p>
                    {a.create_time && <small>{dayjs(a.create_time).format("M月D日 HH:mm")}</small>}
                  </div>
                </li>
              ))}
            </ul>
          </section>

          <section className={css.panel}>
            <header className={css.panelHead}>
              <h2>跟进中的线索</h2>
              <Link to="/employee/leads">全部 →</Link>
            </header>
            {leads.isPending && <Skeleton h={64} />}
            {leads.data?.length === 0 && <BoardState code="暂无" title="暂时没有在跟进的线索" />}
            <ul className={css.leads}>
              {leads.data?.map((l) => (
                <li key={l.id}>
                  <Link to={`/employee/leads/${l.id}`}>
                    <span className={css.leadDest}>{l.intended_country || "未定"}</span>
                    <span className={css.leadName}>
                      <b>{l.customer_name}</b>
                      <small>{[l.education_level, l.intended_major].filter(Boolean).join(" · ") || SOURCE[l.source_channel ?? ""] || l.source_channel}</small>
                    </span>
                    <span className={css.leadStatus} data-status={l.status}>{LEAD_STATUS[l.status]}</span>
                  </Link>
                </li>
              ))}
            </ul>
          </section>

          <section className={css.panel + " " + css.report}>
            <div>
              <h2>今日日报</h2>
              <p>
                {report.isPending ? "…" : report.data
                  ? report.data.status === "submitted" ? "今天的日报已经提交。" : "今天的日报还是草稿。"
                  : "今天的日报还没写。"}
              </p>
            </div>
            {report.data?.status === "submitted"
              ? <Stamp label="已提交" sub={dayjs(now).format("M月D日")} tone="blue" size="sm" />
              : <Link to="/employee/daily-reports" className={css.reportBtn}>去写日报</Link>}
          </section>
        </div>
      </div>
    </div>
  );
}

function TodoRow({ t, now }: { t: Todo; now: Date }) {
  const qc = useQueryClient();
  const [done, setDone] = useState(false);
  const m = useMutation({
    mutationFn: async (status: "in_progress" | "done") =>
      (await request<Todo>("updateTodo", { path: { todo_id: t.id }, data: { status } })).data,
    onSuccess: (next) => {
      if (next.status !== "done") {
        qc.invalidateQueries({ queryKey: ["todos"] });
        qc.invalidateQueries({ queryKey: ["today"] });
        return;
      }
      setDone(true);
      setTimeout(() => {
        qc.invalidateQueries({ queryKey: ["todos"] });
        qc.invalidateQueries({ queryKey: ["today"] });
      }, 1100);
    },
  });
  const d = due(t, now);
  const type = TODO_TYPE[t.todo_type];
  const pri = PRIORITY[t.priority ?? "medium"];
  const nextStatus = t.status === "pending" ? "in_progress" : "done";
  const action = nextStatus === "in_progress" ? "开始" : "完成";
  return (
    <div className={css.row} data-done={done || undefined}>
      <span className={css.rowTime}>
        <b>{t.due_time ? hhmm(t.due_time) : "—"}</b>
        {t.due_time && !dayjs(t.due_time).isSame(now, "day") && <small>{dayjs(t.due_time).format("M月D日")}</small>}
      </span>
      <span className={css.rowMain}>
        <b>{t.title}</b>
        <small>
          <Link to={type.to}>{type.label}</Link>
          {t.description && <> · {t.description}</>}
        </small>
      </span>
      <span className={css.rowPri} data-priority={t.priority}>{pri.zh}</span>
      <span className={css.rowDue} data-tone={d.tone}>{d.text}</span>
      <span className={css.rowAct}>
        {done ? (
          <Stamp label="已完成" tone="blue" size="sm" animate />
        ) : (
          <button onClick={() => m.mutate(nextStatus)} disabled={m.isPending} aria-label={`${action}：${t.title}`}>
            {m.isPending ? "…" : action}
          </button>
        )}
      </span>
    </div>
  );
}
