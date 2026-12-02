import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useNavigate, useOutletContext } from "react-router-dom";
import { request } from "../../shared/api-client";
import { dayjs } from "../../shared/format";
import { GENDER, LEAD_STATUS, SOURCE, useStaffNames } from "../../shared/labels";
import type { Page, S } from "../../shared/types";
import { Button, Chip, DataTable, Drawer, errMsg, Field, fileInputCls, FormGrid, inputCls, PageHead, Pager, Search, Segmented, Select, toast, Toolbar, usePaging, type Column } from "../../shared/ui/kit";
import p from "../../shared/ui/page.module.css";
import { judgeError } from "./assessment";

import type { Me } from "../../shared/auth";

type Lead = S["Lead"];
type Tab = "mine" | "pool" | "assessed" | "lost";

const TABS: Record<Tab, { label: string; empty: string }> = {
  mine: { label: "新线索", empty: "没有待处理的新线索" },
  pool: { label: "待认领", empty: "公共池里没有可认领的线索" },
  assessed: { label: "已研判", empty: "还没有已研判的线索" },
  lost: { label: "已流失", empty: "还没有流失的线索" },
};

const intent = (l: Lead) => [l.intended_country, l.intended_major].filter(Boolean).join(" · ") || "未定";

/** 批量研判用的线索文本，和线索详情发起研判时预填的字段保持一致。 */
function leadProfileText(l: Lead) {
  return [
    ["姓名", l.customer_name],
    ["联系方式", l.contact_info],
    ["性别", l.gender ? GENDER[l.gender] : ""],
    ["年龄", l.age],
    ["学历", l.education_level],
    ["意向国家", l.intended_country],
    ["意向专业", l.intended_major],
    ["背景档案", l.background_info],
  ].filter(([, v]) => v != null && v !== "").map(([k, v]) => `${k}：${v}`).join("\n");
}

type BatchState = "waiting" | "running" | "ok" | "error";
type BatchOutcome = { okIds: number[]; failedIds: number[] };
const BATCH_LIMIT = 20;

