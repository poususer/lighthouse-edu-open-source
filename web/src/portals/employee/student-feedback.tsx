import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate, useOutletContext, useParams } from "react-router-dom";
import { request } from "../../shared/api-client";
import type { Me } from "../../shared/auth";
import { dayjs } from "../../shared/format";
import { PRIORITY, TICKET_STATUS, TICKET_TYPE, useStaffNames } from "../../shared/labels";
import type { Page, S } from "../../shared/types";
import { Button, Chip, DataTable, PageHead } from "../../shared/ui/kit";
import p from "../../shared/ui/page.module.css";
import { Skeleton } from "../../shared/ui/state";
import { TicketDrawer } from "./tickets";

type Ticket = S["FeedbackTicket"];
type Profile = S["StudentProfile"];

/** 员工端单个学生的反馈记录页。 */
export function Component() {
  const { id } = useParams();
  const nav = useNavigate();
  const me = useOutletContext<Me>();
  const { name } = useStaffNames();
  const studentId = Number(id);
  const [open, setOpen] = useState<Ticket | null>(null);

  const profile = useQuery({
    queryKey: ["student", studentId],
    queryFn: async () => (
      await request<Profile>("getStudentProfile", { path: { student_id: studentId } })
    ).data,
    enabled: Number.isFinite(studentId),
  });
  const q = useQuery({
    queryKey: ["student", studentId, "tickets", "all"],
    queryFn: async () => (
      await request<Page<Ticket>>("listFeedbackTickets", {
        params: { student_id: studentId, page_size: 200 },
      })
    ).data,
    enabled: Number.isFinite(studentId),
  });

  const studentName = profile.data?.real_name || profile.data?.username || `学生 #${id}`;
  const rows = q.data?.items ?? [];

  return (
    <div className={p.page}>
      <div>
        <Button size="sm" kind="accent" onClick={() => nav(`/employee/students/${id}`)}>
          ← 返回学生
        </Button>
      </div>
      <PageHead
        title={`${studentName}的反馈记录`}
        sub="只显示该学生提交的反馈。点开记录可以查看处理进展。"
      />

      {q.isPending && <Skeleton h={92} />}
      {q.data && (
        <div className={p.stats}>
          <div className={p.stat}><small>全部记录</small><b style={{ fontSize: 24 }}>{q.data.total}</b></div>
          <div className={p.stat}><small>待受理</small><b style={{ fontSize: 24 }}>{rows.filter((r) => r.status === "pending").length}</b></div>
          <div className={p.stat}><small>处理中</small><b style={{ fontSize: 24 }}>{rows.filter((r) => r.status === "processing").length}</b></div>
          <div className={p.stat}><small>已解决</small><b style={{ fontSize: 24 }}>{rows.filter((r) => r.status === "resolved").length}</b></div>
        </div>
      )}

      <DataTable
        rows={q.data?.items}
        loading={q.isPending}
        fetching={q.isFetching}
        error={q.error}
        rowKey={(r) => r.id}
        onRowClick={setOpen}
        empty="这位学生还没有反馈记录"
        columns={[
          { key: "title", title: "反馈", width: "minmax(0, 1.6fr)", render: (r) => <span className={`${p.strong} ${p.clip}`}>{r.title || r.content || "（无标题）"}</span> },
          { key: "type", title: "类型", width: "4.5rem", render: (r) => <Chip tone={r.ticket_type === "complaint" ? "red" : "neutral"}>{TICKET_TYPE[r.ticket_type]}</Chip> },
          { key: "cat", title: "分类", width: "6rem", hideBelow: "md", render: (r) => r.category || "—" },
          { key: "pri", title: "优先级", width: "4.5rem", hideBelow: "sm", render: (r) => <Chip tone={PRIORITY[r.priority].tone}>{PRIORITY[r.priority].zh}</Chip> },
          { key: "who", title: "负责人", width: "5.5rem", hideBelow: "md", render: (r) => (r.assignee_id ? name(r.assignee_id) : <span className={p.small}>未分配</span>) },
          { key: "time", title: "提交时间", width: "7rem", hideBelow: "sm", render: (r) => <span className={p.small}>{r.create_time ? dayjs(r.create_time).format("M月D日 HH:mm") : "—"}</span> },
          { key: "status", title: "状态", width: "5rem", render: (r) => <Chip tone={TICKET_STATUS[r.status].tone}>{TICKET_STATUS[r.status].zh}</Chip> },
        ]}
        mobileCard={(r) => (
          <>
            <div className={p.spread}>
              <span className={p.strong}>{r.title || r.content || "（无标题）"}</span>
              <Chip tone={TICKET_STATUS[r.status].tone}>{TICKET_STATUS[r.status].zh}</Chip>
            </div>
            <span className={p.small}>{TICKET_TYPE[r.ticket_type]}{r.category ? ` · ${r.category}` : ""}</span>
            <div className={p.spread}>
              <span className={p.small}>{r.assignee_id ? `负责人 ${name(r.assignee_id)}` : "未分配"}</span>
              <span className={p.small}>{r.create_time ? dayjs(r.create_time).format("M月D日 HH:mm") : "—"}</span>
            </div>
          </>
        )}
      />

      <TicketDrawer ticket={open} me={me} onClose={() => setOpen(null)} />
    </div>
  );
}
