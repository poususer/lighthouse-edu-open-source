import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useOutletContext } from "react-router-dom";
import { request } from "../../shared/api-client";
import type { Me } from "../../shared/auth";
import { dayjs } from "../../shared/format";
import { LEAVE_STATUS, LEAVE_TYPE, useStaffNames } from "../../shared/labels";
import type { Page, S } from "../../shared/types";
import { Button, Chip, DataTable, Drawer, errMsg, Facts, Field, inputCls, PageHead, Pager, Segmented, toast, Toolbar, usePaging } from "../../shared/ui/kit";
import { Stamp } from "../../shared/ui/stamp";
import p from "../../shared/ui/page.module.css";

type Leave = S["LeaveRequest"];
type Filter = "pending" | "approved" | "rejected" | "all";

export const span = (l: Leave) => {
  if (!l.start_time || !l.end_time) return "—";
  const a = dayjs(l.start_time);
  const b = dayjs(l.end_time);
  return `${a.format("M月D日 HH:mm")} 至 ${b.isSame(a, "day") ? b.format("HH:mm") : b.format("M月D日 HH:mm")}`;
};
export const days = (l: Leave) => (l.start_time && l.end_time ? Math.max(1, dayjs(l.end_time).startOf("day").diff(dayjs(l.start_time).startOf("day"), "day") + 1) : null);

