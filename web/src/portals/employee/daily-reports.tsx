import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useOutletContext } from "react-router-dom";
import { request } from "../../shared/api-client";
import type { Me } from "../../shared/auth";
import { dayjs } from "../../shared/format";
import { REPORT_MODIFIED, REPORT_STATUS, useStaffNames } from "../../shared/labels";
import type { Page, S } from "../../shared/types";
import { Button, Card, Chip, Drawer, errMsg, Field, FormGrid, inputCls, PageHead, toast } from "../../shared/ui/kit";
import { BoardState, Skeleton } from "../../shared/ui/state";
import { Stamp } from "../../shared/ui/stamp";
import p from "../../shared/ui/page.module.css";
import css from "./employee.module.css";

type Report = S["DailyReport"];
type HistoryItem = S["DailyReportHistoryItem"];
const today = () => dayjs().format("YYYY-MM-DD");

export function Component() {
  const me = useOutletContext<Me>();
  const { name } = useStaffNames();
  const [selected, setSelected] = useState<number | "new" | null>(null);
  const isManager = me.role_code === "manager" || me.role_code === "admin";

  const q = useQuery({
    queryKey: ["daily-reports", "list"],
    queryFn: async () =>
      (await request<Page<Report>>("listDailyReports", {
        params: { from: dayjs().subtract(30, "day").format("YYYY-MM-DD"), to: today(), page_size: 100 },
      })).data.items.sort((a, b) => b.report_date.localeCompare(a.report_date) || b.id - a.id),
  });
  const mine = (q.data ?? []).filter((r) => r.employee_id === me.id);
  const others = (q.data ?? []).filter((r) => r.employee_id !== me.id);
  const hasToday = mine.some((r) => r.report_date === today());

  useEffect(() => {
    if (selected !== null || !q.data) return;
    const t = mine.find((r) => r.report_date === today());
    setSelected(t ? t.id : "new");
  }, [q.data, selected, mine]);

  const current = typeof selected === "number" ? q.data?.find((r) => r.id === selected) : undefined;

  return (
    <div className={p.page}>
      <PageHead
        title="日报"
        sub="先随手记下今天做了什么，再整理成正式日报提交。只能补写最近 7 天的。"
        actions={
          <>
            {isManager && <Link to="/employee/daily-reports/summary"><Button>查看汇总</Button></Link>}
            <Button kind="accent" onClick={() => setSelected("new")}>{hasToday ? "补写日报" : "写今天的日报"}</Button>
          </>
        }
      />
      <div className={css.reportLayout}>
        <div className={p.stack}>
          {q.isPending && <Skeleton h={200} />}
          {q.isError && <BoardState code="加载失败" title={errMsg(q.error)} />}
          {q.data && (
            <>
              <span className={p.muted}>我的日报（最近 30 天）</span>
              <div className={css.reportList}>
                {mine.length === 0 && <span className={p.small}>还没有日报</span>}
                {mine.map((r) => <ReportItem key={r.id} r={r} active={selected === r.id} onClick={() => setSelected(r.id)} />)}
              </div>
              {others.length > 0 && (
                <>
                  <span className={p.muted} style={{ marginTop: 10 }}>同部门同事</span>
                  <div className={css.reportList}>
                    {others.map((r) => <ReportItem key={r.id} r={r} who={name(r.employee_id)} active={selected === r.id} onClick={() => setSelected(r.id)} />)}
                  </div>
                </>
              )}
            </>
          )}
        </div>

        {selected === "new" ? (
          <NewReport usedDates={mine.map((r) => r.report_date)} onCreated={(r) => setSelected(r.id)} />
        ) : current ? (
          <ReportEditor key={current.id} r={current} editable={current.employee_id === me.id && current.status === "draft"} who={name(current.employee_id)} />
        ) : (
          q.data && <BoardState code="暂无" title="选择左侧的一份日报查看" />
        )}
      </div>
    </div>
  );
}

function ReportItem({ r, who, active, onClick }: { r: Report; who?: string; active: boolean; onClick: () => void }) {
  return (
    <button className={css.reportItem} aria-current={active} onClick={onClick}>
      <b>{who ? `${who} · ` : ""}{dayjs(r.report_date).format("M月D日 ddd")}</b>
      <span className={p.row}>
        <Chip tone={REPORT_STATUS[r.status].tone}>{REPORT_STATUS[r.status].zh}</Chip>
        {(r.version_count ?? 0) > 1 && <Chip tone={REPORT_MODIFIED.tone}>{REPORT_MODIFIED.zh}</Chip>}
      </span>
      <small>{r.content || r.raw_content}</small>
    </button>
  );
}

