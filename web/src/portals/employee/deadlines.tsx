import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { request } from "../../shared/api-client";
import { dayjs, daysUntil } from "../../shared/format";
import { DEADLINE_STATUS, DEADLINE_TYPE } from "../../shared/labels";
import type { S } from "../../shared/types";
import { Chip, DataTable, PageHead, Pager, Segmented, inputCls, Toolbar, usePaging } from "../../shared/ui/kit";
import p from "../../shared/ui/page.module.css";

type Overview = S["DeadlineOverview"];
type Item = S["DeadlineOverviewItem"];
type TimeRange = "overdue" | "week" | "month" | "all";
type DeadlineType = Item["deadline_type"];

const TIME_OPTIONS: { value: TimeRange; label: string }[] = [
  { value: "overdue", label: "仅逾期" },
  { value: "week", label: "未来 7 天" },
  { value: "month", label: "未来 30 天" },
  { value: "all", label: "全部待处理" },
];

function remainingText(item: Item) {
  const days = daysUntil(item.deadline);
  if (item.status === "missed") {
    return days < 0 ? `逾期 ${-days} 天` : "今日逾期";
  }
  if (item.status === "done") return "已完成";
  if (days === 0) return "今天截止";
  return days > 0 ? `还有 ${days} 天` : "已截止";
}

/** 员工端跨学生学业总览；可见范围与完成状态均由后端计算。 */
export function Component() {
  const [timeRange, setTimeRange] = useState<TimeRange>("all");
  const [type, setType] = useState<DeadlineType | "">("");
  const pg = usePaging("employee.deadlines", 50);

  const q = useQuery({
    queryKey: ["deadline-overview", timeRange, type, pg.params],
    placeholderData: keepPreviousData,
    queryFn: async () =>
      (await request<Overview>("getDeadlineOverview", {
        params: {
          time_range: timeRange,
          deadline_type: type || undefined,
          incomplete_only: true,
          ...pg.params,
        },
      })).data,
  });

  return (
    <div className={p.page}>
      <PageHead
        title="学业总览"
        sub="按截止时间查看负责学生的待处理节点，点击学生姓名进入详情。"
      />
      <Toolbar>
        <Segmented<TimeRange>
          value={timeRange}
          onChange={(v) => {
            setTimeRange(v);
            pg.reset();
          }}
          options={TIME_OPTIONS}
        />
        <select
          className={inputCls}
          value={type}
          onChange={(e) => {
            setType(e.target.value as DeadlineType | "");
            pg.reset();
          }}
          aria-label="节点类型"
        >
          <option value="">全部类型</option>
          {(Object.entries(DEADLINE_TYPE) as [DeadlineType, string][]).map(([key, label]) => (
            <option key={key} value={key}>{label}</option>
          ))}
        </select>
      </Toolbar>

      <DataTable
        rows={q.data?.items}
        loading={q.isPending}
        fetching={q.isFetching}
        error={q.error}
        rowKey={(r) => r.deadline_id}
        empty="没有符合条件的待处理节点"
        emptyHint="调整时间或类型筛选；已完成节点可在学生详情中查看。"
        columns={[
          {
            key: "student",
            title: "学生",
            width: "minmax(0, 1.1fr)",
            render: (r) => (
              <Link to={`/employee/students/${r.student_id}`} className={p.link}>
                {r.student_name}
              </Link>
            ),
          },
          {
            key: "title",
            title: "节点",
            width: "minmax(0, 1.8fr)",
            render: (r) => (
              <div className={p.stack} style={{ gap: 2 }}>
                <span className={`${p.strong} ${p.clip}`}>{r.title}</span>
                <span className={p.small}>{DEADLINE_TYPE[r.deadline_type]}</span>
              </div>
            ),
          },
          {
            key: "deadline",
            title: "截止情况",
            width: "11rem",
            render: (r) => {
              const missed = r.status === "missed";
              return (
                <div className={p.stack} style={{ gap: 3 }}>
                  <span className={p.small}>{dayjs(r.deadline).format("YYYY-MM-DD HH:mm")}</span>
                  <span style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                    <span style={missed ? { color: "var(--red)", fontWeight: 600 } : undefined}>
                      {remainingText(r)}
                    </span>
                    <Chip tone={DEADLINE_STATUS[r.status].tone}>{DEADLINE_STATUS[r.status].zh}</Chip>
                  </span>
                </div>
              );
            },
          },
        ]}
        mobileCard={(r) => (
          <div className={p.stack} style={{ gap: 4 }}>
            <div className={p.spread}>
              <Link to={`/employee/students/${r.student_id}`} className={p.link}>
                {r.student_name}
              </Link>
              <Chip tone={DEADLINE_STATUS[r.status].tone}>{DEADLINE_STATUS[r.status].zh}</Chip>
            </div>
            <span className={p.strong}>{r.title}</span>
            <span className={p.small}>
              {DEADLINE_TYPE[r.deadline_type]} · {dayjs(r.deadline).format("M月D日 HH:mm")} ·{" "}
              {r.status === "missed" ? <b style={{ color: "var(--red)" }}>{remainingText(r)}</b> : remainingText(r)}
            </span>
          </div>
        )}
      />
      {q.data && <Pager paging={pg} total={q.data.total} onRefresh={() => q.refetch()} refreshing={q.isFetching} />}
    </div>
  );
}
