import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { request } from "../../shared/api-client";
import { dayjs } from "../../shared/format";
import { LEAVE_STATUS, LEAVE_TYPE, TICKET_CATEGORIES, TICKET_STATUS, TICKET_TYPE } from "../../shared/labels";
import type { Page, S } from "../../shared/types";
import { Button, Chip, Drawer, errMsg, Facts, Field, FormGrid, inputCls, Modal, PageHead, Pager, Segmented, Select, toast, usePaging } from "../../shared/ui/kit";
import { BoardState, Skeleton } from "../../shared/ui/state";
import { Stamp } from "../../shared/ui/stamp";
import p from "../../shared/ui/page.module.css";
import pg from "./pages.module.css";

type Leave = S["LeaveRequest"];
type Ticket = S["FeedbackTicket"];
const MAX = 2000;

const fmt = (v?: string) => (v ? dayjs(v).format("YYYY年M月D日 HH:mm") : "—");
const span = (l: Leave) => {
  if (!l.start_time || !l.end_time) return "—";
  const a = dayjs(l.start_time);
  const b = dayjs(l.end_time);
  return `${a.format("M月D日 HH:mm")} 至 ${b.isSame(a, "day") ? b.format("HH:mm") : b.format("M月D日 HH:mm")}`;
};
const days = (l: Leave) => (l.start_time && l.end_time ? Math.max(1, dayjs(l.end_time).startOf("day").diff(dayjs(l.start_time).startOf("day"), "day") + 1) : null);
/** datetime-local 的值（本地时间）→ 带 +08:00 的 ISO 字符串。 */
const toIso = (v: string) => `${dayjs(v).format("YYYY-MM-DDTHH:mm:ss")}+08:00`;

export function LeavePage() {
  return (
    <div className={pg.page}>
      <PageHead title="请假" sub="提交请假申请，审批结果会通知你。" />
      <Leaves />
    </div>
  );
}

export function FeedbackPage() {
  return (
    <div className={pg.page}>
      <PageHead title="反馈" sub="提交投诉、建议或咨询，处理结果会通知你。" />
      <Feedback />
    </div>
  );
}

/* ---------------- 请假 ---------------- */

function Leaves() {
  const paging = usePaging("student.leaves");
  const [open, setOpen] = useState<Leave | null>(null);
  const [creating, setCreating] = useState(false);
  const q = useQuery({
    queryKey: ["student", "leaves", paging.params],
    placeholderData: keepPreviousData,
    queryFn: async () => (await request<Page<Leave>>("listLeaveRequests", { params: { ...paging.params } })).data,
  });

  return (
    <>
      <div className={pg.listHead}>
        <span className={p.muted}>我的请假{q.data ? ` · 共 ${q.data.total} 条` : ""}</span>
        <Button kind="primary" onClick={() => setCreating(true)}>新建请假</Button>
      </div>

      {q.isPending && <Skeleton h={120} />}
      {q.isError && <BoardState code="加载失败" title={errMsg(q.error, "请假记录暂时取不到")} hint="请稍后刷新重试。" />}
      {q.data?.items.length === 0 && <BoardState code="暂无" title="还没有请假记录" hint="需要请假时点右上角「新建请假」。" />}

      <ul className={pg.items}>
        {q.data?.items.map((l) => (
          <li key={l.id}>
            <button className={pg.item} onClick={() => setOpen(l)}>
              <span className={pg.itemHead}>
                <b>{LEAVE_TYPE[l.leave_type]}</b>
                <Chip tone={LEAVE_STATUS[l.status].tone}>{LEAVE_STATUS[l.status].zh}</Chip>
              </span>
              <span className={pg.itemLine}>{span(l)}{days(l) ? ` · ${days(l)} 天` : ""}</span>
              {l.reason && <span className={pg.itemClip}>{l.reason}</span>}
              <small>提交于 {fmt(l.create_time)}</small>
            </button>
          </li>
        ))}
      </ul>
      {q.data && <Pager paging={paging} total={q.data.total} onRefresh={() => q.refetch()} refreshing={q.isFetching} />}

      <LeaveDrawer leave={open} onClose={() => setOpen(null)} />
      <LeaveForm open={creating} onClose={() => setCreating(false)} />
    </>
  );
}

