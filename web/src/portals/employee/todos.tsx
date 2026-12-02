import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { request } from "../../shared/api-client";
import { dayjs } from "../../shared/format";
import { PRIORITY, TODO_STATUS, TODO_TYPE } from "../../shared/labels";
import type { Page, S } from "../../shared/types";
import { Button, Chip, DataTable, errMsg, PageHead, Pager, Segmented, toast, Toolbar, usePaging } from "../../shared/ui/kit";
import p from "../../shared/ui/page.module.css";

type Todo = S["Todo"];
type Filter = Todo["status"] | "all";

/** 待办关联的业务页面。 */
function target(t: Todo) {
  if (t.related_type === "lead" && t.related_id) return `/employee/leads/${t.related_id}`;
  return TODO_TYPE[t.todo_type].to;
}

function dueText(t: Todo) {
  if (!t.due_time) return <span className={p.small}>未设期限</span>;
  const d = dayjs(t.due_time);
  const late = t.status !== "done" && t.status !== "cancelled" && d.isBefore(dayjs());
  return <span style={{ color: late ? "var(--red)" : undefined, fontSize: 13 }}>{d.format("M月D日 HH:mm")}{late ? " · 已逾期" : ""}</span>;
}

export function Component() {
  const qc = useQueryClient();
  const [filter, setFilter] = useState<Filter>("pending");
  const [type, setType] = useState<"" | Todo["todo_type"]>("");
  const pg = usePaging("employee.todos");

  const q = useQuery({
    queryKey: ["todos", "list", filter, type, pg.params],
    placeholderData: keepPreviousData,
    queryFn: async () =>
      (await request<Page<Todo>>("listTodos", {
        params: { status: filter === "all" ? undefined : filter, todo_type: type || undefined, ...pg.params },
      })).data,
  });
  const m = useMutation({
    mutationFn: async ({ t, status }: { t: Todo; status: Todo["status"] }) =>
      (await request<Todo>("updateTodo", { path: { todo_id: t.id }, data: { status } })).data,
    onSuccess: (t) => {
      toast(`已标记为「${TODO_STATUS[t.status].zh}」`);
      qc.invalidateQueries({ queryKey: ["todos"] });
      qc.invalidateQueries({ queryKey: ["today"] });
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  return (
    <div className={p.page}>
      <PageHead title="我的待办" sub="请假审批和心理预警会生成待办；处理完对应事项后会自动完成。" />
      <Toolbar>
        <Segmented<Filter>
          value={filter}
          onChange={(v) => { setFilter(v); pg.reset(); }}
          options={[
            { value: "pending", label: "待处理" },
            { value: "in_progress", label: "进行中" },
            { value: "done", label: "已完成" },
            { value: "cancelled", label: "已取消" },
            { value: "all", label: "全部" },
          ]}
        />
        <Segmented<"" | Todo["todo_type"]>
          value={type}
          onChange={(v) => { setType(v); pg.reset(); }}
          options={[{ value: "", label: "全部类型" }, ...(Object.keys(TODO_TYPE) as Todo["todo_type"][]).map((k) => ({ value: k, label: TODO_TYPE[k].zh }))]}
        />
      </Toolbar>

      <DataTable
        rows={q.data?.items}
        loading={q.isPending}
        fetching={q.isFetching}
        error={q.error}
        rowKey={(r) => r.id}
        sort={pg.sort}
        onSort={pg.setSort}
        empty="没有符合条件的待办"
        columns={[
          { key: "title", title: "事项", width: "minmax(0, 1.6fr)", render: (t) => (
            <span>
              <Link to={target(t)} className={p.link + " " + p.strong}>{t.title}</Link>
              {t.description && <span className={p.small + " " + p.clip}>{t.description}</span>}
            </span>
          ) },
          { key: "type", title: "类型", width: "6rem", hideBelow: "sm", render: (t) => TODO_TYPE[t.todo_type].zh },
          { key: "pri", sortKey: "priority", title: "优先级", width: "4.5rem", render: (t) => <Chip tone={PRIORITY[t.priority ?? "medium"].tone}>{PRIORITY[t.priority ?? "medium"].zh}</Chip> },
          { key: "due", sortKey: "due_time", title: "截止", width: "9rem", hideBelow: "md", render: dueText },
          { key: "status", title: "状态", width: "5rem", hideBelow: "sm", render: (t) => <Chip tone={TODO_STATUS[t.status].tone}>{TODO_STATUS[t.status].zh}</Chip> },
          { key: "act", title: "", width: "9.5rem", align: "right", render: (t) => (
            t.status === "pending" || t.status === "in_progress" ? (
              <span className={p.row} style={{ justifyContent: "flex-end" }}>
                {t.status === "pending" && <Button size="sm" disabled={m.isPending} onClick={() => m.mutate({ t, status: "in_progress" })}>开始处理</Button>}
                {t.status === "in_progress" && <Button size="sm" kind="primary" disabled={m.isPending} onClick={() => m.mutate({ t, status: "done" })}>完成</Button>}
              </span>
            ) : null
          ) },
        ]}
      />
      {q.data && <Pager paging={pg} total={q.data.total} onRefresh={() => q.refetch()} refreshing={q.isFetching} />}
    </div>
  );
}