function NewReport({ usedDates, onCreated }: { usedDates: string[]; onCreated: (r: Report) => void }) {
  const qc = useQueryClient();
  const [date, setDate] = useState(today());
  const [raw, setRaw] = useState("");
  const m = useMutation({
    mutationFn: async () => (await request<Report>("createDailyReport", { data: { report_date: date, raw_content: raw.trim() } })).data,
    onSuccess: (r) => {
      toast("已保存为草稿，整理后再提交");
      setRaw("");
      qc.invalidateQueries({ queryKey: ["daily-reports"] });
      onCreated(r);
    },
    onError: (e) => toast(errMsg(e), "err"),
  });
  const dup = usedDates.includes(date);
  return (
    <Card title="新建日报">
      <div className={p.stack}>
        <FormGrid>
          <Field label="日期" hint={dup ? "这一天已经有日报了，保存会更新那份草稿。" : "今天或过去 7 天内。"}>
            <input
              className={inputCls}
              type="date"
              value={date}
              min={dayjs().subtract(7, "day").format("YYYY-MM-DD")}
              max={today()}
              onChange={(e) => setDate(e.target.value)}
            />
          </Field>
        </FormGrid>
        <Field label="今天做了什么 *" hint="随手写，不用讲究格式。保存后可以再整理成要点。">
          <textarea className={inputCls} rows={8} value={raw} onChange={(e) => setRaw(e.target.value)} placeholder="例如：跟进新加坡项目线索 3 条，李同学家长对学费有顾虑……" />
        </Field>
        <div className={p.spread}>
          <span />
          <Button kind="primary" disabled={!raw.trim() || !date || m.isPending} onClick={() => m.mutate()}>{m.isPending ? "保存中…" : "保存草稿"}</Button>
        </div>
      </div>
    </Card>
  );
}

function ListEditor({ label, items, onChange }: { label: string; items: string[]; onChange: (v: string[]) => void }) {
  return (
    <Field label={label} span={2}>
      <div className={css.listEditor}>
        {items.map((it, i) => (
          <div key={i}>
            <input className={inputCls} value={it} onChange={(e) => onChange(items.map((x, j) => (j === i ? e.target.value : x)))} />
            <Button size="sm" onClick={() => onChange(items.filter((_, j) => j !== i))}>删除</Button>
          </div>
        ))}
        <Button size="sm" kind="link" onClick={() => onChange([...items, ""])}>+ 添加一条</Button>
      </div>
    </Field>
  );
}

const formattedTime = (value?: string | null) =>
  value ? dayjs(value).format("M月D日 HH:mm") : "未知";

const reportForm = (r: Report) => ({
  content: r.content ?? "",
  key_progress: [...(r.key_progress ?? [])],
  risks: [...(r.risks ?? [])],
  next_plan: r.next_plan ?? "",
});

type EditAction = "draft" | "submit" | "revise";

