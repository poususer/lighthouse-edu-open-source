import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useOutletContext } from "react-router-dom";
import { request } from "../../shared/api-client";
import type { Me } from "../../shared/auth";
import { Forbidden } from "../../shared/forbidden";
import { dayjs } from "../../shared/format";
import { useStaffNames } from "../../shared/labels";
import type { S } from "../../shared/types";
import { Card, errMsg, inputCls, PageHead, Segmented, Select, Toolbar } from "../../shared/ui/kit";
import { SplitFlap } from "../../shared/ui/split-flap";
import { BoardState, Skeleton } from "../../shared/ui/state";
import p from "../../shared/ui/page.module.css";
import css from "./employee.module.css";

type Range = "today" | "week" | "last7" | "custom";
const fmt = (d: dayjs.Dayjs) => d.format("YYYY-MM-DD");

function rangeOf(r: Range, from: string, to: string) {
  const t = dayjs();
  if (r === "today") return { from: fmt(t), to: fmt(t) };
  if (r === "week") return { from: fmt(t.subtract((t.day() + 6) % 7, "day")), to: fmt(t) };
  if (r === "last7") return { from: fmt(t.subtract(6, "day")), to: fmt(t) };
  return { from, to };
}

/** 日报汇总：仅经理、管理员可见（《信息架构》§1.3）。 */
export function Component() {
  const me = useOutletContext<Me>();
  if (me.role_code !== "manager" && me.role_code !== "admin") return <Forbidden />;
  return <Summary />;
}

function Summary() {
  const { tree } = useStaffNames();
  const [range, setRange] = useState<Range>("today");
  const [custom, setCustom] = useState({ from: fmt(dayjs().subtract(6, "day")), to: fmt(dayjs()) });
  const [dept, setDept] = useState("");
  const { from, to } = rangeOf(range, custom.from, custom.to);

  const q = useQuery({
    queryKey: ["daily-reports", "summary", from, to, dept],
    queryFn: async () =>
      (await request<S["DailyReportSummary"]>("getDailyReportSummary", {
        params: { from, to, department_id: dept ? Number(dept) : undefined },
      })).data,
  });

  const depts: { id: number; name: string; depth: number }[] = [];
  const walk = (ns: S["OrganizationTreeNode"][] = [], depth = 0) => ns.forEach((n) => {
    depts.push({ id: n.id, name: n.org_name, depth });
    walk(n.children, depth + 1);
  });
  walk(tree);

  const d = q.data;
  const rate = d && d.employee_count ? Math.round((d.submitted_count / d.employee_count) * 100) : 0;

  return (
    <div className={p.page}>
      <Link to="/employee/daily-reports" className={css.back}>← 返回日报</Link>
      <PageHead title="日报汇总" sub={`${dayjs(from).format("M月D日")}${from !== to ? ` 至 ${dayjs(to).format("M月D日")}` : ""} · 团队提交情况、要闻与风险`} />
      <Toolbar>
        <Segmented<Range>
          value={range}
          onChange={setRange}
          options={[{ value: "today", label: "今天" }, { value: "week", label: "本周" }, { value: "last7", label: "最近 7 天" }, { value: "custom", label: "自定义" }]}
        />
        {range === "custom" && (
          <span className={p.row}>
            <input className={inputCls} type="date" value={custom.from} max={custom.to} onChange={(e) => setCustom({ ...custom, from: e.target.value })} />
            <span className={p.small}>至</span>
            <input className={inputCls} type="date" value={custom.to} min={custom.from} max={fmt(dayjs())} onChange={(e) => setCustom({ ...custom, to: e.target.value })} />
          </span>
        )}
        <Select value={dept} onChange={(e) => setDept(e.target.value)} aria-label="部门">
          <option value="">全部部门</option>
          {depts.map((x) => <option key={x.id} value={x.id}>{"　".repeat(x.depth)}{x.name}</option>)}
        </Select>
      </Toolbar>

      {q.isPending && <Skeleton h={220} />}
      {q.isError && <BoardState code="加载失败" title={errMsg(q.error, "汇总暂时取不到")} />}
      {d && (
        <>
          <div className={p.stats}>
            <div className={p.stat}>
              <small>应交人数</small>
              <SplitFlap text={String(d.employee_count)} size="lg" />
            </div>
            <div className={p.stat}>
              <small>已提交</small>
              <SplitFlap text={String(d.submitted_count)} size="lg" tone="navy" />
            </div>
            <div className={p.stat}>
              <small>提交率</small>
              <SplitFlap text={`${rate}%`} size="lg" tone={rate < 80 ? "accent" : "light"} />
            </div>
            <div className={p.stat}>
              <small>未提交</small>
              <SplitFlap text={String(d.pending_employees?.length ?? 0)} size="lg" tone={d.pending_employees?.length ? "accent" : "light"} />
            </div>
          </div>

          <div className={p.two}>
            <div className={p.stack}>
              <Card title="要闻">
                {d.highlights?.length ? (
                  <ul className={css.bullets}>{d.highlights.map((h, i) => <li key={i}>{h}</li>)}</ul>
                ) : (
                  <BoardState code="暂无" title="这段时间的日报里没有提炼出要闻" />
                )}
              </Card>
              <Card title="风险与问题">
                {d.risks?.length ? (
                  <ul className={css.bullets} data-tone="red">{d.risks.map((h, i) => <li key={i}>{h}</li>)}</ul>
                ) : (
                  <BoardState code="暂无" title="没有上报风险" />
                )}
              </Card>
            </div>
            <Card title={`未提交名单（${d.pending_employees?.length ?? 0}）`}>
              {d.pending_employees?.length ? (
                <div className={p.row}>
                  {d.pending_employees.map((e) => (
                    <span key={e.employee_id} className={p.note} data-tone="orange" style={{ padding: "6px 12px" }}>{e.real_name}</span>
                  ))}
                </div>
              ) : (
                <BoardState code="全部提交" title="这段时间所有人都交了日报" />
              )}
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
