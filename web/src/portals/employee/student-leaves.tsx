import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate, useOutletContext, useParams } from "react-router-dom";
import { request } from "../../shared/api-client";
import type { Me } from "../../shared/auth";
import { dayjs } from "../../shared/format";
import { LEAVE_STATUS, LEAVE_TYPE } from "../../shared/labels";
import type { Page, S } from "../../shared/types";
import { Button, Chip, DataTable, PageHead } from "../../shared/ui/kit";
import p from "../../shared/ui/page.module.css";
import { Skeleton } from "../../shared/ui/state";
import { LeaveDrawer, days, span } from "./leaves";

type Leave = S["LeaveRequest"];
type Profile = S["StudentProfile"];

/** 员工端单个学生的请假记录页。 */
export function Component() {
  const { id } = useParams();
  const nav = useNavigate();
  const me = useOutletContext<Me>();
  const studentId = Number(id);
  const [open, setOpen] = useState<Leave | null>(null);

  const profile = useQuery({
    queryKey: ["student", studentId],
    queryFn: async () => (
      await request<Profile>("getStudentProfile", { path: { student_id: studentId } })
    ).data,
    enabled: Number.isFinite(studentId),
  });
  const q = useQuery({
    queryKey: ["student", studentId, "leaves", "all"],
    queryFn: async () => (
      await request<Page<Leave>>("listLeaveRequests", {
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
        title={`${studentName}的请假记录`}
        sub="只显示该学生的请假记录。点开记录可以查看审批详情。"
      />

      {q.isPending && <Skeleton h={92} />}
      {q.data && (
        <div className={p.stats}>
          <div className={p.stat}><small>全部记录</small><b style={{ fontSize: 24 }}>{q.data.total}</b></div>
          <div className={p.stat}><small>待审批</small><b style={{ fontSize: 24 }}>{rows.filter((r) => r.status === "pending").length}</b></div>
          <div className={p.stat}><small>已批准</small><b style={{ fontSize: 24 }}>{rows.filter((r) => r.status === "approved").length}</b></div>
          <div className={p.stat}><small>已驳回</small><b style={{ fontSize: 24 }}>{rows.filter((r) => r.status === "rejected").length}</b></div>
        </div>
      )}

      <DataTable
        rows={q.data?.items}
        loading={q.isPending}
        fetching={q.isFetching}
        error={q.error}
        rowKey={(r) => r.id}
        onRowClick={setOpen}
        empty="这位学生还没有请假记录"
        columns={[
          { key: "type", title: "类型", width: "5rem", render: (r) => <Chip tone={r.leave_type === "emergency" ? "red" : "neutral"}>{LEAVE_TYPE[r.leave_type]}</Chip> },
          { key: "span", title: "请假时间", width: "minmax(0, 1.5fr)", render: (r) => <span>{span(r)}{days(r) ? <span className={p.small}> · {days(r)} 天</span> : null}</span> },
          { key: "reason", title: "原因", hideBelow: "md", render: (r) => <span className={p.clip}>{r.reason || "—"}</span> },
          { key: "time", title: "提交时间", width: "7.5rem", hideBelow: "sm", render: (r) => <span className={p.small}>{r.create_time ? dayjs(r.create_time).format("M月D日 HH:mm") : "—"}</span> },
          { key: "status", title: "状态", width: "5.5rem", render: (r) => <Chip tone={LEAVE_STATUS[r.status].tone}>{LEAVE_STATUS[r.status].zh}</Chip> },
        ]}
        mobileCard={(r) => (
          <>
            <div className={p.spread}>
              <Chip tone={r.leave_type === "emergency" ? "red" : "neutral"}>{LEAVE_TYPE[r.leave_type]}</Chip>
              <Chip tone={LEAVE_STATUS[r.status].tone}>{LEAVE_STATUS[r.status].zh}</Chip>
            </div>
            <span>{span(r)}</span>
            {r.reason && <span className={p.small}>{r.reason}</span>}
          </>
        )}
      />

      <LeaveDrawer leave={open} me={me} onClose={() => setOpen(null)} />
    </div>
  );
}
