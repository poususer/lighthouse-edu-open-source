import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { request } from "../../shared/api-client";
import { dayjs } from "../../shared/format";
import { CONTRACT_AI_STATE, useStaffNames } from "../../shared/labels";
import type { Page, S } from "../../shared/types";
import { Button, Card, Chip, DataTable, errMsg, Facts, Field, inputCls, Modal, PageHead, Pager, Search, Segmented, toast, Toolbar, usePaging, type Column } from "../../shared/ui/kit";
import p from "../../shared/ui/page.module.css";
import css from "./employee.module.css";

type Contract = S["PendingContract"];
type Lead = S["Lead"];
type Tab = "open" | "done";

const TABS: Record<Tab, { label: string; empty: string }> = {
  open: { label: "待开号", empty: "没有待开号的学生" },
  done: { label: "已开号", empty: "还没有已开号的学生" },
};
const intent = (l: Lead) => [l.intended_country, l.intended_major].filter(Boolean).join(" · ") || "未定";

/** 客户经营 · 签约管理：待复核合同、待开号与已开号。 */
export function Component() {
  const nav = useNavigate();
  const { name } = useStaffNames();
  const [tab, setTab] = useState<Tab>("open");
  const [keyword, setKeyword] = useState("");
  const pg = usePaging(`employee.contracts.${tab}`);
  const openLead = (leadId: number) => nav(`/employee/leads/${leadId}`, { state: { back: "/employee/contracts" } });

  const list = useQuery({
    queryKey: ["leads", "contracts", tab, keyword, pg.params],
    placeholderData: keepPreviousData,
    queryFn: async () => (await request<Page<Lead>>("listLeads", {
      params: { status: "signed", has_student: tab === "done", keyword: keyword || undefined, ...pg.params },
    })).data,
  });

  const columns: Column<Lead>[] = [
    { key: "name", sortKey: "create_time", title: "客户", width: "minmax(0, 1.1fr)", render: (r) => (
      <span>
        <span className={p.strong}>{r.customer_name}</span>
        <span className={p.small + " " + p.clip}>{r.contact_info || "—"}</span>
      </span>
    ) },
    { key: "intent", title: "意向", width: "minmax(0, 1fr)", render: (r) => <span className={p.clip}>{intent(r)}</span> },
    { key: "owner", title: "负责人", width: "5.5rem", render: (r) => name(r.owner_employee_id) },
    { key: "student", title: "学生账号", width: "7rem", render: (r) => (
      <span className={p.small}>{r.student_id ? `学号 #${r.student_id}` : "未开通"}</span>
    ) },
    { key: "action", title: "下一步", width: "6.5rem", render: (r) => tab === "open"
      ? <Button kind="accent" onClick={(e) => { e.stopPropagation(); openLead(r.id); }}>去开号</Button>
      : <Button onClick={(e) => { e.stopPropagation(); nav(`/employee/students/${r.student_id}`); }}>查看学生</Button> },
  ];

  return (
    <div className={p.page}>
      <PageHead title="签约管理" sub="复核签约材料，处理签约后的开号。" />
      <PendingReview />

      <Toolbar>
        <Segmented<Tab> value={tab} onChange={(next) => { setTab(next); pg.reset(); }} options={(Object.keys(TABS) as Tab[]).map((k) => ({ value: k, label: TABS[k].label }))} />
        <Search value={keyword} onChange={(v) => { setKeyword(v); pg.reset(); }} placeholder="搜索姓名或联系方式" />
      </Toolbar>

      <DataTable
        rows={list.data?.items}
        loading={list.isPending}
        fetching={list.isFetching}
        error={list.error}
        rowKey={(r) => r.id}
        onRowClick={(r) => openLead(r.id)}
        sort={pg.sort}
        onSort={pg.setSort}
        empty={TABS[tab].empty}
        columns={columns}
        mobileCard={(r) => (
          <>
            <div className={p.spread}>
              <span className={p.strong}>{r.customer_name}</span>
              <span className={p.small}>{r.student_id ? `学号 #${r.student_id}` : "未开通"}</span>
            </div>
            <span className={p.small}>{r.contact_info || "未留联系方式"} · {intent(r)}</span>
            <span className={p.small}>负责人 {name(r.owner_employee_id)}</span>
            {tab === "open"
              ? <Button size="sm" kind="accent" onClick={() => openLead(r.id)}>去开号</Button>
              : <Button size="sm" onClick={() => nav(`/employee/students/${r.student_id}`)}>查看学生</Button>}
          </>
        )}
      />
      {list.data && <Pager paging={pg} total={list.data.total} onRefresh={() => list.refetch()} refreshing={list.isFetching} />}
    </div>
  );
}

