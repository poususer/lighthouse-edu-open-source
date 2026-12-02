import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import QRCode from "qrcode";
import { useEffect, useState } from "react";
import { request } from "../../shared/api-client";
import { dayjs } from "../../shared/format";
import { REG_STATUS } from "../../shared/labels";
import type { Page, S } from "../../shared/types";
import { Button, Chip, DataTable, Drawer, errMsg, Facts, Field, FormGrid, inputCls, Modal, PageHead, Pager, Segmented, Select, toast, Toolbar, type Tone, usePaging } from "../../shared/ui/kit";
import { BoardState, Skeleton } from "../../shared/ui/state";
import { SplitFlap } from "../../shared/ui/split-flap";
import { Stamp } from "../../shared/ui/stamp";
import p from "../../shared/ui/page.module.css";
import { EVENT_STATUS, EVENT_TYPE } from "../site/events";
import a from "./admin.module.css";

type Event = S["Event"];
type Status = Event["status"];
type Reg = S["Registration"];
type RegStatus = Reg["status"];
type CheckinState = S["EventCheckinState"];

const STATUS_TONE: Record<Status, Tone> = { upcoming: "navy", ongoing: "orange", ended: "muted", cancelled: "muted" };
/** 与后端状态流转一致：已结束、已取消为终态。 */
const NEXT: Record<Status, Status[]> = { upcoming: ["ongoing", "cancelled"], ongoing: ["ended", "cancelled"], ended: [], cancelled: [] };
const REG_NEXT: Record<RegStatus, RegStatus[]> = { registered: ["attended", "no_show", "cancelled"], cancelled: ["registered"], attended: [], no_show: [] };

const Err = ({ m }: { m?: string }) => (m ? <small className={a.err} role="alert">{m}</small> : null);
const when = (e: Event) => {
  const s = dayjs(e.start_time);
  if (!e.end_time) return s.format("M月D日 ddd HH:mm");
  const t = dayjs(e.end_time);
  return `${s.format("M月D日 ddd HH:mm")} – ${t.isSame(s, "day") ? t.format("HH:mm") : t.format("M月D日 HH:mm")}`;
};
const seats = (e: Event) => `${e.current_participants ?? 0}${e.max_participants ? ` / ${e.max_participants}` : ""}`;