function ReportEditor({ r, editable, who }: { r: Report; editable: boolean; who: string }) {
  const qc = useQueryClient();
  const [f, setF] = useState(() => reportForm(r));
  const [editing, setEditing] = useState(editable);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [justFiled, setJustFiled] = useState(false);
  const isSubmitted = r.status === "submitted";

  useEffect(() => {
    if (!editing) setF(reportForm(r));
  }, [r, editing]);

  const m = useMutation({
    mutationFn: async (action: EditAction) => {
      const data: S["DailyReportUpdateRequest"] = {
        content: f.content,
        key_progress: f.key_progress.map((s) => s.trim()).filter(Boolean),
        risks: f.risks.map((s) => s.trim()).filter(Boolean),
        next_plan: f.next_plan,
      };
      if (action === "submit") data.status = "submitted";
      return (await request<Report>("updateDailyReport", {
        path: { report_id: r.id },
        data,
      })).data;
    },
    onSuccess: (x, action) => {
      setJustFiled(action === "submit");
      setEditing(false);
      setF(reportForm(x));
      toast(
        action === "submit"
          ? "日报已提交"
          : action === "revise"
            ? "修改已保存，并已通知主管"
            : "草稿已保存",
      );
      qc.invalidateQueries({ queryKey: ["daily-reports"] });
      qc.invalidateQueries({ queryKey: ["today"] });
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  const reopen = useMutation({
    mutationFn: async () => (await request<Report>("reopenDailyReport", {
      path: { report_id: r.id },
    })).data,
    onSuccess: (x) => {
      setF(reportForm(x));
      toast(`已退回，修改窗口开放至 ${formattedTime(x.revision_deadline)}`);
      qc.invalidateQueries({ queryKey: ["daily-reports"] });
      qc.invalidateQueries({ queryKey: ["daily-reports", "history", r.id] });
      qc.invalidateQueries({ queryKey: ["today"] });
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  const title = `${who} · ${dayjs(r.report_date).format("M月D日 dddd")}`;

  if (!editing) {
    return (
      <>
        <Card
          title={title}
          extra={
            <span className={p.row}>
              <Chip tone={REPORT_STATUS[r.status].tone}>{REPORT_STATUS[r.status].zh}</Chip>
              {(r.version_count ?? 0) > 1 && (
                <Chip tone={REPORT_MODIFIED.tone}>{REPORT_MODIFIED.zh} · {r.version_count} 版</Chip>
              )}
            </span>
          }
        >
          <div className={`${p.stack} ${p.stampBox}`}>
            {isSubmitted && <Stamp className={p.stampCorner} label="已提交" tone="blue" animate={justFiled} />}
            <div className={p.note}>{r.content || r.raw_content}</div>
            {!!r.key_progress?.length && (
              <>
                <span className={p.muted}>关键进展</span>
                <ul className={css.bullets}>{r.key_progress.map((x, i) => <li key={i}>{x}</li>)}</ul>
              </>
            )}
            {!!r.risks?.length && (
              <>
                <span className={p.muted}>风险与问题</span>
                <ul className={css.bullets} data-tone="red">{r.risks.map((x, i) => <li key={i}>{x}</li>)}</ul>
              </>
            )}
            {r.next_plan && (
              <>
                <span className={p.muted}>明日计划</span>
                <div className={p.note} data-tone="sky">{r.next_plan}</div>
              </>
            )}
            {isSubmitted && (
              <div className={p.spread}>
                <span className={p.small}>
                  {r.first_submitted_time
                    ? `首次提交 ${formattedTime(r.first_submitted_time)}`
                    : "首次提交时间未知"}
                  {r.revision_deadline
                    ? ` · ${r.can_revise ? "可修改至" : "修改截止"} ${formattedTime(r.revision_deadline)}`
                    : ""}
                </span>
                <span className={p.row}>
                  {(r.version_count ?? 0) > 0 && (
                    <Button size="sm" onClick={() => setHistoryOpen(true)}>版本记录</Button>
                  )}
                  {r.can_revise && (
                    <Button
                      size="sm"
                      kind="primary"
                      onClick={() => {
                        setF(reportForm(r));
                        setEditing(true);
                      }}
                    >
                      修改
                    </Button>
                  )}
                  {r.can_reopen && (
                    <Button
                      size="sm"
                      kind="accent"
                      disabled={reopen.isPending}
                      onClick={() => reopen.mutate()}
                    >
                      {reopen.isPending ? "退回中…" : "退回修改"}
                    </Button>
                  )}
                </span>
              </div>
            )}
          </div>
        </Card>
        <ReportHistoryDrawer
          report={r}
          open={historyOpen}
          onClose={() => setHistoryOpen(false)}
        />
      </>
    );
  }

  return (
    <Card
      title={title}
      extra={<Chip tone={isSubmitted ? REPORT_STATUS.submitted.tone : "orange"}>
        {isSubmitted ? "修改已提交日报" : "草稿"}
      </Chip>}
    >
      <div className={p.stack}>
        {isSubmitted && (
          <div className={p.note} data-tone="orange">
            修改会立即生效，并通知同部门主管；本次修改窗口截止到 {formattedTime(r.revision_deadline)}。
          </div>
        )}
        {r.raw_content && r.raw_content !== f.content && (
          <>
            <span className={p.muted}>原始记录</span>
            <div className={p.note}>{r.raw_content}</div>
          </>
        )}
        <FormGrid>
          <Field label="正文" span={2}>
            <textarea className={inputCls} rows={6} value={f.content} onChange={(e) => setF({ ...f, content: e.target.value })} />
          </Field>
          <ListEditor label="关键进展" items={f.key_progress} onChange={(v) => setF({ ...f, key_progress: v })} />
          <ListEditor label="风险与问题" items={f.risks} onChange={(v) => setF({ ...f, risks: v })} />
          <Field label="明日计划" span={2}>
            <textarea className={inputCls} rows={3} value={f.next_plan} onChange={(e) => setF({ ...f, next_plan: e.target.value })} />
          </Field>
        </FormGrid>
        <div className={p.spread}>
          <span className={p.small}>
            {isSubmitted ? "提交后的修改会保留完整版本。" : "提交后 24 小时内仍可修改。"}
          </span>
          <span className={p.row}>
            {isSubmitted ? (
              <>
                <Button
                  disabled={m.isPending}
                  onClick={() => {
                    setEditing(false);
                    setF(reportForm(r));
                  }}
                >
                  取消
                </Button>
                <Button
                  kind="primary"
                  disabled={m.isPending || !f.content.trim()}
                  onClick={() => m.mutate("revise")}
                >
                  {m.isPending ? "保存中…" : "保存修改"}
                </Button>
              </>
            ) : (
              <>
                <Button disabled={m.isPending} onClick={() => m.mutate("draft")}>保存草稿</Button>
                <Button
                  kind="primary"
                  disabled={m.isPending || !f.content.trim()}
                  onClick={() => m.mutate("submit")}
                >
                  提交日报
                </Button>
              </>
            )}
          </span>
        </div>
      </div>
    </Card>
  );
}

const HISTORY_ACTION: Record<HistoryItem["action"], string> = {
  legacy: "迁移原稿",
  submitted: "首次提交",
  revised: "修改正文",
  reopened: "主管退回",
};

function ReportHistoryDrawer({ report, open, onClose }: {
  report: Report;
  open: boolean;
  onClose: () => void;
}) {
  const q = useQuery({
    queryKey: ["daily-reports", "history", report.id],
    enabled: open,
    queryFn: async () =>
      (await request<S["DailyReportHistory"]>("listDailyReportHistory", {
        path: { report_id: report.id },
      })).data.items,
  });
  const versions = (q.data ?? []).filter((item) => item.version_no != null);
  const first = versions[0];
  const current = versions[versions.length - 1];

  return (
    <Drawer
      open={open}
      onClose={onClose}
      wide
      title="日报版本记录"
      sub={`${report.report_date} · 共 ${report.version_count ?? 0} 个内容版本`}
    >
      {q.isPending && <Skeleton h={180} />}
      {q.isError && <BoardState code="加载失败" title={errMsg(q.error)} />}
      {q.data && (
        <div className={p.stack}>
          {first && current && (
            <div className={css.historyCompare}>
              <VersionSnapshot title={first.action === "legacy" ? "迁移原稿" : "首版"} item={first} />
              <VersionSnapshot title="当前版" item={current} />
            </div>
          )}
          <span className={p.muted}>全部记录</span>
          <ul className={p.timeline}>
            {q.data.map((item) => (
              <li key={item.id}>
                <b>
                  {HISTORY_ACTION[item.action]}
                  {item.version_no != null ? ` · 第 ${item.version_no} 版` : ""}
                </b>
                <span className={p.small}>
                  {" "}· {item.actor_name} · {formattedTime(item.create_time)}
                </span>
                <p>
                  {item.action === "reopened"
                    ? `修改窗口开放至 ${formattedTime(item.reopen_until)}`
                    : item.content || "（正文为空）"}
                </p>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Drawer>
  );
}

function VersionSnapshot({ title, item }: { title: string; item: HistoryItem }) {
  return (
    <section className={css.historyVersion}>
      <div className={p.spread}>
        <h3>{title}</h3>
        <span className={p.small}>{item.actor_name} · {formattedTime(item.create_time)}</span>
      </div>
      <div className={p.note}>{item.content || item.raw_content || "（无正文）"}</div>
      <div>
        <span className={p.muted}>关键进展</span>
        {item.key_progress?.length
          ? <ul className={css.bullets}>{item.key_progress.map((x, i) => <li key={i}>{x}</li>)}</ul>
          : <p className={p.small}>（无）</p>}
      </div>
      <div>
        <span className={p.muted}>风险与问题</span>
        {item.risks?.length
          ? <ul className={css.bullets} data-tone="red">{item.risks.map((x, i) => <li key={i}>{x}</li>)}</ul>
          : <p className={p.small}>（无）</p>}
      </div>
      <div>
        <span className={p.muted}>明日计划</span>
        <p className={p.small}>{item.next_plan || "（无）"}</p>
      </div>
    </section>
  );
}