function LeaveDrawer({ leave: l, onClose }: { leave: Leave | null; onClose: () => void }) {
  const decided = l?.status === "approved" || l?.status === "rejected";
  return (
    <Drawer
      open={!!l}
      onClose={onClose}
      title={l ? `${LEAVE_TYPE[l.leave_type]}申请` : ""}
      sub={l && <Chip tone={LEAVE_STATUS[l.status].tone}>{LEAVE_STATUS[l.status].zh}</Chip>}
    >
      {l && (
        <>
          <div className={p.stampBox}>
            <Facts
              items={[
                { k: "请假时间", v: span(l), span: 2 },
                { k: "天数", v: days(l) ? `${days(l)} 天` : "—" },
                { k: "提交时间", v: fmt(l.create_time) },
                ...(decided ? [{ k: "审批时间", v: fmt(l.approval_time) }] : []),
                { k: "附件", v: l.attachment_url ? <a className={p.link} href={l.attachment_url} target="_blank" rel="noreferrer">查看附件</a> : "无" },
              ]}
            />
            {decided && (
              <Stamp
                className={p.stampCorner}
                label={l.status === "approved" ? "已批准" : "已驳回"}
                sub={l.approval_time ? dayjs(l.approval_time).format("YYYY.M.D") : undefined}
                tone={l.status === "approved" ? "blue" : "red"}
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
          {l.status === "pending" && <p className={p.muted}>申请已提交，班主任审批后会通知你。</p>}
        </>
      )}
    </Drawer>
  );
}

function LeaveForm({ open, onClose }: { open: boolean; onClose: () => void }) {
  const qc = useQueryClient();
  const blank = { leave_type: "sick" as Leave["leave_type"], start: "", end: "", reason: "" };
  const [f, setF] = useState(blank);
  const m = useMutation({
    mutationFn: async () =>
      (await request<Leave>("createLeaveRequest", {
        data: { leave_type: f.leave_type, start_time: toIso(f.start), end_time: toIso(f.end), reason: f.reason.trim() },
      })).data,
    onSuccess: () => {
      toast("请假已提交，等待审批");
      qc.invalidateQueries({ queryKey: ["student", "leaves"] });
      setF(blank);
      onClose();
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  const bad = !f.start || !f.end || !f.reason.trim() ? "" : !dayjs(f.end).isAfter(dayjs(f.start)) ? "结束时间要晚于开始时间" : "";
  const ready = !!f.start && !!f.end && !!f.reason.trim() && !bad;

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="新建请假"
      footer={
        <>
          <Button onClick={onClose}>取消</Button>
          <Button kind="primary" onClick={() => m.mutate()} disabled={!ready || m.isPending}>{m.isPending ? "提交中…" : "提交申请"}</Button>
        </>
      }
    >
      <FormGrid>
        <div className={pg.pick}>
          <span>请假类型</span>
          <Segmented<Leave["leave_type"]>
            value={f.leave_type}
            onChange={(v) => setF({ ...f, leave_type: v })}
            options={(Object.keys(LEAVE_TYPE) as Leave["leave_type"][]).map((k) => ({ value: k, label: LEAVE_TYPE[k] }))}
          />
        </div>
        <Field label="开始时间">
          <input className={inputCls} type="datetime-local" required value={f.start} onChange={(e) => setF({ ...f, start: e.target.value })} />
        </Field>
        <Field label="结束时间" hint={bad || undefined}>
          <input className={inputCls} type="datetime-local" required min={f.start || undefined} value={f.end} onChange={(e) => setF({ ...f, end: e.target.value })} />
        </Field>
        <Field label="请假原因" span={2} hint={`${f.reason.length} / ${MAX}`}>
          <textarea className={inputCls} rows={4} required maxLength={MAX} value={f.reason} placeholder="说明请假事由，例如就医、家中有事等。" onChange={(e) => setF({ ...f, reason: e.target.value })} />
        </Field>
      </FormGrid>
    </Modal>
  );
}

/* ---------------- 反馈 ---------------- */

function Feedback() {
  const paging = usePaging("student.tickets");
  const [open, setOpen] = useState<Ticket | null>(null);
  const [creating, setCreating] = useState(false);
  const q = useQuery({
    queryKey: ["student", "tickets", paging.params],
    placeholderData: keepPreviousData,
    queryFn: async () => (await request<Page<Ticket>>("listFeedbackTickets", { params: { ...paging.params } })).data,
  });

  return (
    <>
      <div className={pg.listHead}>
        <span className={p.muted}>我的反馈{q.data ? ` · 共 ${q.data.total} 条` : ""}</span>
        <Button kind="primary" onClick={() => setCreating(true)}>提交反馈</Button>
      </div>

      {q.isPending && <Skeleton h={120} />}
      {q.isError && <BoardState code="加载失败" title={errMsg(q.error, "反馈记录暂时取不到")} hint="请稍后刷新重试。" />}
      {q.data?.items.length === 0 && <BoardState code="暂无" title="还没有提交过反馈" hint="有投诉、建议或问题，都可以点右上角「提交反馈」。" />}

      <ul className={pg.items}>
        {q.data?.items.map((t) => (
          <li key={t.id}>
            <button className={pg.item} onClick={() => setOpen(t)}>
              <span className={pg.itemHead}>
                <b>{t.title || "（无标题）"}</b>
                <Chip tone={TICKET_STATUS[t.status].tone}>{TICKET_STATUS[t.status].zh}</Chip>
              </span>
              <span className={pg.itemLine}>
                {TICKET_TYPE[t.ticket_type]}{t.category ? ` · ${t.category}` : ""}
                {t.satisfaction != null && <span className={pg.starsSm}> · {"★".repeat(t.satisfaction)}</span>}
                {t.status === "resolved" && t.satisfaction == null && <span className={pg.em}> · 待评价</span>}
              </span>
              {t.content && <span className={pg.itemClip}>{t.content}</span>}
              <small>提交于 {fmt(t.create_time)}</small>
            </button>
          </li>
        ))}
      </ul>
      {q.data && <Pager paging={paging} total={q.data.total} onRefresh={() => q.refetch()} refreshing={q.isFetching} />}

      <TicketDrawer ticket={open} onClose={() => setOpen(null)} />
      <TicketForm open={creating} onClose={() => setCreating(false)} />
    </>
  );
}

function TicketDrawer({ ticket, onClose }: { ticket: Ticket | null; onClose: () => void }) {
  const qc = useQueryClient();
  const [stars, setStars] = useState(0);
  const [result, setResult] = useState<Ticket | null>(null);
  const m = useMutation({
    mutationFn: async () => (await request<Ticket>("rateFeedbackTicket", { path: { ticket_id: ticket!.id }, data: { satisfaction: stars } })).data,
    onSuccess: (r) => {
      setResult(r);
      toast("感谢你的评价");
      qc.invalidateQueries({ queryKey: ["student", "tickets"] });
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  const close = () => {
    onClose();
    setTimeout(() => {
      setStars(0);
      setResult(null);
      m.reset();
    }, 250);
  };

  const t = result ?? ticket;
  const canRate = t?.status === "resolved" && t.satisfaction == null;

  return (
    <Drawer
      open={!!ticket}
      onClose={close}
      title={t ? t.title || "（无标题）" : ""}
      sub={t && (
        <>
          <Chip tone={TICKET_STATUS[t.status].tone}>{TICKET_STATUS[t.status].zh}</Chip>
          <span>{TICKET_TYPE[t.ticket_type]}{t.category ? ` · ${t.category}` : ""}</span>
        </>
      )}
      footer={canRate && (
        <Button kind="primary" disabled={!stars || m.isPending} onClick={() => m.mutate()}>{m.isPending ? "提交中…" : "提交评价"}</Button>
      )}
    >
      {t && (
        <>
          <div className={p.stampBox}>
            <Facts
              items={[
                { k: "类型", v: TICKET_TYPE[t.ticket_type] },
                { k: "分类", v: t.category || "—" },
                { k: "提交时间", v: fmt(t.create_time) },
                { k: "当前状态", v: TICKET_STATUS[t.status].zh },
              ]}
            />
            {t.status === "resolved" && <Stamp className={p.stampCorner} label="已解决" tone="blue" size="lg" />}
          </div>
          <div className={p.stack}>
            <span className={p.muted}>反馈内容</span>
            <div className={p.note}>{t.content || "—"}</div>
          </div>
          {t.solution && (
            <div className={p.stack}>
              <span className={p.muted}>处理结果</span>
              <div className={p.note} data-tone="sky">{t.solution}</div>
            </div>
          )}
          {(t.status === "pending" || t.status === "processing") && (
            <p className={p.muted}>{t.status === "pending" ? "已收到你的反馈，正在安排专人处理。" : "工作人员正在处理，有结果会通知你。"}</p>
          )}
          {t.satisfaction != null && (
            <div className={p.stack}>
              <span className={p.muted}>我的评价</span>
              <span className={pg.stars} aria-label={`${t.satisfaction} 星`}>
                {[1, 2, 3, 4, 5].map((i) => <span key={i} data-on={i <= t.satisfaction! || undefined}>★</span>)}
                <small>{t.satisfaction} / 5</small>
              </span>
            </div>
          )}
          {canRate && (
            <div className={p.stack}>
              <span className={p.muted}>对处理结果满意吗？</span>
              <span className={pg.stars} role="radiogroup" aria-label="满意度评分">
                {[1, 2, 3, 4, 5].map((i) => (
                  <button key={i} type="button" role="radio" aria-checked={stars === i} aria-label={`${i} 星`} data-on={i <= stars || undefined} onClick={() => setStars(i)}>★</button>
                ))}
                {stars > 0 && <small>{["", "很不满意", "不太满意", "一般", "满意", "非常满意"][stars]}</small>}
              </span>
              <small className={p.small}>评价只能提交一次。</small>
            </div>
          )}
        </>
      )}
    </Drawer>
  );
}

function TicketForm({ open, onClose }: { open: boolean; onClose: () => void }) {
  const qc = useQueryClient();
  const blank = { ticket_type: "suggestion" as Ticket["ticket_type"], category: TICKET_CATEGORIES[0], title: "", content: "" };
  const [f, setF] = useState(blank);
  const m = useMutation({
    mutationFn: async () =>
      (await request<Ticket>("createFeedbackTicket", {
        data: { ticket_type: f.ticket_type, category: f.category, title: f.title.trim(), content: f.content.trim() },
      })).data,
    onSuccess: () => {
      toast("反馈已提交，我们会尽快处理");
      qc.invalidateQueries({ queryKey: ["student", "tickets"] });
      setF(blank);
      onClose();
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  const ready = !!f.title.trim() && !!f.content.trim();

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="提交反馈"
      footer={
        <>
          <Button onClick={onClose}>取消</Button>
          <Button kind="primary" onClick={() => m.mutate()} disabled={!ready || m.isPending}>{m.isPending ? "提交中…" : "提交"}</Button>
        </>
      }
    >
      <FormGrid>
        <div className={pg.pick}>
          <span>反馈类型</span>
          <Segmented<Ticket["ticket_type"]>
            value={f.ticket_type}
            onChange={(v) => setF({ ...f, ticket_type: v })}
            options={(Object.keys(TICKET_TYPE) as Ticket["ticket_type"][]).map((k) => ({ value: k, label: TICKET_TYPE[k] }))}
          />
        </div>
        <Field label="分类">
          <Select value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })}>
            {TICKET_CATEGORIES.map((c) => <option key={c} value={c}>{c}</option>)}
          </Select>
        </Field>
        <Field label="标题">
          <input className={inputCls} required maxLength={255} value={f.title} placeholder="一句话概括" onChange={(e) => setF({ ...f, title: e.target.value })} />
        </Field>
        <Field label="具体内容" span={2} hint={`${f.content.length} / ${MAX}`}>
          <textarea className={inputCls} rows={5} required maxLength={MAX} value={f.content} placeholder="描述遇到的问题或你的建议，越具体越好处理。" onChange={(e) => setF({ ...f, content: e.target.value })} />
        </Field>
      </FormGrid>
    </Modal>
  );
}