export function Component() {
  const [status, setStatus] = useState<Status | "all">("all");
  const [type, setType] = useState<Event["event_type"] | "">("");
  const pg = usePaging("admin.events");
  const [openId, setOpenId] = useState<number | null>(null);
  const [creating, setCreating] = useState(false);

  const q = useQuery({
    queryKey: ["admin", "events", status, type, pg.params],
    placeholderData: keepPreviousData,
    queryFn: async () =>
      (await request<Page<Event>>("listEvents", {
        params: { status: status === "all" ? undefined : status, event_type: type || undefined, ...pg.params },
      })).data,
  });

  return (
    <div className={p.page}>
      <PageHead
        title="活动管理"
        sub="说明会、分享会、公开课。即将开始和进行中的活动会展示在官网供报名。"
        actions={<Button kind="primary" onClick={() => setCreating(true)}>新建活动</Button>}
      />
      <Toolbar>
        <Segmented<Status | "all">
          value={status}
          onChange={(v) => (setStatus(v), pg.reset())}
          options={[
            { value: "all", label: "全部" },
            { value: "upcoming", label: EVENT_STATUS.upcoming },
            { value: "ongoing", label: EVENT_STATUS.ongoing },
            { value: "ended", label: EVENT_STATUS.ended },
            { value: "cancelled", label: EVENT_STATUS.cancelled },
          ]}
        />
        <Select value={type} aria-label="活动形式" onChange={(e) => (setType(e.target.value as Event["event_type"] | ""), pg.reset())}>
          <option value="">全部形式</option>
          {(Object.keys(EVENT_TYPE) as Event["event_type"][]).map((t) => <option key={t} value={t}>{EVENT_TYPE[t]}</option>)}
        </Select>
      </Toolbar>

      <DataTable
        rows={q.data?.items}
        loading={q.isPending}
        fetching={q.isFetching}
        error={q.error}
        rowKey={(r) => r.id}
        onRowClick={(r) => setOpenId(r.id)}
        sort={pg.sort}
        onSort={pg.setSort}
        empty="没有符合条件的活动"
        columns={[
          { key: "time", title: "时间", width: "minmax(0, 1.1fr)", hideBelow: "sm", sortKey: "start_time", render: (r) => <span className={p.clip}>{when(r)}</span> },
          {
            key: "name",
            title: "活动",
            width: "minmax(0, 1.6fr)",
            render: (r) => (
              <span className={p.stack} style={{ gap: 0 }}>
                <span className={`${p.strong} ${p.clip}`}>{r.event_name}</span>
                <span className={`${p.small} ${p.clip}`}>{r.location || "—"}</span>
              </span>
            ),
          },
          { key: "type", title: "形式", width: "6rem", hideBelow: "md", render: (r) => EVENT_TYPE[r.event_type] },
          { key: "seats", title: "已报名 / 名额", width: "7rem", align: "right", hideBelow: "sm", render: (r) => <span>{seats(r)}{!r.max_participants && <span className={p.small}> · 不限</span>}</span> },
          { key: "status", title: "状态", width: "5rem", render: (r) => <Chip tone={STATUS_TONE[r.status]}>{EVENT_STATUS[r.status]}</Chip> },
        ]}
      />
      {q.data && <Pager paging={pg} total={q.data.total} onRefresh={() => q.refetch()} refreshing={q.isFetching} />}

      {creating && <CreateDrawer onClose={() => setCreating(false)} onDone={(e) => setOpenId(e.id)} />}
      {openId != null && <EventDrawer key={openId} id={openId} row={q.data?.items.find((x) => x.id === openId)} onClose={() => setOpenId(null)} />}
    </div>
  );
}

/* ---------------- 活动表单 ---------------- */

type Form = { event_name: string; event_type: Event["event_type"]; start: string; end: string; location: string; max: string; description: string; status: Status };
const LOCAL = "YYYY-MM-DDTHH:mm";

function toForm(e?: Event): Form {
  return {
    event_name: e?.event_name ?? "",
    event_type: e?.event_type ?? "offline",
    start: e ? dayjs(e.start_time).format(LOCAL) : "",
    end: e?.end_time ? dayjs(e.end_time).format(LOCAL) : "",
    location: e?.location ?? "",
    max: e?.max_participants ? String(e.max_participants) : "",
    description: e?.description ?? "",
    status: e?.status ?? "upcoming",
  };
}

function validate(f: Form, creating: boolean) {
  const errs: Partial<Record<keyof Form, string>> = {};
  if (!f.event_name.trim()) errs.event_name = "请填写活动名称";
  else if (f.event_name.trim().length > 255) errs.event_name = "名称不超过 255 个字";
  if (!f.start) errs.start = "请选择开始时间";
  else if (creating && f.status === "upcoming" && dayjs(f.start).isBefore(dayjs())) errs.start = "「即将开始」的活动，开始时间要晚于现在";
  if (f.start && f.end && !dayjs(f.end).isAfter(dayjs(f.start))) errs.end = "结束时间要晚于开始时间";
  if (f.location.trim().length > 255) errs.location = "地点不超过 255 个字";
  if (f.max.trim() && !/^[1-9]\d{0,5}$/.test(f.max.trim())) errs.max = "请填写正整数，不限名额请留空";
  return errs;
}

function toBody(f: Form, editing: boolean) {
  return {
    event_name: f.event_name.trim(),
    event_type: f.event_type,
    start_time: dayjs(f.start).format(),
    end_time: f.end ? dayjs(f.end).format() : editing ? null : undefined,
    location: f.location.trim() || (editing ? null : undefined),
    max_participants: f.max.trim() ? Number(f.max) : editing ? null : undefined,
    description: f.description.trim() || (editing ? null : undefined),
    status: f.status,
  };
}

