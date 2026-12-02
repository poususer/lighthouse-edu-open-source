import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useOutletContext } from "react-router-dom";
import { request } from "../../shared/api-client";
import type { Me } from "../../shared/auth";
import { dayjs } from "../../shared/format";
import { PRIORITY, TICKET_CATEGORIES, TICKET_STATUS, TICKET_TYPE, useStaffNames } from "../../shared/labels";
import type { Page, S } from "../../shared/types";
import { Button, Checkbox, Chip, DataTable, Drawer, errMsg, Facts, Field, inputCls, PageHead, Pager, Segmented, Select, toast, Toolbar, usePaging } from "../../shared/ui/kit";
import { Stamp } from "../../shared/ui/stamp";
import p from "../../shared/ui/page.module.css";

type Ticket = S["FeedbackTicket"];
type Filter = "open" | Ticket["status"] | "all";

export function Component() {
  const me = useOutletContext<Me>();
  const { name } = useStaffNames();
  const [filter, setFilter] = useState<Filter>("pending");
  const [category, setCategory] = useState("");
  const pg = usePaging("employee.tickets");
  const [open, setOpen] = useState<Ticket | null>(null);

  const q = useQuery({
    queryKey: ["tickets", filter, category, pg.params],
    placeholderData: keepPreviousData,
    queryFn: async () =>
      (await request<Page<Ticket>>("listFeedbackTickets", {
        params: {
          status: filter === "all" || filter === "open" ? undefined : filter,
          category: category || undefined,
          assignee_id: filter === "open" ? me.id : undefined,
          ...pg.params,
        },
      })).data,
  });

  return (
    <div className={p.page}>
      <PageHead title="反馈" sub="学生提交的投诉、建议和咨询。受理后由你负责到底，解决时会通知学生。" />
      <Toolbar>
        <Segmented<Filter>
          value={filter}
          onChange={(v) => {
            setFilter(v);
            pg.reset();
          }}
          options={[
            { value: "pending", label: "待受理" },
            { value: "open", label: "我负责的" },
            { value: "processing", label: "处理中" },
            { value: "resolved", label: "已解决" },
            { value: "closed", label: "已关闭" },
            { value: "all", label: "全部" },
          ]}
        />
        <Select value={category} onChange={(e) => { setCategory(e.target.value); pg.reset(); }} aria-label="分类">
          <option value="">全部分类</option>
          {TICKET_CATEGORIES.map((c) => <option key={c} value={c}>{c}</option>)}
        </Select>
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
        empty="没有符合条件的反馈"
        columns={[
          { key: "title", title: "标题", width: "minmax(0, 1.6fr)", render: (r) => (
            <span>
              <span className={p.strong + " " + p.clip}>{r.title || r.content || "（无标题）"}</span>
              <span className={p.small}>学生 #{r.student_id}</span>
            </span>
          ) },
          { key: "type", title: "类型", width: "4.5rem", render: (r) => <Chip tone={r.ticket_type === "complaint" ? "red" : "neutral"}>{TICKET_TYPE[r.ticket_type]}</Chip> },
          { key: "cat", title: "分类", width: "6rem", hideBelow: "md", render: (r) => r.category || "—" },
          { key: "pri", sortKey: "priority", title: "优先级", width: "4.5rem", hideBelow: "sm", render: (r) => <Chip tone={PRIORITY[r.priority].tone}>{PRIORITY[r.priority].zh}</Chip> },
          { key: "who", title: "负责人", width: "5.5rem", hideBelow: "md", render: (r) => (r.assignee_id ? name(r.assignee_id) : <span className={p.small}>未分配</span>) },
          { key: "time", sortKey: "create_time", title: "提交时间", width: "7rem", hideBelow: "sm", render: (r) => <span className={p.small}>{r.create_time ? dayjs(r.create_time).format("M月D日 HH:mm") : "—"}</span> },
          { key: "status", title: "状态", width: "5rem", render: (r) => <Chip tone={TICKET_STATUS[r.status].tone}>{TICKET_STATUS[r.status].zh}</Chip> },
        ]}
        mobileCard={(r) => (
          <>
            <div className={p.spread}>
              <span className={p.strong}>{r.title || r.content || "（无标题）"}</span>
              <Chip tone={TICKET_STATUS[r.status].tone}>{TICKET_STATUS[r.status].zh}</Chip>
            </div>
            <span className={p.small}>学生 #{r.student_id} · {TICKET_TYPE[r.ticket_type]}{r.category ? ` · ${r.category}` : ""}</span>
            <div className={p.spread}>
              <span className={p.small}>{r.assignee_id ? `负责人 ${name(r.assignee_id)}` : "未分配"}</span>
              <span className={p.small}>{r.create_time ? dayjs(r.create_time).format("M月D日 HH:mm") : "—"}</span>
            </div>
          </>
        )}
      />
      {q.data && <Pager paging={pg} total={q.data.total} onRefresh={() => q.refetch()} refreshing={q.isFetching} />}

      <TicketDrawer ticket={open} me={me} onClose={() => setOpen(null)} />
    </div>
  );
}

