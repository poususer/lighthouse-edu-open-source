import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { request } from "../../shared/api-client";
import { dayjs } from "../../shared/format";
import { MATERIAL_STATUS } from "../../shared/labels";
import type { S } from "../../shared/types";
import { Button, Chip, DataTable, PageHead, Pager, Segmented, Toolbar, usePaging } from "../../shared/ui/kit";
import p from "../../shared/ui/page.module.css";

type Overview = S["MaterialOverview"];
type Item = S["MaterialOverviewItem"];
type Filter = "todo" | "pending" | "uploaded" | "returned" | "received" | "all";

const FILTERS: { value: Filter; label: string }[] = [
  { value: "todo", label: "待处理" },
  { value: "uploaded", label: "待审核" },
  { value: "returned", label: "需补交" },
  { value: "pending", label: "待上传" },
  { value: "received", label: "已收" },
  { value: "all", label: "全部" },
];

function processingText(item: Item) {
  if (item.status === "uploaded") {
    return item.upload_time ? `上传于 ${dayjs(item.upload_time).format("M月D日 HH:mm")}` : "等待审核";
  }
  if (item.status === "received") {
    return item.review_time ? `审核于 ${dayjs(item.review_time).format("M月D日 HH:mm")}` : "已审核";
  }
  if (item.status === "returned") return "等待学生重新上传";
  return "等待学生上传";
}

function actionText(item: Item) {
  if (item.status === "uploaded") return "去审核";
  if (item.status === "returned") return "跟进";
  return "查看";
}

export function Component() {
  const [status, setStatus] = useState<Filter>("todo");
  const pg = usePaging("employee.materials", 50);
  const nav = useNavigate();

  const q = useQuery({
    queryKey: ["material-overview", status, pg.params],
    placeholderData: keepPreviousData,
    queryFn: async () =>
      (await request<Overview>("getMaterialOverview", {
        params: { status, ...pg.params },
      })).data,
  });

  const summary = q.data?.summary;
  const counts = summary ? {
    todo: summary.pending + summary.uploaded + summary.returned,
    pending: summary.pending,
    uploaded: summary.uploaded,
    returned: summary.returned,
    received: summary.received,
    all: summary.pending + summary.uploaded + summary.returned + summary.received,
  } : undefined;

  return (
    <div className={p.page}>
      <PageHead
        title="材料总览"
        sub="集中查看负责学生的材料待办，点学生姓名进入申请材料区域处理。"
      />
      <Toolbar>
        <Segmented<Filter>
          value={status}
          onChange={(value) => {
            setStatus(value);
            pg.reset();
          }}
          options={FILTERS.map((item) => ({ ...item, count: counts?.[item.value] }))}
        />
      </Toolbar>

      <DataTable
        rows={q.data?.items}
        loading={q.isPending}
        fetching={q.isFetching}
        error={q.error}
        rowKey={(r) => r.material_id}
        empty="没有符合条件的材料"
        emptyHint="切换状态筛选查看其他材料。"
        columns={[
          {
            key: "student",
            title: "学生",
            width: "minmax(0, 1.1fr)",
            render: (r) => (
              <Link to={`/employee/students/${r.student_id}#materials`} className={p.link}>
                {r.student_name}
              </Link>
            ),
          },
          {
            key: "material",
            title: "材料",
            width: "minmax(0, 1.8fr)",
            render: (r) => (
              <div className={p.stack} style={{ gap: 2 }}>
                <span className={`${p.strong} ${p.clip}`}>{r.name}</span>
                <span className={p.small}>{r.required ? "必需材料" : "选填材料"}</span>
              </div>
            ),
          },
          {
            key: "status",
            title: "状态",
            width: "5.5rem",
            render: (r) => <Chip tone={MATERIAL_STATUS[r.status].tone}>{MATERIAL_STATUS[r.status].zh}</Chip>,
          },
          {
            key: "processing",
            title: "处理信息",
            width: "12rem",
            hideBelow: "md",
            render: (r) => (
              <div className={p.stack} style={{ gap: 2 }}>
                <span className={p.small}>{processingText(r)}</span>
                {r.status === "returned" && r.review_comment && (
                  <span className={`${p.small} ${p.clip}`} style={{ color: "var(--red)" }}>
                    {r.review_comment}
                  </span>
                )}
              </div>
            ),
          },
          {
            key: "action",
            title: "",
            width: "5.5rem",
            render: (r) => (
              <Button
                size="sm"
                kind="accent"
                onClick={() => nav(`/employee/students/${r.student_id}#materials`)}
              >
                {actionText(r)}
              </Button>
            ),
          },
        ]}
        mobileCard={(r) => (
          <div className={p.stack} style={{ gap: 5 }}>
            <div className={p.spread}>
              <Link to={`/employee/students/${r.student_id}#materials`} className={p.link}>
                {r.student_name}
              </Link>
              <Chip tone={MATERIAL_STATUS[r.status].tone}>{MATERIAL_STATUS[r.status].zh}</Chip>
            </div>
            <span className={p.strong}>{r.name}</span>
            <span className={p.small}>
              {r.required ? "必需材料" : "选填材料"} · {processingText(r)}
            </span>
            <Button
              size="sm"
              kind="accent"
              style={{ alignSelf: "flex-start" }}
              onClick={() => nav(`/employee/students/${r.student_id}#materials`)}
            >
              {actionText(r)}
            </Button>
          </div>
        )}
      />
      {q.data && <Pager paging={pg} total={q.data.total} onRefresh={() => q.refetch()} refreshing={q.isFetching} />}
    </div>
  );
}
