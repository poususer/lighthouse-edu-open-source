import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { request } from "../../shared/api-client";
import { dayjs } from "../../shared/format";
import { CONTRACT_AI_STATE, FOLLOW_TYPE, LEAD_STATUS, useStaffNames } from "../../shared/labels";
import type { Page, S } from "../../shared/types";
import { Button, Chip, DataTable, Drawer, errMsg, Field, FormGrid, inputCls, PageHead, Pager, Search, Segmented, toast, Toolbar, usePaging, type Column } from "../../shared/ui/kit";
import p from "../../shared/ui/page.module.css";

type Lead = S["Lead"];
type Pending = S["PendingContract"];
type Tab = "active" | "submitted";
type FollowType = NonNullable<S["FollowUp"]["follow_type"]>;

const TABS: Record<Tab, string> = { active: "跟进中", submitted: "已提交合同" };
const STAGE: Record<"qualified" | "contacting", string> = { qualified: "待沟通", contacting: "沟通中" };
const EMPTY_FOLLOW = { follow_type: "phone" as FollowType, content: "", next_plan: "" };

const intent = (l: Lead) => [l.intended_country, l.intended_major].filter(Boolean).join(" · ") || "未定";
const daysSince = (l: Lead) => dayjs().diff(dayjs(l.last_contact_time ?? l.create_time), "day");