/** 客户经营 · 线索管理：待认领、我的新线索与已流失。 */
export function Component() {
  const nav = useNavigate();
  const me = useOutletContext<Me>();
  const qc = useQueryClient();
  const canClaim = me.user_type === "employee" && (me.role_code !== "manager" || !!me.department);
  const { name } = useStaffNames();
  const [tab, setTab] = useState<Tab>("mine");
  const [keyword, setKeyword] = useState("");
  const pg = usePaging(`employee.leads.${tab}`);
  const [creating, setCreating] = useState(false);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [batching, setBatching] = useState(false);
  useEffect(() => { setSelected(new Set()); }, [tab, keyword, pg.page, pg.pageSize, pg.sort]);
  const openLead = (leadId: number) => nav(`/employee/leads/${leadId}`, { state: { back: "/employee/leads" } });

  const list = useQuery({
    queryKey: ["leads", "leads", tab, keyword, pg.params],
    placeholderData: keepPreviousData,
    queryFn: async () => (await request<Page<Lead>>("listLeads", {
      params: tab === "pool"
        ? { pool: true, keyword: keyword || undefined, ...pg.params }
        : { status: tab === "lost" ? "lost" : tab === "assessed" ? "qualified" : "new", keyword: keyword || undefined, ...pg.params },
    })).data,
  });
  const rows = list.data?.items ?? [];
  const allSelected = rows.length > 0 && rows.every((r) => selected.has(r.id));
  const selectedLeads = rows.filter((r) => selected.has(r.id));
  const toggle = (id: number) => {
    if (!selected.has(id) && selected.size >= BATCH_LIMIT) {
      toast(`一次最多研判 ${BATCH_LIMIT} 条`, "err");
      return;
    }
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id); else next.add(id);
      return next;
    });
  };
  const toggleAll = () => {
    if (allSelected) {
      setSelected(new Set());
      return;
    }
    if (rows.length > BATCH_LIMIT) toast(`一次最多研判 ${BATCH_LIMIT} 条，已选择前 ${BATCH_LIMIT} 条`);
    setSelected(new Set(rows.slice(0, BATCH_LIMIT).map((r) => r.id)));
  };
  const closeBatch = (outcome: BatchOutcome | null) => {
    setBatching(false);
    if (!outcome) return;
    setSelected(new Set(outcome.failedIds));
    if (outcome.okIds.length === 0) return;
    toast(`批量研判完成：成功 ${outcome.okIds.length} 条${outcome.failedIds.length ? `，失败 ${outcome.failedIds.length} 条` : ""}`);
    qc.invalidateQueries({ queryKey: ["leads"] });
    qc.invalidateQueries({ queryKey: ["profiles"] });
    qc.invalidateQueries({ queryKey: ["lead"] });
    qc.invalidateQueries({ queryKey: ["today"] });
    qc.invalidateQueries({ queryKey: ["todos"] });
  };

  const claim = useMutation({
    mutationFn: (id: number) => request("claimLead", { path: { lead_id: id } }),
    onSuccess: (_, id) => { toast("已认领"); openLead(id); },
    onError: (e) => toast(errMsg(e), "err"),
    onSettled: () => qc.invalidateQueries({ queryKey: ["leads"] }),
  });

  const columns: Column<Lead>[] = [
    { key: "name", sortKey: "create_time", title: "客户", width: "minmax(0, 1.1fr)", render: (r) => (
      <span>
        <span className={p.strong}>{r.customer_name}</span>
        <span className={p.small + " " + p.clip}>{r.contact_info || "—"}</span>
      </span>
    ) },
    { key: "intent", title: "意向", width: "minmax(0, 1fr)", render: (r) => <span className={p.clip}>{intent(r)}</span> },
    { key: "bg", title: "背景", hideBelow: "md", render: (r) => (
      <span className={p.clip}>{[r.education_level, r.age ? `${r.age} 岁` : "", r.gender ? GENDER[r.gender] : ""].filter(Boolean).join(" · ") || "—"}</span>
    ) },
    { key: "src", title: "来源", width: "6rem", hideBelow: "md", render: (r) => SOURCE[r.source_channel ?? ""] ?? r.source_channel ?? "—" },
    { key: "created", title: "进入时间", width: "5.5rem", hideBelow: "sm", render: (r) => <span className={p.small}>{dayjs(r.create_time).format("M月D日")}</span> },
    { key: "wait", title: "等待", width: "4rem", render: (r) => <span className={p.small}>{dayjs().diff(dayjs(r.create_time), "day")} 天</span> },
  ];
  if (tab === "mine") {
    columns.unshift({
      key: "select",
      title: <input type="checkbox" checked={allSelected} disabled={rows.length === 0} onChange={toggleAll} aria-label="选择本页全部新线索" />,
      width: "2rem",
      render: (r) => (
        <input type="checkbox" checked={selected.has(r.id)} onChange={() => toggle(r.id)}
          onClick={(e) => e.stopPropagation()} aria-label={`选择 ${r.customer_name}`} />
      ),
    });
  }
  if (tab === "pool") {
    columns.push({ key: "owner", title: "认领", width: "5rem", render: (r) => canClaim
      ? <Button disabled={claim.isPending} onClick={() => claim.mutate(r.id)}>认领</Button>
      : <span className={p.small}>待认领</span> });
  } else if (tab === "assessed") {
    columns.push({ key: "owner", title: "负责人", width: "5.5rem", render: (r) => name(r.owner_employee_id) });
    columns.push({ key: "next", title: "下一动作", width: "7rem", render: () => (
      <Button size="sm" onClick={(e) => { e.stopPropagation(); nav("/employee/follow-ups"); }}>去沟通</Button>
    ) });
  } else if (tab === "lost") {
    columns.push({ key: "owner", title: "负责人", width: "5.5rem", render: (r) => name(r.owner_employee_id) });
    columns.push({ key: "lost", title: "流失原因", render: (r) => <span className={p.clip}>{r.lost_reason || "—"}</span> });
  } else {
    columns.push({ key: "owner", title: "负责人", width: "5.5rem", render: (r) => name(r.owner_employee_id) });
  }

  return (
    <div className={p.page}>
      <PageHead
        title="线索管理"
        sub="新线索的认领、研判与流失处理；新建客户时可同时发起研判。"
        actions={<Button kind="accent" onClick={() => setCreating(true)}>新建客户</Button>}
      />
      <Toolbar>
        <Segmented<Tab> value={tab} onChange={(next) => { setTab(next); pg.reset(); }} options={(Object.keys(TABS) as Tab[]).map((k) => ({ value: k, label: TABS[k].label }))} />
        <Search value={keyword} onChange={(v) => { setKeyword(v); pg.reset(); }} placeholder="搜索姓名或联系方式" />
        {tab === "mine" && (
          <>
            <Button kind="accent" disabled={selected.size === 0} onClick={() => setBatching(true)}>
              批量研判{selected.size > 0 ? `（${selected.size}）` : ""}
            </Button>
            {selected.size > 0 && <Button onClick={() => setSelected(new Set())}>清除选择</Button>}
          </>
        )}
      </Toolbar>

      <DataTable
        rows={list.data?.items}
        loading={list.isPending}
        fetching={list.isFetching}
        error={list.error}
        rowKey={(r) => r.id}
        onRowClick={tab === "pool" ? undefined : (r) => openLead(r.id)}
        sort={pg.sort}
        onSort={pg.setSort}
        empty={TABS[tab].empty}
        columns={columns}
        mobileCard={(r) => (
          <>
            <div className={p.spread}>
              <span className={p.row}>
                {tab === "mine" && (
                  <input type="checkbox" checked={selected.has(r.id)} onChange={() => toggle(r.id)}
                    onClick={(e) => e.stopPropagation()} aria-label={`选择 ${r.customer_name}`} />
                )}
                <span className={p.strong}>{r.customer_name}</span>
              </span>
              {tab === "lost" ? <Chip tone={LEAD_STATUS.lost.tone}>已流失</Chip>
                : tab === "assessed" ? <Chip tone={LEAD_STATUS.qualified.tone}>已研判</Chip>
                : <span className={p.small}>{dayjs().diff(dayjs(r.create_time), "day")} 天未处理</span>}
            </div>
            <span className={p.small}>{r.contact_info || "未留联系方式"} · {intent(r)}</span>
            {tab === "pool" ? (
              canClaim
                ? <Button size="sm" disabled={claim.isPending} onClick={() => claim.mutate(r.id)}>认领</Button>
                : <span className={p.small}>待认领</span>
            ) : tab === "assessed" ? (
              <span className={p.spread}>
                <span className={p.small}>负责人 {name(r.owner_employee_id)}</span>
                <Button size="sm" onClick={(e) => { e.stopPropagation(); nav("/employee/follow-ups"); }}>去沟通</Button>
              </span>
            ) : tab === "lost" ? (
              <span className={p.small}>负责人 {name(r.owner_employee_id)} · {r.lost_reason || "未填写原因"}</span>
            ) : (
              <span className={p.small}>负责人 {name(r.owner_employee_id)}</span>
            )}
          </>
        )}
      />
      {list.data && <Pager paging={pg} total={list.data.total} onRefresh={() => list.refetch()} refreshing={list.isFetching} />}

      <BatchAssess open={batching} leads={selectedLeads} onClose={closeBatch} />
      <CreateLead open={creating} onClose={() => setCreating(false)} onCreated={(l) => openLead(l.id)} />
    </div>
  );
}