function EventFields({ f, set, errs, statuses, disabled }: {
  f: Form;
  set: (p: Partial<Form>) => void;
  errs: Partial<Record<keyof Form, string>>;
  statuses: Status[];
  disabled?: boolean;
}) {
  return (
    <fieldset disabled={disabled} style={{ border: 0, margin: 0, padding: 0, minWidth: 0 }}>
      <FormGrid>
        <Field label="活动名称 *" span={2}>
          <input className={inputCls} maxLength={255} value={f.event_name} aria-invalid={!!errs.event_name} onChange={(e) => set({ event_name: e.target.value })} />
          <Err m={errs.event_name} />
        </Field>
        <Field label="形式 *">
          <Select value={f.event_type} onChange={(e) => set({ event_type: e.target.value as Event["event_type"] })}>
            {(Object.keys(EVENT_TYPE) as Event["event_type"][]).map((t) => <option key={t} value={t}>{EVENT_TYPE[t]}</option>)}
          </Select>
        </Field>
        <Field label="状态" hint={statuses.length === 1 ? "当前状态不能再变更" : "已结束、已取消为最终状态，保存后不能改回"}>
          <Select value={f.status} disabled={statuses.length === 1} onChange={(e) => set({ status: e.target.value as Status })}>
            {statuses.map((s) => <option key={s} value={s}>{EVENT_STATUS[s]}</option>)}
          </Select>
        </Field>
        <Field label="开始时间 *">
          <input className={inputCls} type="datetime-local" value={f.start} aria-invalid={!!errs.start} onChange={(e) => set({ start: e.target.value })} />
          <Err m={errs.start} />
        </Field>
        <Field label="结束时间">
          <input className={inputCls} type="datetime-local" value={f.end} min={f.start || undefined} aria-invalid={!!errs.end} onChange={(e) => set({ end: e.target.value })} />
          <Err m={errs.end} />
        </Field>
        <Field label="地点" hint={errs.location ? undefined : "线下填地址，线上填直播平台或链接"}>
          <input className={inputCls} maxLength={255} value={f.location} aria-invalid={!!errs.location} onChange={(e) => set({ location: e.target.value })} />
          <Err m={errs.location} />
        </Field>
        <Field label="名额上限" hint={errs.max ? undefined : "留空表示不限名额"}>
          <input className={inputCls} inputMode="numeric" value={f.max} aria-invalid={!!errs.max} onChange={(e) => set({ max: e.target.value })} />
          <Err m={errs.max} />
        </Field>
        <Field label="活动介绍" span={2}>
          <textarea className={inputCls} rows={4} value={f.description} onChange={(e) => set({ description: e.target.value })} />
        </Field>
      </FormGrid>
    </fieldset>
  );
}

function CreateDrawer({ onClose, onDone }: { onClose: () => void; onDone: (e: Event) => void }) {
  const qc = useQueryClient();
  const [f, setF] = useState<Form>(toForm());
  const [tried, setTried] = useState(false);
  const set = (patch: Partial<Form>) => setF((x) => ({ ...x, ...patch }));
  const errs = validate(f, true);
  const m = useMutation({
    mutationFn: async () => (await request<Event>("createEvent", { data: toBody(f, false) })).data,
    onSuccess: (e) => {
      toast(`已新建「${e.event_name}」`);
      qc.invalidateQueries({ queryKey: ["admin", "events"] });
      qc.invalidateQueries({ queryKey: ["events", "public"] });
      onClose();
      onDone(e);
    },
    onError: (e) => toast(errMsg(e), "err"),
  });
  const submit = () => {
    setTried(true);
    if (Object.keys(errs).length === 0) m.mutate();
  };
  return (
    <Drawer
      open
      onClose={onClose}
      title="新建活动"
      sub="带 * 的为必填项。"
      footer={
        <>
          <Button onClick={onClose}>取消</Button>
          <Button kind="primary" type="submit" form="event-create" disabled={m.isPending}>{m.isPending ? "正在创建…" : "创建活动"}</Button>
        </>
      }
    >
      <form id="event-create" className={a.form} noValidate onSubmit={(e) => (e.preventDefault(), submit())}>
        <EventFields f={f} set={set} errs={tried ? errs : {}} statuses={["upcoming", "ongoing"]} />
      </form>
    </Drawer>
  );
}