/** 客户经营 · 沟通跟进：已研判未提交合同的客户，以及已提交合同只读进度。 */
export function Component() {
  const nav = useNavigate();
  const qc = useQueryClient();
  const { name } = useStaffNames();
  const [tab, setTab] = useState<Tab>("active");
  const [keyword, setKeyword] = useState("");
  const [following, setFollowing] = useState<Lead | null>(null);
  const pg = usePaging(`employee.follow-ups.${tab}`);
  const openLead = (leadId: number) => nav(`/employee/leads/${leadId}`, { state: { back: "/employee/follow-ups" } });
  const start = useMutation({
    mutationFn: async (leadId: number) =>
      (await request<S["Lead"]>("startLeadCommunication", { path: { lead_id: leadId } })).data,
    onSuccess: () => {
      toast("已进入正式沟通");
      qc.invalidateQueries({ queryKey: ["leads"] });
      qc.invalidateQueries({ queryKey: ["lead"] });
      qc.invalidateQueries({ queryKey: ["today"] });
      qc.invalidateQueries({ queryKey: ["todos"] });
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  const list = useQuery({
    queryKey: ["leads", "follow-ups", tab, keyword, pg.params],
    enabled: tab !== "submitted",
    placeholderData: keepPreviousData,
    queryFn: async () => (await request<Page<Lead>>("listLeads", {
      params: {
        statuses: "qualified,contacting",
        has_pending_contract: false,
        keyword: keyword || undefined,
        ...pg.params,
      },
    })).data,
  });
  const pending = useQuery({
    queryKey: ["pending-contracts"],
    enabled: tab === "submitted",
    queryFn: async () => (await request<S["PendingContractList"]>("listPendingContracts")).data.items,
  });

  const columns: Column<Lead>[] = [
    { key: "name", sortKey: "create_time", title: "客户", width: "minmax(0, 1.1fr)", render: (r) => (
      <span>
        <span className={p.strong}>{r.customer_name}</span>
        <span className={p.small + " " + p.clip}>{r.contact_info || "—"}</span>
      </span>
    ) },
    { key: "intent", title: "意向", width: "minmax(0, 1fr)", render: (r) => <span className={p.clip}>{intent(r)}</span> },
    { key: "stage", title: "阶段", width: "5rem", render: (r) => (
      <Chip tone={LEAD_STATUS[r.status].tone}>{STAGE[r.status as keyof typeof STAGE] ?? LEAD_STATUS[r.status].zh}</Chip>
    ) },
    { key: "owner", title: "负责人", width: "5.5rem", render: (r) => name(r.owner_employee_id) },
    { key: "last", sortKey: "last_contact_time", title: "最近联系", width: "5.5rem", render: (r) => (
      <span className={p.small}>{r.last_contact_time ? dayjs(r.last_contact_time).format("M月D日") : "未联系"}</span>
    ) },
    { key: "idle", title: "未联系", width: "4.5rem", render: (r) => <span className={p.small}>{daysSince(r)} 天</span> },
    { key: "action", title: "下一动作", width: "11rem", render: (r) => (
      <span className={p.row} style={{ gap: 6 }}>
        <Button size="sm" onClick={(e) => { e.stopPropagation(); setFollowing(r); }}>写跟进</Button>
        {r.status === "qualified" && (
          <Button size="sm" kind="accent" disabled={start.isPending}
            onClick={(e) => { e.stopPropagation(); start.mutate(r.id); }}>开始沟通</Button>
        )}
      </span>
    ) },
  ];
  const pendingColumns: Column<Pending>[] = [
    { key: "name", title: "客户", width: "minmax(0, 1fr)", render: (r) => <span className={p.strong}>{r.customer_name}</span> },
    { key: "file", title: "合同文件", width: "minmax(0, 1.2fr)", render: (r) => <span className={p.clip}>{r.file_name ?? r.file_id}</span> },
    { key: "time", title: "提交时间", width: "6rem", render: (r) => <span className={p.small}>{dayjs(r.submit_time).format("M月D日 HH:mm")}</span> },
    { key: "ai", title: "AI 结论", width: "7rem", render: (r) => <span className={p.small}>{CONTRACT_AI_STATE[r.ai_state]}</span> },
    { key: "issues", title: "问题", width: "4rem", align: "right", render: (r) => <span className={p.small}>{(r.ai_issues ?? []).length} 项</span> },
  ];

  return (
    <div className={p.page}>
      <PageHead
        title="沟通跟进"
        sub="所有已研判且未提交合同的客户；写跟进只记录接触，开始正式沟通需要单独操作。"
      />
      <Toolbar>
        <Segmented<Tab> value={tab} onChange={(next) => { setTab(next); pg.reset(); }} options={(Object.keys(TABS) as Tab[]).map((k) => ({ value: k, label: TABS[k] }))} />
        {tab !== "submitted" && <Search value={keyword} onChange={(v) => { setKeyword(v); pg.reset(); }} placeholder="搜索姓名或联系方式" />}
      </Toolbar>

      {tab !== "submitted" ? (
        <>
          <DataTable
            rows={list.data?.items}
            loading={list.isPending}
            fetching={list.isFetching}
            error={list.error}
            rowKey={(r) => r.id}
            onRowClick={(r) => openLead(r.id)}
            sort={pg.sort}
            onSort={pg.setSort}
            empty="没有跟进中的客户"
            columns={columns}
            mobileCard={(r) => (
              <>
                <div className={p.spread}>
                  <span className={p.strong}>{r.customer_name}</span>
                  <Chip tone={LEAD_STATUS[r.status].tone}>{STAGE[r.status as keyof typeof STAGE] ?? LEAD_STATUS[r.status].zh}</Chip>
                </div>
                <span className={p.small}>{r.contact_info || "未留联系方式"} · {intent(r)}</span>
                <span className={p.small}>负责人 {name(r.owner_employee_id)} · 最近联系 {r.last_contact_time ? dayjs(r.last_contact_time).format("M月D日") : "未联系"} · {daysSince(r)} 天未联系</span>
                <span className={p.row} style={{ gap: 6 }}>
                  <Button size="sm" onClick={(e) => { e.stopPropagation(); setFollowing(r); }}>写跟进</Button>
                  {r.status === "qualified" && (
                    <Button size="sm" kind="accent" disabled={start.isPending}
                      onClick={(e) => { e.stopPropagation(); start.mutate(r.id); }}>开始沟通</Button>
                  )}
                </span>
              </>
            )}
          />
          {list.data && <Pager paging={pg} total={list.data.total} onRefresh={() => list.refetch()} refreshing={list.isFetching} />}
        </>
      ) : (
        <DataTable
          rows={pending.data}
          loading={pending.isPending}
          fetching={pending.isFetching}
          error={pending.error}
          rowKey={(r) => r.id}
          onRowClick={(r) => openLead(r.lead_id)}
          empty="没有待复核的合同"
          columns={pendingColumns}
          mobileCard={(r) => (
            <>
              <div className={p.spread}>
                <span className={p.strong}>{r.customer_name}</span>
                <span className={p.small}>{CONTRACT_AI_STATE[r.ai_state]}</span>
              </div>
              <span className={p.small}>{r.file_name ?? "合同文件"} · {(r.ai_issues ?? []).length} 项问题</span>
              <span className={p.small}>{dayjs(r.submit_time).format("M月D日 HH:mm")} 提交</span>
            </>
          )}
        />
      )}

      <FollowUpDrawer lead={following} onClose={() => setFollowing(null)} />
    </div>
  );
}

function FollowUpDrawer({ lead, onClose }: { lead: Lead | null; onClose: () => void }) {
  const qc = useQueryClient();
  const [f, setF] = useState(EMPTY_FOLLOW);
  useEffect(() => {
    if (lead) setF(EMPTY_FOLLOW);
  }, [lead?.id]);
  const m = useMutation({
    mutationFn: async () => (await request<S["FollowUp"]>("addFollowUp", {
      path: { lead_id: lead!.id },
      data: {
        follow_type: f.follow_type,
        content: f.content.trim(),
        next_plan: f.next_plan.trim() || undefined,
      },
    })).data,
    onSuccess: () => {
      toast("跟进记录已添加");
      qc.invalidateQueries({ queryKey: ["leads"] });
      qc.invalidateQueries({ queryKey: ["lead"] });
      qc.invalidateQueries({ queryKey: ["today"] });
      onClose();
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  return (
    <Drawer
      open={lead != null}
      onClose={onClose}
      title={lead ? `写跟进 · ${lead.customer_name}` : "写跟进"}
      sub="记录本次接触；不会改变线索阶段。"
      footer={
        <>
          <Button onClick={onClose}>取消</Button>
          <Button kind="primary" disabled={!f.content.trim() || m.isPending} onClick={() => m.mutate()}>
            {m.isPending ? "保存中…" : "保存跟进"}
          </Button>
        </>
      }
    >
      <FormGrid>
        <Field label="方式">
          <select className={inputCls} value={f.follow_type} onChange={(e) => setF({ ...f, follow_type: e.target.value as FollowType })}>
            {(Object.keys(FOLLOW_TYPE) as FollowType[]).map((k) => <option key={k} value={k}>{FOLLOW_TYPE[k]}</option>)}
          </select>
        </Field>
        <Field label="下一步计划">
          <input className={inputCls} maxLength={255} value={f.next_plan} onChange={(e) => setF({ ...f, next_plan: e.target.value })} />
        </Field>
        <Field label="沟通内容 *" span={2}>
          <textarea className={inputCls} rows={4} value={f.content} onChange={(e) => setF({ ...f, content: e.target.value })} />
        </Field>
      </FormGrid>
    </Drawer>
  );
}