export function TicketDrawer({ ticket, me, onClose }: { ticket: Ticket | null; me: Me; onClose: () => void }) {
  const qc = useQueryClient();
  const { name, list: staff } = useStaffNames();
  const [solution, setSolution] = useState("");
  const [notify, setNotify] = useState(true);
  const [latest, setLatest] = useState<Ticket | null>(null);
  const [justResolved, setJustResolved] = useState(false);

  const done = (t: Ticket, msg: string) => {
    setLatest(t);
    toast(msg);
    qc.invalidateQueries({ queryKey: ["tickets"] });
    qc.invalidateQueries({ queryKey: ["todos"] });
    qc.invalidateQueries({ queryKey: ["today"] });
  };
  const update = useMutation({
    mutationFn: async (body: S["FeedbackUpdateRequest"]) =>
      (await request<Ticket>("updateFeedbackTicket", { path: { ticket_id: ticket!.id }, data: body })).data,
    onSuccess: (t) => done(t, "反馈已更新"),
    onError: (e) => toast(errMsg(e), "err"),
  });
  const resolve = useMutation({
    mutationFn: async () =>
      (await request<Ticket>("resolveFeedbackTicket", { path: { ticket_id: ticket!.id }, data: { solution: solution.trim(), notify } })).data,
    onSuccess: (t) => {
      setJustResolved(true);
      done(t, notify ? "已解决，学生会收到通知" : "已解决");
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  const close = () => {
    onClose();
    setTimeout(() => {
      setSolution("");
      setNotify(true);
      setLatest(null);
      setJustResolved(false);
    }, 250);
  };

  const t = latest && latest.id === ticket?.id ? latest : ticket;
  const boss = me.role_code === "admin" || me.role_code === "manager";
  const mine = t?.assignee_id === me.id;
  const busy = update.isPending || resolve.isPending;
  const active = t && (t.status === "pending" || t.status === "processing");

  return (
    <Drawer
      open={!!ticket}
      onClose={close}
      title={t?.title || "反馈详情"}
      sub={t && (
        <>
          <Chip tone={TICKET_STATUS[t.status].tone}>{TICKET_STATUS[t.status].zh}</Chip>
          <Chip tone={t.ticket_type === "complaint" ? "red" : "neutral"}>{TICKET_TYPE[t.ticket_type]}</Chip>
          <span>学生 #{t.student_id}</span>
          <Link className={p.link} to={`/employee/students/${t.student_id}/scores`}>查看成绩 →</Link>
        </>
      )}
      footer={t && active && (
        <>
          {t.status === "pending" && (mine || (boss && !t.assignee_id)) && (
            <Button kind="primary" disabled={busy} onClick={() => update.mutate(mine ? { status: "processing" } : { assignee_id: me.id, status: "processing" })}>受理这条反馈</Button>
          )}
          {(mine || boss) && t.status === "processing" && (
            <Button kind="danger" disabled={busy} onClick={() => update.mutate({ status: "closed" })}>直接关闭</Button>
          )}
        </>
      )}
    >
      {t && (
        <>
          <div className={p.stampBox}>
            <Facts
              items={[
                { k: "分类", v: t.category },
                { k: "提交时间", v: t.create_time ? dayjs(t.create_time).format("YYYY年M月D日 HH:mm") : "—" },
                { k: "负责人", v: t.assignee_id ? name(t.assignee_id) : "未分配" },
                { k: "满意度", v: t.satisfaction ? `${"★".repeat(t.satisfaction)}${"☆".repeat(5 - t.satisfaction)}` : t.status === "resolved" ? "学生尚未评价" : "—" },
              ]}
            />
            {t.status === "resolved" && <Stamp className={p.stampCorner} label="已解决" tone="blue" size="lg" animate={justResolved} />}
          </div>
          <div className={p.stack}>
            <span className={p.muted}>学生反馈</span>
            <div className={p.note}>{t.content || "—"}{t.detail ? `\n\n${t.detail}` : ""}</div>
          </div>
          {t.solution && (
            <div className={p.stack}>
              <span className={p.muted}>处理结果</span>
              <div className={p.note} data-tone="sky">{t.solution}</div>
            </div>
          )}

          {active && (mine || boss) && (
            <div className={p.stack}>
              <div className={p.row}>
                <Field label="优先级">
                  <Select value={t.priority} disabled={busy} onChange={(e) => update.mutate({ priority: e.target.value as Ticket["priority"] })}>
                    {(Object.keys(PRIORITY) as Ticket["priority"][]).map((k) => <option key={k} value={k}>{PRIORITY[k].zh}</option>)}
                  </Select>
                </Field>
                {(mine || boss) && (
                  <Field label={boss ? "指派给" : "转派给"}>
                    <Select value={t.assignee_id ?? ""} disabled={busy} onChange={(e) => e.target.value && Number(e.target.value) !== t.assignee_id && update.mutate({ assignee_id: Number(e.target.value) })}>
                      <option value="">选择负责人</option>
                      {staff.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
                    </Select>
                  </Field>
                )}
              </div>
              {t.status === "processing" && (
                <>
                  <Field label="处理结果 *" hint="会作为解决方案展示给学生。">
                    <textarea className={inputCls} rows={4} value={solution} onChange={(e) => setSolution(e.target.value)} />
                  </Field>
                  <div className={p.spread}>
                    <label className={p.row} style={{ fontSize: 14 }}>
                      <Checkbox checked={notify} onChange={(e) => setNotify(e.target.checked)} />
                      通知学生
                    </label>
                    <Button kind="accent" disabled={!solution.trim() || busy} onClick={() => resolve.mutate()}>标记为已解决</Button>
                  </div>
                </>
              )}
            </div>
          )}
          {active && !mine && !boss && t.assignee_id && <p className={p.muted}>这条反馈由 {name(t.assignee_id)} 负责，你只能查看。</p>}
        </>
      )}
    </Drawer>
  );
}