/* ---------------- 活动详情：报名名单 + 编辑 ---------------- */

function EventDrawer({ id, row, onClose }: { id: number; row?: Event; onClose: () => void }) {
  const [tab, setTab] = useState<"regs" | "checkin" | "edit">("regs");
  const ev = useQuery({
    queryKey: ["admin", "event", id],
    placeholderData: row,
    queryFn: async () => (await request<Event>("getEvent", { path: { event_id: id } })).data,
  });
  const e = ev.data;

  return (
    <Drawer
      open
      wide
      onClose={onClose}
      title={e?.event_name ?? "活动"}
      sub={e && (
        <>
          <Chip tone={STATUS_TONE[e.status]}>{EVENT_STATUS[e.status]}</Chip>
          <span>{EVENT_TYPE[e.event_type]} · {when(e)}</span>
        </>
      )}
    >
      {e && (
        <>
          <div className={p.spread}>
            <Segmented<"regs" | "checkin" | "edit">
              value={tab}
              onChange={setTab}
              options={[
                { value: "regs", label: "报名名单" },
                { value: "checkin", label: "现场签到" },
                { value: "edit", label: "活动信息" },
              ]}
            />
          </div>
          {tab === "regs" && <Registrations e={e} />}
          {tab === "checkin" && <Checkin e={e} />}
          {tab === "edit" && <EditForm key={`${e.id}-${e.status}`} e={e} onSaved={() => setTab("regs")} />}
        </>
      )}
    </Drawer>
  );
}

function EditForm({ e, onSaved }: { e: Event; onSaved: () => void }) {
  const qc = useQueryClient();
  const [f, setF] = useState<Form>(toForm(e));
  const [confirm, setConfirm] = useState(false);
  const set = (patch: Partial<Form>) => setF((x) => ({ ...x, ...patch }));
  const errs = validate(f, false);
  const locked = e.status === "ended";
  const terminal = f.status !== e.status && (f.status === "ended" || f.status === "cancelled");

  const m = useMutation({
    mutationFn: async () => (await request<Event>("updateEvent", { path: { event_id: e.id }, data: toBody(f, true) })).data,
    onSuccess: (x) => {
      toast(x.status !== e.status ? `已保存，活动状态为「${EVENT_STATUS[x.status]}」` : "已保存");
      setConfirm(false);
      qc.setQueryData(["admin", "event", e.id], x);
      qc.invalidateQueries({ queryKey: ["admin", "events"] });
      qc.invalidateQueries({ queryKey: ["events", "public"] });
      onSaved();
    },
    onError: (err) => toast(errMsg(err), "err"),
  });
  const submit = () => {
    if (Object.keys(errs).length) return toast("请先修正标红的内容", "err");
    if (JSON.stringify(f) === JSON.stringify(toForm(e))) return toast("没有需要保存的修改");
    if (terminal) return setConfirm(true);
    m.mutate();
  };

  return (
    <form id="event-edit" className={a.form} noValidate onSubmit={(x) => (x.preventDefault(), submit())}>
      {locked && <div className={p.note} data-tone="orange">活动已结束，信息不能再修改。</div>}
      <EventFields f={f} set={set} errs={errs} statuses={[e.status, ...NEXT[e.status]]} disabled={locked || m.isPending} />
      {!locked && (
        <div className={p.row} style={{ justifyContent: "flex-end" }}>
          <Button kind="primary" type="submit" disabled={m.isPending}>{m.isPending ? "正在保存…" : "保存修改"}</Button>
        </div>
      )}
      <Modal
        open={confirm}
        onClose={() => !m.isPending && setConfirm(false)}
        title={f.status === "cancelled" ? "取消活动" : "结束活动"}
        footer={
          <>
            <Button disabled={m.isPending} onClick={() => setConfirm(false)}>再想想</Button>
            <Button kind="danger" disabled={m.isPending} onClick={() => m.mutate()}>{m.isPending ? "正在保存…" : f.status === "cancelled" ? "确认取消活动" : "确认结束活动"}</Button>
          </>
        }
      >
        <p style={{ margin: 0 }}>「{e.event_name}」将标记为「{EVENT_STATUS[f.status]}」。</p>
        <p className={p.muted} style={{ margin: 0 }}>
          {f.status === "cancelled" ? "取消后官网不再接受报名，状态不能改回。" : "结束后活动信息不能再修改。"}
        </p>
      </Modal>
    </form>
  );
}

