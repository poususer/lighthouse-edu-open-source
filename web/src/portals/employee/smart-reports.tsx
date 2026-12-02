import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { useOutletContext } from "react-router-dom";
import { request } from "../../shared/api-client";
import type { Me } from "../../shared/auth";
import { Forbidden } from "../../shared/forbidden";
import { dayjs } from "../../shared/format";
import type { Page, S } from "../../shared/types";
import {
  Button, Chip, DataTable, Drawer, errMsg, Facts, Field, FormGrid, inputCls,
  Modal, PageHead, Pager, Segmented, Select, toast, Toolbar, usePaging,
} from "../../shared/ui/kit";
import p from "../../shared/ui/page.module.css";

type Report = S["SmartReport"];
type ReportType = S["ReportType"];
type Dict = Record<string, any>;

const TYPES: { value: ReportType; label: string; hint: string }[] = [
  { value: "customer_ops", label: "客户经营", hint: "意向、成交、流失与同环比" },
  { value: "daily_summary", label: "日报汇总（日）", hint: "当天团队日报要点与提交情况" },
  { value: "weekly_summary", label: "日报汇总（周）", hint: "一周团队日报要点与提交情况" },
  { value: "psych_weekly", label: "心理周报", hint: "情绪记录、预警与需关注学生" },
  { value: "complaint_weekly", label: "投诉周报", hint: "工单量、处理时效与逾期案件" },
];
const typeLabel = (t: ReportType) => TYPES.find((x) => x.value === t)?.label ?? t;
const STATUS: Record<Report["status"], { zh: string; tone: "green" | "red" | "orange" }> = {
  completed: { zh: "已完成", tone: "green" },
  failed: { zh: "AI 撰写失败", tone: "red" },
  generating: { zh: "生成中", tone: "orange" },
};

function top(list: { name: string; count: number }[] | undefined, fallback = "本期无数据") {
  if (!list?.length) return fallback;
  return list.map((x) => `${x.name} ${x.count}`).join(" · ");
}

function pct(v: number | null | undefined) {
  if (v === null || v === undefined) return "上期无数据";
  return `环比 ${v > 0 ? "+" : ""}${v}%`;
}

export function Component() {
  const me = useOutletContext<Me>();
  if (me.role_code !== "manager" && me.role_code !== "admin") return <Forbidden />;
  return <Reports />;
}