function BatchAssess({ open, leads, onClose }: {
  open: boolean;
  leads: Lead[];
  onClose: (outcome: BatchOutcome | null) => void;
}) {
  const [results, setResults] = useState<Record<number, { state: BatchState; message?: string }>>({});
  const [running, setRunning] = useState(false);
  const [finished, setFinished] = useState(false);
  const leadsKey = leads.map((l) => l.id).join(",");

  useEffect(() => {
    if (!open) return;
    const initial = Object.fromEntries(
      leads.map((l) => [l.id, { state: "waiting" as BatchState }]),
    ) as Record<number, { state: BatchState }>;
    setResults(initial);
    setRunning(false);
    setFinished(false);
  }, [open, leadsKey]);

  const setResult = (id: number, value: { state: BatchState; message?: string }) =>
    setResults((prev) => ({ ...prev, [id]: value }));

  const start = async () => {
    setRunning(true);
    setFinished(false);
    let cursor = 0;
    const worker = async () => {
      while (cursor < leads.length) {
        const lead = leads[cursor++];
        setResult(lead.id, { state: "running" });
        try {
          await request<S["Profile"]>("evaluateProfile", {
            data: { source_type: "text", content: leadProfileText(lead), lead_id: lead.id },
          });
          setResult(lead.id, { state: "ok" });
        } catch (e) {
          setResult(lead.id, { state: "error", message: errMsg(e) });
        }
      }
    };
    await Promise.all([worker(), worker()]);
    setRunning(false);
    setFinished(true);
  };

  const okIds = leads.filter((l) => results[l.id]?.state === "ok").map((l) => l.id);
  const failedIds = leads.filter((l) => results[l.id]?.state === "error").map((l) => l.id);
  const done = okIds.length + failedIds.length;
  const close = (outcome: BatchOutcome | null) => { if (!running) onClose(outcome); };

  return (
    <Drawer
      open={open}
      onClose={() => close(finished ? { okIds, failedIds } : null)}
      title="批量研判"
      sub={running ? "正在调用研判服务，请保持页面打开。" : "逐条使用线索现有资料发起研判。"}
      footer={finished ? (
        <Button kind="primary" onClick={() => close({ okIds, failedIds })}>完成</Button>
      ) : (
        <>
          <Button onClick={() => close(null)} disabled={running}>取消</Button>
          <Button kind="primary" disabled={running || leads.length === 0} onClick={start}>
            {running ? `研判中… ${done}/${leads.length}` : `开始研判 ${leads.length} 条`}
          </Button>
        </>
      )}
    >
      <div className={p.stack}>
        <p className={p.small} style={{ margin: 0 }}>
          {finished
            ? `成功 ${okIds.length} 条，失败 ${failedIds.length} 条。失败的线索会保留选中，可以重试。`
            : "成功后线索从「新线索」进入「已研判」；失败不会改变状态。"}
        </p>
        {leads.map((lead) => {
          const state = results[lead.id]?.state ?? "waiting";
          const message = results[lead.id]?.message;
          return (
            <div key={lead.id} className={p.spread} style={{ borderTop: "1px solid var(--line)", paddingTop: 10 }}>
              <span className={p.stack} style={{ gap: 2 }}>
                <b>{lead.customer_name}</b>
                <span className={p.small}>{lead.contact_info || "未留联系方式"} · {intent(lead)}</span>
              </span>
              <span className={p.row}>
                {message && <span className={p.small} style={{ color: "var(--red)" }}>{message}</span>}
                <Chip tone={state === "ok" ? "green" : state === "error" ? "red" : state === "running" ? "navy" : "muted"}>
                  {state === "ok" ? "已研判" : state === "error" ? "失败" : state === "running" ? "研判中" : "等待"}
                </Chip>
              </span>
            </div>
          );
        })}
      </div>
    </Drawer>
  );
}