function Registrations({ e }: { e: Event }) {
  const qc = useQueryClient();
  const pg = usePaging("admin.event-regs");
  const [open, setOpen] = useState<Reg | null>(null);
  const q = useQuery({
    queryKey: ["admin", "event-regs", e.id, pg.params],
    placeholderData: keepPreviousData,
    queryFn: async () => (await request<Page<Reg>>("listEventRegistrations", { path: { event_id: e.id }, params: { ...pg.params } })).data,
  });
  const left = e.max_participants ? Math.max(0, e.max_participants - (e.current_participants ?? 0)) : null;
  return (
    <>
      <div className={a.counts}>
        <div>
          <small>有效报名</small>
          <SplitFlap text={String(e.current_participants ?? 0)} size="sm" />
        </div>
        <div>
          <small>名额上限</small>
          <SplitFlap text={e.max_participants ? String(e.max_participants) : "不限"} size="sm" />
        </div>
        {left != null && (
          <div>
            <small>剩余</small>
            <SplitFlap text={String(left)} size="sm" tone={left === 0 ? "accent" : "light"} />
          </div>
        )}
        <span className={p.small} style={{ marginLeft: "auto" }}>{e.location || ""}</span>
      </div>

      <DataTable
        rows={q.data?.items}
        loading={q.isPending}
        fetching={q.isFetching}
        error={q.error}
        rowKey={(r) => r.id}
        onRowClick={setOpen}
        sort={pg.sort}
        onSort={pg.setSort}
        empty="还没有人报名"
        columns={[
          { key: "name", title: "姓名", render: (r) => <span className={`${p.strong} ${p.clip}`}>{r.customer_name || (r.user_id ? `用户 #${r.user_id}` : "—")}</span> },
          { key: "contact", title: "联系方式", render: (r) => <span className={p.clip}>{r.contact_info || "—"}</span> },
          { key: "time", title: "报名时间", width: "7rem", hideBelow: "sm", sortKey: "create_time", render: (r) => <span className={p.small}>{dayjs(r.create_time).format("M月D日 HH:mm")}</span> },
          { key: "status", title: "状态", width: "4.5rem", sortKey: "status", render: (r) => <Chip tone={REG_STATUS[r.status].tone}>{REG_STATUS[r.status].zh}</Chip> },
        ]}
      />
      {q.data && <Pager paging={pg} total={q.data.total} onRefresh={() => q.refetch()} refreshing={q.isFetching} />}
      {open && <RegModal key={open.id} reg={open} eventId={e.id} onClose={() => setOpen(null)} />}
    </>
  );
}