function Reports() {
  const qc = useQueryClient();
  const [type, setType] = useState<ReportType | "all">("all");
  const [open, setOpen] = useState<Report | null>(null);
  const [genOpen, setGenOpen] = useState(false);
  const [form, setForm] = useState<{ type: ReportType; from: string; to: string }>({
    type: "complaint_weekly", from: "", to: "",
  });
  const pg = usePaging("employee.smart-reports");

  const q = useQuery({
    queryKey: ["smart-reports", type, pg.params],
    placeholderData: keepPreviousData,
    queryFn: async () =>
      (await request<Page<Report>>("listReports", {
        params: { type: type === "all" ? undefined : type, ...pg.params },
      })).data,
  });

  const gen = useMutation({
    mutationFn: async () =>
      (await request<Report>("generateReport", {
        data: {
          report_type: form.type,
          period_start: form.from || undefined,
          period_end: form.to || undefined,
        },
      })).data,
    onSuccess: (r) => {
      setGenOpen(false);
      qc.invalidateQueries({ queryKey: ["smart-reports"] });
      setOpen(r);
      if (r.status === "failed") toast("指标已生成，AI 洞察未完成：" + (r.error_message || ""), "err");
      else toast("报告已生成");
    },
    onError: (e) => {
      qc.invalidateQueries({ queryKey: ["smart-reports"] });
      toast(errMsg(e), "err");
    },
  });

  return (
    <div className={p.page}>
      <PageHead
        title="智能报告"
        sub="统计由系统按数据算出，洞察由 AI 基于统计撰写；数字可追溯到业务数据。"
        actions={<Button kind="primary" onClick={() => setGenOpen(true)}>生成报告</Button>}
      />
      <Toolbar>
        <Segmented<ReportType | "all">
          value={type}
          onChange={(v) => { setType(v); pg.reset(); }}
          options={[{ value: "all", label: "全部" }, ...TYPES.map((t) => ({ value: t.value, label: t.label }))]}
        />
      </Toolbar>
      <DataTable<Report>
        rows={q.data?.items ?? []}
        rowKey={(r) => r.id}
        loading={q.isLoading}
        error={q.error}
        empty="还没有生成过报告"
        emptyHint="点右上角「生成报告」选择报告类型"
        onRowClick={setOpen}
        columns={[
          { key: "title", title: "报告", width: "minmax(0, 2fr)", render: (r) => (
            <span>
              <span className={p.strong + " " + p.clip}>{r.report_title}</span>
              <span className={p.small}>{typeLabel(r.report_type)}</span>
            </span>
          ) },
          { key: "period", title: "统计周期", width: "10rem", hideBelow: "md", render: (r) => (
            <span className={p.small}>{r.period_start || "—"} 至 {r.period_end || "—"}</span>
          ) },
          { key: "status", title: "状态", width: "7rem", render: (r) => (
            <Chip tone={STATUS[r.status].tone}>{STATUS[r.status].zh}</Chip>
          ) },
          { key: "who", title: "生成人", width: "6rem", hideBelow: "md", render: (r) => r.generator_name || "—" },
          { key: "time", title: "生成时间", width: "8rem", hideBelow: "sm", render: (r) => (
            <span className={p.small}>{dayjs(r.create_time).format("M月D日 HH:mm")}</span>
          ) },
        ]}
      />
      {q.data && <Pager paging={pg} total={q.data.total} onRefresh={() => q.refetch()} refreshing={q.isFetching} />}

      <Modal
        open={genOpen}
        onClose={() => setGenOpen(false)}
        title="生成智能报告"
        footer={
          <>
            <Button onClick={() => setGenOpen(false)}>取消</Button>
            <Button kind="primary" disabled={gen.isPending} onClick={() => gen.mutate()}>
              {gen.isPending ? "生成中…" : "开始生成"}
            </Button>
          </>
        }
      >
        <FormGrid>
          <Field label="报告类型" span={2}>
            <Select
              value={form.type}
              onChange={(e) => setForm({ ...form, type: e.target.value as ReportType })}
            >
              {TYPES.map((t) => <option key={t.value} value={t.value}>{t.label} — {t.hint}</option>)}
            </Select>
          </Field>
          <Field label="开始日期" hint="留空按默认周期：周报=最近 7 天，日报=昨天">
            <input className={inputCls} type="date" value={form.from} max={form.to || undefined}
              onChange={(e) => setForm({ ...form, from: e.target.value })} />
          </Field>
          <Field label="结束日期">
            <input className={inputCls} type="date" value={form.to} min={form.from || undefined}
              onChange={(e) => setForm({ ...form, to: e.target.value })} />
          </Field>
        </FormGrid>
      </Modal>

      <ReportDrawer report={open} onClose={() => setOpen(null)} />
    </div>
  );
}

function ReportDrawer({ report, onClose }: { report: Report | null; onClose: () => void }) {
  if (!report) return null;
  const content = (report.content || {}) as { metrics?: Dict; ai?: Dict | null };
  const m = content.metrics || {};
  const ai = content.ai;
  return (
    <Drawer
      open
      wide
      onClose={onClose}
      title={report.report_title}
      sub={`${report.period_start || "—"} 至 ${report.period_end || "—"} · ${report.generator_name || "—"} 生成于 ${dayjs(report.create_time).format("M月D日 HH:mm")}`}
    >
      {report.status === "failed" && (
        <Card title="AI 洞察未完成" tone="red">
          <p className={p.small}>指标统计已完成并保留在下方；撰写失败原因：{report.error_message || "未知"}</p>
        </Card>
      )}
      <Card title="关键指标">
        <Metrics type={report.report_type} m={m} />
      </Card>
      {ai && (
        <Card title="AI 洞察">
          <p>{ai.summary}</p>
          <AiList title="要点" items={ai.key_points} />
          <AiList title="风险" items={ai.risks} tone="red" />
          <AiList title="建议动作" items={ai.actions} tone="navy" />
        </Card>
      )}
    </Drawer>
  );
}

function AiList({ title, items, tone }: { title: string; items?: string[]; tone?: "red" | "navy" }) {
  if (!items?.length) return null;
  return (
    <div>
      <div className={p.small} style={{ marginTop: 12 }}>{title}</div>
      <ul style={{ margin: "4px 0 0", paddingLeft: 18 }}>
        {items.map((x, i) => <li key={i} style={tone === "red" ? { color: "var(--danger, #b42318)" } : undefined}>{x}</li>)}
      </ul>
    </div>
  );
}