const EMPTY = {
  customer_name: "",
  contact_info: "",
  gender: "" as "" | "M" | "F" | "U",
  age: "",
  education_level: "",
  intended_country: "",
  intended_major: "",
  source_channel: "",
  background_info: "",
  remark: "",
  owner_employee_id: "",
};

const ASSESS_TEXT_LIMIT = 65000;
const ASSESS_FILE_LIMIT = 10 * 1024 * 1024;

function draftProfileText(f: typeof EMPTY) {
  return [
    ["姓名", f.customer_name.trim()],
    ["联系方式", f.contact_info.trim()],
    ["性别", f.gender ? GENDER[f.gender] : ""],
    ["年龄", f.age],
    ["学历", f.education_level.trim()],
    ["意向国家", f.intended_country.trim()],
    ["意向专业", f.intended_major.trim()],
    ["背景档案", f.background_info.trim()],
  ].filter(([, v]) => v != null && v !== "").map(([k, v]) => `${k}：${v}`).join("\n");
}

function CreateLead({ open, onClose, onCreated }: { open: boolean; onClose: () => void; onCreated: (l: Lead) => void }) {
  const qc = useQueryClient();
  const { list } = useStaffNames();
  const [f, setF] = useState(EMPTY);
  const [assessMode, setAssessMode] = useState<"text" | "file">("text");
  const [assessText, setAssessText] = useState("");
  const [assessFile, setAssessFile] = useState<File | null>(null);
  const [stage, setStage] = useState<"idle" | "creating" | "assessing">("idle");
  const set = (k: keyof typeof EMPTY) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });

  const pick = (e: { target: HTMLInputElement }) => {
    const chosen = e.target.files?.[0] ?? null;
    e.target.value = "";
    if (!chosen) {
      setAssessFile(null);
      return;
    }
    if (!/\.(pdf|docx|xlsx)$/i.test(chosen.name)) {
      setAssessFile(null);
      toast("只支持 PDF / Word / Excel", "err");
      return;
    }
    if (chosen.size > ASSESS_FILE_LIMIT) {
      setAssessFile(null);
      toast("文件超过 10MB", "err");
      return;
    }
    setAssessFile(chosen);
  };

  const m = useMutation({
    mutationFn: async (action: "save" | "assess") => {
      const body: S["LeadCreateRequest"] = { customer_name: f.customer_name.trim() };
      if (f.contact_info) body.contact_info = f.contact_info.trim();
      if (f.gender) body.gender = f.gender;
      if (f.age) body.age = Number(f.age);
      for (const k of ["education_level", "intended_country", "intended_major", "source_channel", "background_info", "remark"] as const) {
        if (f[k].trim()) body[k] = f[k].trim();
      }
      if (f.owner_employee_id) body.owner_employee_id = Number(f.owner_employee_id);

      setStage("creating");
      const lead = (await request<Lead>("createLead", { data: body })).data;
      if (action === "save") return { lead, profile: null, assessError: null };

      setStage("assessing");
      try {
        let req: S["ProfileEvaluateRequest"];
        if (assessMode === "file" && assessFile) {
          const form = new FormData();
          form.append("file", assessFile);
          const uploaded = (await request<S["FileRef"]>("uploadFile", { data: form })).data;
          req = { source_type: "file", file_id: uploaded.file_id, lead_id: lead.id };
        } else {
          req = { source_type: "text", content: assessText.trim() || draftProfileText(f), lead_id: lead.id };
        }
        const profile = (await request<S["Profile"]>("evaluateProfile", { data: req })).data;
        return { lead, profile, assessError: null };
      } catch (e) {
        return { lead, profile: null, assessError: judgeError(e) };
      }
    },
    onSuccess: (result) => {
      qc.invalidateQueries({ queryKey: ["leads"] });
      qc.invalidateQueries({ queryKey: ["profiles"] });
      qc.invalidateQueries({ queryKey: ["today"] });
      qc.invalidateQueries({ queryKey: ["todos"] });
      if (result.assessError) toast(`线索已创建，但研判失败：${result.assessError}`, "err");
      else if (result.profile) toast("线索已创建并完成研判");
      else toast("线索已创建");
      setF(EMPTY);
      setAssessText("");
      setAssessFile(null);
      setAssessMode("text");
      onClose();
      onCreated(result.lead);
    },
    onError: (e) => toast(errMsg(e), "err"),
    onSettled: () => setStage("idle"),
  });

  const assessOver = assessText.length > ASSESS_TEXT_LIMIT;
  const cannotAssess = m.isPending || !f.customer_name.trim() || assessOver || (assessMode === "file" && !assessFile);
  const assessButton = stage === "creating" ? "创建中…" : stage === "assessing" ? "研判中…" : "保存并研判";

  return (
    <Drawer
      open={open}
      onClose={onClose}
      title="新建客户"
      sub="先创建线索；可以同时用上方信息或补充材料发起研判。"
      footer={
        <>
          <Button onClick={onClose} disabled={m.isPending}>取消</Button>
          <Button onClick={() => m.mutate("save")} disabled={!f.customer_name.trim() || m.isPending}>只保存线索</Button>
          <Button kind="primary" disabled={cannotAssess} onClick={() => m.mutate("assess")}>
            {assessButton}
          </Button>
        </>
      }
    >
      <FormGrid>
        <Field label="客户姓名 *"><input className={inputCls} maxLength={64} value={f.customer_name} onChange={set("customer_name")} /></Field>
        <Field label="手机或微信"><input className={inputCls} maxLength={128} value={f.contact_info} onChange={set("contact_info")} /></Field>
        <Field label="性别">
          <Select value={f.gender} onChange={set("gender")}>
            <option value="">未填写</option>
            <option value="M">男</option>
            <option value="F">女</option>
            <option value="U">未知</option>
          </Select>
        </Field>
        <Field label="年龄"><input className={inputCls} type="number" min={1} max={99} value={f.age} onChange={set("age")} /></Field>
        <Field label="学历"><input className={inputCls} placeholder="如：高二在读、大专" value={f.education_level} onChange={set("education_level")} /></Field>
        <Field label="来源渠道"><input className={inputCls} placeholder="如：转介绍、抖音" value={f.source_channel} onChange={set("source_channel")} /></Field>
        <Field label="意向国家"><input className={inputCls} placeholder="如：新加坡、德国" value={f.intended_country} onChange={set("intended_country")} /></Field>
        <Field label="意向专业"><input className={inputCls} value={f.intended_major} onChange={set("intended_major")} /></Field>
        <Field label="负责人" hint="默认由录入人跟进。" span={2}>
          <Select value={f.owner_employee_id} onChange={set("owner_employee_id")}>
            <option value="">由我跟进</option>
            {list.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
          </Select>
        </Field>
        <Field label="背景信息" span={2}><textarea className={inputCls} rows={3} value={f.background_info} onChange={set("background_info")} /></Field>
        <Field label="备注" span={2}><textarea className={inputCls} rows={2} value={f.remark} onChange={set("remark")} /></Field>
      </FormGrid>

      <div className={p.stack}>
        <div className={p.spread}>
          <span className={p.muted}>研判资料</span>
          <span className={p.small}>留空则使用上方客户信息研判</span>
        </div>
        <Segmented<"text" | "file">
          value={assessMode}
          onChange={setAssessMode}
          options={[{ value: "text", label: "粘贴文本" }, { value: "file", label: "上传文件" }]}
        />
        {assessMode === "text" ? (
          <Field label="补充资料" hint="可粘贴简历、聊天记录或补充说明；最多 65000 字。">
            <textarea className={inputCls} rows={5} value={assessText} onChange={(e) => setAssessText(e.target.value)} />
            <span className={p.small} style={{ color: assessOver ? "var(--red)" : undefined }}>
              {assessText.length} / {ASSESS_TEXT_LIMIT}
            </span>
          </Field>
        ) : (
          <Field label="简历或客户资料" hint="支持 PDF / Word / Excel，单个文件不超过 10MB。">
            <input className={`${inputCls} ${fileInputCls}`} type="file" accept=".pdf,.docx,.xlsx" onChange={pick} />
            {assessFile && <span className={p.small}>{assessFile.name} · {(assessFile.size / 1024 / 1024).toFixed(1)} MB</span>}
          </Field>
        )}
      </div>
    </Drawer>
  );
}