function RegModal({ reg, eventId, onClose }: { reg: Reg; eventId: number; onClose: () => void }) {
  const qc = useQueryClient();
  const [cur, setCur] = useState(reg);
  const [target, setTarget] = useState<RegStatus>(reg.status);
  const [remark, setRemark] = useState(reg.remark ?? "");
  const [stamped, setStamped] = useState(false);
  const options = [cur.status, ...REG_NEXT[cur.status]];

  const m = useMutation({
    mutationFn: async () =>
      (await request<Reg>("updateRegistration", { path: { registration_id: reg.id }, data: { status: target, remark: remark.trim() || (cur.remark ? null : undefined) } })).data,
    onSuccess: (r) => {
      toast(r.status !== cur.status ? `已改为「${REG_STATUS[r.status].zh}」` : "备注已保存");
      setStamped(r.status === "attended" && cur.status !== "attended");
      setCur(r);
      setTarget(r.status);
      qc.invalidateQueries({ queryKey: ["admin", "event-regs", eventId] });
      qc.invalidateQueries({ queryKey: ["admin", "event", eventId] });
      qc.invalidateQueries({ queryKey: ["admin", "events"] });
    },
    onError: (e) => toast(errMsg(e), "err"),
  });
  const changed = target !== cur.status || remark.trim() !== (cur.remark ?? "");

  return (
    <Modal
      open
      onClose={onClose}
      title="报名详情"
      footer={
        <>
          <Button onClick={onClose}>关闭</Button>
          <Button kind="primary" disabled={!changed || m.isPending || remark.length > 255} onClick={() => m.mutate()}>{m.isPending ? "正在保存…" : "保存"}</Button>
        </>
      }
    >
      <Facts
          items={[
            { k: "姓名", v: cur.customer_name || "—" },
            { k: "联系方式", v: cur.contact_info || "—" },
            { k: "报名时间", v: dayjs(cur.create_time).format("YYYY年M月D日 HH:mm") },
            { k: "当前状态", v: <Chip tone={REG_STATUS[cur.status].tone}>{REG_STATUS[cur.status].zh}</Chip> },
            ...(cur.user_id ? [{ k: "关联账号", v: `用户 #${cur.user_id}` }] : []),
          ]}
        />
      <div className={`${p.stack} ${p.stampBox}`} style={{ gap: 6 }} role="group" aria-label="报名状态">
        {cur.status === "attended" && <Stamp className={p.stampCorner} label="已到场" tone="blue" animate={stamped} sub={stamped ? dayjs().format("YYYY.M.D") : undefined} />}
        <span className={p.muted}>报名状态</span>
        <span className={a.choices}>
          {options.map((s) => (
            <button key={s} type="button" className={a.choice} aria-pressed={target === s} onClick={() => setTarget(s)}>{REG_STATUS[s].zh}</button>
          ))}
        </span>
        <span className={p.small}>{options.length === 1 ? "这是最终状态，只能修改备注" : "已到场、未到场为最终状态，保存后不能改回"}</span>
      </div>
      <Field label="备注" hint={`${remark.length} / 255`}>
        <textarea className={inputCls} rows={3} value={remark} aria-invalid={remark.length > 255} onChange={(x) => setRemark(x.target.value)} />
      </Field>
    </Modal>
  );
}

/* ---------------- 现场签到 ---------------- */

