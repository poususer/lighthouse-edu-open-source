import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { request } from "../../shared/api-client";
import { dayjs } from "../../shared/format";
import type { Page, S } from "../../shared/types";
import { Button, errMsg, PageHead, Pager, Segmented, toast, Toolbar, usePaging } from "../../shared/ui/kit";
import { BoardState, Skeleton } from "../../shared/ui/state";
import p from "../../shared/ui/page.module.css";
import css from "./employee.module.css";

type Note = S["Notification"];

/** 通知关联的业务页面；不认识的类型不跳转。 */
function target(n: Note) {
  const t = n.related_type ?? "";
  if (t.includes("lead") && n.related_id) return `/employee/leads/${n.related_id}`;
  if (t.includes("leave")) return "/employee/leave-requests";
  if (t.includes("ticket") || t.includes("feedback")) return "/employee/tickets";
  if (t.includes("psych") || t.includes("alert")) return "/employee/psych-alerts";
  if (t.includes("report")) return "/employee/daily-reports";
  if (t.includes("todo")) return "/employee/todos";
  return null;
}

export function Component() {
  const nav = useNavigate();
  const qc = useQueryClient();
  const [unread, setUnread] = useState<"unread" | "all">("unread");
  const pg = usePaging("employee.notifications");

  const q = useQuery({
    queryKey: ["notifications", "list", unread, pg.params],
    placeholderData: keepPreviousData,
    queryFn: async () =>
      (await request<Page<Note>>("listNotifications", { params: { unread_only: unread === "unread", ...pg.params } })).data,
  });
  const read = useMutation({
    mutationFn: async (ids: number[]) => {
      for (const id of ids) await request("readNotification", { path: { notification_id: id } });
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["notifications"] }),
    onError: (e) => toast(errMsg(e), "err"),
  });

  const open = (n: Note) => {
    if (!n.read_time) read.mutate([n.id]);
    const to = target(n);
    if (to) nav(to);
  };
  const unreadIds = (q.data?.items ?? []).filter((n) => !n.read_time).map((n) => n.id);

  return (
    <div className={p.page}>
      <PageHead
        title="通知"
        sub="审批结果、反馈进展和系统提醒。"
        actions={unreadIds.length > 0 && (
          <Button disabled={read.isPending} onClick={() => read.mutate(unreadIds, { onSuccess: () => toast("本页已全部标为已读") })}>本页全部标为已读</Button>
        )}
      />
      <Toolbar>
        <Segmented<"unread" | "all"> value={unread} onChange={(v) => { setUnread(v); pg.reset(); }} options={[{ value: "unread", label: "未读" }, { value: "all", label: "全部" }]} />
      </Toolbar>

      {q.isPending && <Skeleton h={160} />}
      {q.isError && <BoardState code="加载失败" title={errMsg(q.error)} />}
      {q.data?.items.length === 0 && <BoardState code="暂无" title={unread === "unread" ? "没有未读通知" : "还没有通知"} />}
      <div className={css.cards}>
        {q.data?.items.map((n) => (
          <button key={n.id} className={css.itemCard} data-unread={!n.read_time || undefined} onClick={() => open(n)}>
            <span />
            <span>
              <b>{n.title}</b>
              <p>{n.content}</p>
            </span>
            <span className={p.small}>{n.create_time ? dayjs(n.create_time).format("M月D日 HH:mm") : ""}</span>
          </button>
        ))}
      </div>
      {q.data && <Pager paging={pg} total={q.data.total} onRefresh={() => q.refetch()} refreshing={q.isFetching} />}
    </div>
  );
}