function PendingReview() {
  const nav = useNavigate();
  const qc = useQueryClient();
  const { name } = useStaffNames();
  const [reviewing, setReviewing] = useState<Contract | null>(null);
  const [comment, setComment] = useState("");

  const q = useQuery({
    queryKey: ["pending-contracts"],
    queryFn: async () => (await request<S["PendingContractList"]>("listPendingContracts")).data.items,
  });
  const review = useMutation({
    mutationFn: async (decision: "approve" | "reject") => (await request<S["LeadContract"]>("reviewLeadContract", {
      path: { lead_id: reviewing!.lead_id, contract_id: reviewing!.id },
      data: { decision, comment: comment.trim() || undefined },
    })).data,
    onSuccess: (c) => {
      toast(c.status === "approved" ? "已放行，线索已签约" : "已退回");
      setReviewing(null);
      setComment("");
      qc.invalidateQueries({ queryKey: ["pending-contracts"] });
      qc.invalidateQueries({ queryKey: ["leads"] });
      qc.invalidateQueries({ queryKey: ["lead"] });
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  const items = q.data ?? [];
  if (items.length === 0) return null;
  return (
    <Card title="待复核合同" extra={<span className={p.small}>{items.length} 份</span>}>
      <div className={p.stack}>
        {items.map((c) => (
          <div key={c.id} className={p.stack} style={{ borderTop: "1px solid var(--line)", paddingTop: 12 }}>
            <div className={p.spread}>
              <span className={p.row}>
                <Chip tone="orange">待复核</Chip>
                <b>{c.customer_name}</b>
                <span className={p.small}>{c.file_name ?? "合同文件"}</span>
              </span>
              <span className={p.row}>
                <Button onClick={() => nav(`/employee/leads/${c.lead_id}`, { state: { back: "/employee/contracts" } })}>查看线索</Button>
                <Button kind="primary" onClick={() => { setReviewing(c); setComment(""); }}>复核</Button>
              </span>
            </div>
            <span className={p.small}>
              {name(c.submitter_id)} · {dayjs(c.submit_time).format("M月D日 HH:mm")} · {CONTRACT_AI_STATE[c.ai_state]}
            </span>
            {(c.ai_issues ?? []).length > 0 && (
              <ul className={css.bullets}>{(c.ai_issues ?? []).map((issue, i) => <li key={i}>{issue}</li>)}</ul>
            )}
            {c.note && <span className={p.small}>备注：{c.note}</span>}
          </div>
        ))}
      </div>

      <Modal
        open={reviewing != null}
        onClose={() => !review.isPending && setReviewing(null)}
        title="复核签约材料"
        footer={
          <>
            <Button onClick={() => setReviewing(null)} disabled={review.isPending}>取消</Button>
            <Button kind="danger" disabled={review.isPending || !comment.trim()} onClick={() => review.mutate("reject")}>退回</Button>
            <Button kind="primary" disabled={review.isPending} onClick={() => review.mutate("approve")}>放行签约</Button>
          </>
        }
      >
        {reviewing && (
          <div className={p.stack}>
            <Facts items={[
              { k: "客户", v: reviewing.customer_name },
              { k: "合同文件", v: reviewing.file_name ?? reviewing.file_id },
              { k: "提交人", v: name(reviewing.submitter_id) },
              { k: "提交时间", v: dayjs(reviewing.submit_time).format("YYYY年M月D日 HH:mm") },
              { k: "AI 结论", v: CONTRACT_AI_STATE[reviewing.ai_state] },
            ]} />
            {(reviewing.ai_issues ?? []).length > 0 && (
              <div className={p.stack}>
                <span className={p.muted}>AI 列出的问题</span>
                <ul className={css.bullets}>{(reviewing.ai_issues ?? []).map((issue, i) => <li key={i}>{issue}</li>)}</ul>
              </div>
            )}
            <Field label="复核意见" hint="退回时必填；放行可留空。">
              <textarea className={inputCls} rows={3} value={comment} onChange={(e) => setComment(e.target.value)} />
            </Field>
          </div>
        )}
      </Modal>
    </Card>
  );
}