function Checkin({ e }: { e: Event }) {
  const qc = useQueryClient();
  const [png, setPng] = useState<string | null>(null);
  const [confirm, setConfirm] = useState<"rotate" | "disable" | null>(null);
  const q = useQuery({
    queryKey: ["admin", "event-checkin", e.id],
    queryFn: async () => (await request<CheckinState>("getEventCheckin", { path: { event_id: e.id } })).data,
    refetchInterval: 15_000,
  });
  const link = q.data?.code
    ? `${window.location.origin}/site/checkin/${e.id}?code=${encodeURIComponent(q.data.code)}`
    : "";

  useEffect(() => {
    if (!link) {
      setPng(null);
      return;
    }
    let alive = true;
    QRCode.toDataURL(link, { width: 240, margin: 2, color: { dark: "#1f3a7a", light: "#fffdf9" } })
      .then((url) => alive && setPng(url))
      .catch(() => alive && setPng(null));
    return () => {
      alive = false;
    };
  }, [link]);

  const m = useMutation({
    mutationFn: async (body: { enabled: boolean; rotate?: boolean }) =>
      (await request<CheckinState>("updateEventCheckin", { path: { event_id: e.id }, data: body })).data,
    onSuccess: (x, body) => {
      qc.setQueryData(["admin", "event-checkin", e.id], x);
      setConfirm(null);
      toast(body.rotate ? "已重新生成签到码，旧二维码失效" : x.enabled ? "签到已开启" : "签到已关闭");
    },
    onError: (err) => toast(errMsg(err), "err"),
  });

  if (q.isPending) return <Skeleton h={200} />;
  if (q.isError) return <BoardState code="加载失败" title="签到设置暂时取不到" hint="请稍后重试。" />;
  const s = q.data;

  const download = () => {
    if (!png) return;
    const a = document.createElement("a");
    a.href = png;
    a.download = `checkin-event-${e.id}.png`;
    a.click();
  };

  return (
    <>
      <div className={a.counts}>
        <div>
          <small>已签到</small>
          <SplitFlap text={String(s.attended_count)} size="sm" tone={s.enabled ? "accent" : "light"} />
        </div>
        <div>
          <small>已报名</small>
          <SplitFlap text={String(e.current_participants ?? 0)} size="sm" />
        </div>
        <span className={a.checkinState}>
          <Chip tone={s.enabled ? "green" : "muted"}>{s.enabled ? "签到开放中" : "签到已关闭"}</Chip>
          <span className={a.checkinHint}>每 15 秒刷新签到人数</span>
        </span>
      </div>

      <div className={a.checkinPanel} data-off={!s.enabled || undefined}>
        {png ? (
          <img className={a.qr} src={png} alt="活动签到二维码" width={220} height={220} />
        ) : (
          <span className={a.qrEmpty}>{s.code ? "二维码生成中…" : "开启签到后自动生成二维码"}</span>
        )}
        <div className={a.checkinSide}>
          {s.code ? (
            <>
              <div className={a.linkBox}>
                <span className={a.linkLabel}>签到链接</span>
                <code className={a.link}>{link}</code>
              </div>
              <p className={a.checkinHint}>
                {s.enabled
                  ? "把二维码打印出来放在签到台，访客用手机扫码，填报名时的手机号或微信即可签到。签到时间从活动开始前 2 小时开始。"
                  : "签到已关闭，访客扫码会看到「签到未开启」。重新开启后，原有二维码继续有效。"}
              </p>
              <div className={a.checkinOps}>
                <Button size="sm" onClick={download} disabled={!png}>下载二维码</Button>
                <Button size="sm" onClick={() => window.open(link, "_blank", "noopener")}>预览签到页</Button>
                <Button
                  size="sm"
                  onClick={async () => {
                    try {
                      await navigator.clipboard.writeText(link);
                      toast("签到链接已复制");
                    } catch {
                      toast("浏览器不允许复制，请手动选择链接", "err");
                    }
                  }}
                >
                  复制链接
                </Button>
                <Button size="sm" onClick={() => setConfirm("rotate")}>重新生成签到码</Button>
                {s.enabled
                  ? <Button size="sm" kind="danger" onClick={() => setConfirm("disable")}>关闭签到</Button>
                  : <Button size="sm" kind="primary" disabled={m.isPending} onClick={() => m.mutate({ enabled: true })}>开启签到</Button>}
              </div>
            </>
          ) : (
            <>
              <p className={a.checkinHint}>开启后会自动生成随机签到码，二维码和链接在此展示；活动开始前 2 小时到结束时间可以签到。</p>
              <div className={a.checkinOps}>
                <Button kind="primary" disabled={m.isPending} onClick={() => m.mutate({ enabled: true })}>
                  {m.isPending ? "正在开启…" : "开启签到"}
                </Button>
              </div>
            </>
          )}
        </div>
      </div>

      <Modal
        open={confirm !== null}
        onClose={() => !m.isPending && setConfirm(null)}
        title={confirm === "rotate" ? "重新生成签到码" : "关闭签到"}
        footer={
          <>
            <Button disabled={m.isPending} onClick={() => setConfirm(null)}>再想想</Button>
            <Button
              kind={confirm === "rotate" ? "primary" : "danger"}
              disabled={m.isPending}
              onClick={() => m.mutate(confirm === "rotate" ? { enabled: true, rotate: true } : { enabled: false })}
            >
              {m.isPending ? "正在保存…" : confirm === "rotate" ? "确认重新生成" : "确认关闭签到"}
            </Button>
          </>
        }
      >
        <p style={{ margin: 0 }}>
          {confirm === "rotate"
            ? "重新生成后，已经打印或发出的旧二维码立即失效，现场需要换成新码。"
            : "关闭后访客扫码会看到「签到未开启」，已签到记录不受影响。"}
        </p>
      </Modal>
    </>
  );
}