export function Component() {
  const me = useOutletContext<Me>();
  const [filter, setFilter] = useState<Filter>("pending");
  const pg = usePaging("employee.leaves");
  const [open, setOpen] = useState<Leave | null>(null);

  const q = useQuery({
    queryKey: ["leaves", filter, pg.params],
    placeholderData: keepPreviousData,
    queryFn: async () =>
      (await request<Page<Leave>>("listLeaveRequests", {
        params: { status: filter === "all" ? undefined : filter, ...pg.params },
      })).data,
  });
  const pending = useQuery({
    queryKey: ["leaves", "pending-count"],
    queryFn: async () => (await request<Page<Leave>>("listLeaveRequests", { params: { status: "pending", page_size: 1 } })).data.total,
  });

  return (
    <div className={p.page}>
      <PageHead title="请假审批" sub="你负责的学生提交的请假申请。审批结果会通知学生。" />
      <Toolbar>
        <Segmented<Filter>
          value={filter}
          onChange={(v) => {
            setFilter(v);
            pg.reset();
          }}
          options={[
            { value: "pending", label: "待审批", count: pending.data },
            { value: "approved", label: "已批准" },
            { value: "rejected", label: "已驳回" },
            { value: "all", label: "全部" },
          ]}
        />
      </Toolbar>

      <DataTable
        rows={q.data?.items}
        loading={q.isPending}
        fetching={q.isFetching}
        error={q.error}
        rowKey={(r) => r.id}
        onRowClick={setOpen}
        sort={pg.sort}
        onSort={pg.setSort}
        empty={filter === "pending" ? "没有待审批的请假" : "没有符合条件的请假"}
        columns={[
          { key: "stu", title: "学生", width: "6rem", render: (r) => <span className={p.strong}>学生 #{r.student_id}</span> },
          { key: "type", title: "类型", width: "4.5rem", render: (r) => <Chip tone={r.leave_type === "emergency" ? "red" : "neutral"}>{LEAVE_TYPE[r.leave_type]}</Chip> },
          { key: "span", sortKey: "start_time", title: "时间", width: "minmax(0, 1.4fr)", render: (r) => <span>{span(r)}{days(r) ? <span className={p.small}> · {days(r)} 天</span> : null}</span> },
          { key: "reason", title: "原因", hideBelow: "md", render: (r) => <span className={p.clip}>{r.reason}</span> },
          { key: "time", sortKey: "create_time", title: "提交时间", width: "7.5rem", hideBelow: "sm", render: (r) => <span className={p.small}>{r.create_time ? dayjs(r.create_time).format("M月D日 HH:mm") : "—"}</span> },
          { key: "status", title: "状态", width: "5.5rem", render: (r) => <Chip tone={LEAVE_STATUS[r.status].tone}>{LEAVE_STATUS[r.status].zh}</Chip> },
        ]}
        mobileCard={(r) => (
          <>
            <div className={p.spread}>
              <span className={p.strong}>学生 #{r.student_id}</span>
              <Chip tone={LEAVE_STATUS[r.status].tone}>{LEAVE_STATUS[r.status].zh}</Chip>
            </div>
            <div className={p.row}>
              <Chip tone={r.leave_type === "emergency" ? "red" : "neutral"}>{LEAVE_TYPE[r.leave_type]}</Chip>
              {days(r) && <span className={p.small}>{days(r)} 天</span>}
            </div>
            <span>{span(r)}</span>
            {r.reason && <span className={p.small}>{r.reason}</span>}
          </>
        )}
      />
      {q.data && <Pager paging={pg} total={q.data.total} onRefresh={() => q.refetch()} refreshing={q.isFetching} />}

      <LeaveDrawer leave={open} me={me} onClose={() => setOpen(null)} />
    </div>
  );
}

export function LeaveDrawer({ leave, me, onClose }: { leave: Leave | null; me: Me; onClose: () => void }) {
  const qc = useQueryClient();
  const { name } = useStaffNames();
  const [comment, setComment] = useState("");
  const [result, setResult] = useState<Leave | null>(null);
  const m = useMutation({
    mutationFn: async (decision: "approved" | "rejected") =>
      (await request<Leave>("decideLeaveRequest", { path: { request_id: leave!.id }, data: { decision, comment: comment || undefined } })).data,
    onSuccess: (r) => {
      setResult(r);
      toast(r.status === "approved" ? "已批准，学生会收到通知" : "已驳回，学生会收到通知");
      qc.invalidateQueries({ queryKey: ["leaves"] });
      qc.invalidateQueries({ queryKey: ["todos"] });
      qc.invalidateQueries({ queryKey: ["today"] });
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  const close = () => {
    onClose();
    setTimeout(() => {
      setComment("");
      setResult(null);
      m.reset();
    }, 250);
  };

  const l = result ?? leave;
  const canDecide = l?.status === "pending" && (l.approver_id === me.id || me.role_code === "admin");

  return (
    <Drawer
      open={!!leave}
      onClose={close}
      title={l ? `${LEAVE_TYPE[l.leave_type]}申请` : ""}
      sub={l && (
        <>
          <Chip tone={LEAVE_STATUS[l.status].tone}>{LEAVE_STATUS[l.status].zh}</Chip>
          <span>学生 #{l.student_id}</span>
          <Link className={p.link} to={`/employee/students/${l.student_id}/scores`}>查看成绩 →</Link>
        </>
      )}
      footer={canDecide && (
        <>
          <Button kind="danger" disabled={m.isPending} onClick={() => m.mutate("rejected")}>驳回</Button>
          <Button kind="primary" disabled={m.isPending} onClick={() => m.mutate("approved")}>批准</Button>
        </>
      )}
    >
      {l && (
        <>
          <div className={p.stampBox}>
            <Facts
              items={[
                { k: "请假时间", v: span(l), span: 2 },
                { k: "天数", v: days(l) ? `${days(l)} 天` : "—" },
                { k: "提交时间", v: l.create_time ? dayjs(l.create_time).format("YYYY年M月D日 HH:mm") : "—" },
                { k: "审批人", v: name(l.approver_id) },
                { k: "附件", v: l.attachment_url ? <a className={p.link} href={l.attachment_url} target="_blank" rel="noreferrer">查看附件</a> : "无" },
              ]}
            />
            {(l.status === "approved" || l.status === "rejected") && (
              <Stamp
                className={p.stampCorner}
                label={l.status === "approved" ? "已批准" : "已驳回"}
                sub={l.approval_time ? dayjs(l.approval_time).format("YYYY.M.D") : undefined}
                tone={l.status === "approved" ? "blue" : "red"}
                animate={!!result}
                size="lg"
              />
            )}
          </div>
          <div className={p.stack}>
            <span className={p.muted}>请假原因</span>
            <div className={p.note}>{l.reason || "—"}</div>
          </div>
          {l.approval_comment && (
            <div className={p.stack}>
              <span className={p.muted}>审批意见</span>
              <div className={p.note} data-tone="sky">{l.approval_comment}</div>
            </div>
          )}
          {canDecide && (
            <Field label="审批意见（选填）" hint="会随审批结果一起通知学生。">
              <textarea className={inputCls} rows={3} maxLength={512} value={comment} onChange={(e) => setComment(e.target.value)} />
            </Field>
          )}
          {l.status === "pending" && !canDecide && <p className={p.muted}>这条申请由 {name(l.approver_id)} 审批，你只能查看。</p>}
        </>
      )}
    </Drawer>
  );
}