function Card({ title, tone, children }: { title: string; tone?: "red"; children: ReactNode }) {
  return (
    <section style={{ marginBottom: 16 }}>
      <div className={p.strong} style={{ marginBottom: 8, color: tone === "red" ? "var(--danger, #b42318)" : undefined }}>{title}</div>
      {children}
    </section>
  );
}

function Metrics({ type, m }: { type: ReportType; m: Dict }) {
  if (type === "customer_ops") {
    return (
      <Facts items={[
        { k: "意向新增", v: `${m.intent?.new ?? 0} 条（${pct(m.intent?.new_change_pct)}）` },
        { k: "意向分布", v: top(m.intent?.by_country), span: 2 },
        { k: "线索来源", v: top(m.intent?.by_source), span: 2 },
        { k: "存量意向", v: `${m.intent?.open_total ?? 0} 条，其中 ${m.intent?.stale_qualified ?? 0} 条超过 7 天未跟进` },
        { k: "本期成交", v: `${m.signed?.count ?? 0} 单（${pct(m.signed?.change_pct)}）` },
        { k: "成交来源", v: top(m.signed?.by_source), span: 2 },
        { k: "成交画像", v: top(m.signed?.top_countries), span: 2 },
        { k: "本期流失", v: `${m.lost?.count ?? 0} 条（${pct(m.lost?.change_pct)}）` },
        { k: "流失原因", v: top(m.lost?.reasons), span: 2 },
      ]} />
    );
  }
  if (type === "daily_summary" || type === "weekly_summary") {
    return (
      <>
        <Facts items={[
          { k: "统计范围", v: m.scope || "—" },
          { k: "应提交人数", v: String(m.employee_count ?? 0) },
          { k: "已提交人数", v: `${m.submitted_count ?? 0} 人（${m.submit_rate ?? 0}%）` },
          { k: "日报条数", v: String(m.report_count ?? 0) },
          { k: "未提交", v: (m.pending_employees || []).join("、") || "无", span: 2 },
        ]} />
        <AiList title="本期进展" items={m.highlights} />
        <AiList title="本期风险" items={m.risks} tone="red" />
      </>
    );
  }
  if (type === "psych_weekly") {
    return (
      <Facts items={[
        { k: "情绪打卡", v: `${m.records?.count ?? 0} 条 / ${m.records?.students ?? 0} 人` },
        { k: "平均情绪分", v: `${m.records?.avg_score ?? "—"}（${m.trend?.delta == null ? "无上期对比" : `较上周 ${m.trend.delta > 0 ? "+" : ""}${m.trend.delta}`}）` },
        { k: "情绪分布", v: top(m.records?.by_tag), span: 2 },
        { k: "新增预警", v: `高 ${m.alerts?.by_level?.high ?? 0} / 中 ${m.alerts?.by_level?.medium ?? 0} / 低 ${m.alerts?.by_level?.low ?? 0}` },
        { k: "未闭环预警", v: `${m.alerts?.open_total ?? 0} 条` },
        { k: "需关注学生", v: (m.attention || []).map((x: Dict) => `${x.student}（均分 ${x.avg_score}${x.drop ? `，较上周 -${x.drop}` : ""}）`).join("；") || "无", span: 2 },
      ]} />
    );
  }
  return (
    <Facts items={[
      { k: "本期工单", v: `${m.tickets?.total ?? 0} 件（${pct(m.tickets?.change_pct)}）` },
      { k: "类型", v: Object.entries(m.tickets?.by_type || {}).map(([k, v]) => `${k} ${v}`).join(" · ") || "—", span: 2 },
      { k: "已完结", v: `${m.tickets?.resolved ?? 0} 件` },
      { k: "平均处理时长", v: m.tickets?.avg_resolve_hours == null ? "—" : `${m.tickets.avg_resolve_hours} 小时` },
      { k: "满意度均分", v: m.tickets?.satisfaction_avg == null ? "—" : String(m.tickets.satisfaction_avg) },
      { k: "在办", v: `${m.open?.total ?? 0} 件，其中 ${m.open?.overdue7_count ?? 0} 件超过 7 天` },
      { k: "逾期案件", v: (m.open?.overdue7 || []).map((x: Dict) => `${x.title}（${x.days_open} 天）`).join("；") || "无", span: 2 },
    ]} />
  );
}
