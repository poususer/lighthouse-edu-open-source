import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { request } from "../../shared/api-client";
import { dayjs } from "../../shared/format";
import type { Page, S } from "../../shared/types";
import { Button, errMsg, PageHead, Pager, Segmented, toast, Toolbar, usePaging } from "../../shared/ui/kit";
import { BoardState, Skeleton } from "../../shared/ui/state";
import pg from "./pages.module.css";

type Note = S["Notification"];

/**
 * 通知关联的学生页面；按 related_type 包含关系匹配，不认识的类型不跳转。
 * 注意：反馈已从办事页拆成独立入口，工单/反馈类通知跳 `/student/feedback`。
 */
function target(n: Note) {
  const t = n.related_type ?? "";
  if (t.includes("leave")) return "/student/leave-requests";
  if (t.includes("ticket") || t.includes("feedback")) return "/student/feedback";
  if (t.includes("deadline")) return "/student/deadlines";
  if (t.includes("progress")) return "/student/progress";
  if (t.includes("material")) return "/student/materials";
  return null;
}

export function Component() {
  const nav = useNavigate();
  const qc = useQueryClient();
  const [unread, setUnread] = useState<"unread" | "all">("unread");
  const paging = usePaging("student.notifications");

  const q = useQuery({
    queryKey: ["notifications", "list", "student", unread, paging.params],
    placeholderData: keepPreviousData,
    queryFn: async () =>
      (await request<Page<Note>>("listNotifications", { params: { unread_only: unread === "unread", ...paging.params } })).data,
  });
  const read = useMutation({
    mutationFn: async (ids: number[]) => {
      for (const id of ids) await request("readNotification", { path: { notification_id: id } });
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["notifications"] }),
    onError: (e) => toast(errMsg(e), "err"),
  });

  /** 先标已读再跳转；标已读失败也照常跳转，不卡在列表。 */
  const open = async (n: Note) => {
    if (!n.read_time) {
      try {
        await read.mutateAsync([n.id]);
      } catch {
        // onError 已提示，继续跳转。
      }
    }
    const to = target(n);
    if (to) nav(to);
  };
  const unreadIds = (q.data?.items ?? []).filter((n) => !n.read_time).map((n) => n.id);

  return (
    <div className={pg.page}>
      <PageHead
        title="通知"
        sub="审批结果、反馈进展和学业提醒。"
        actions={unreadIds.length > 0 && (
          <Button disabled={read.isPending} onClick={() => read.mutate(unreadIds, { onSuccess: () => toast("本页已全部标为已读") })}>本页全部标为已读</Button>
        )}
      />
      <Toolbar>
        <Segmented<"unread" | "all"> value={unread} onChange={(v) => { setUnread(v); paging.reset(); }} options={[{ value: "unread", label: "未读" }, { value: "all", label: "全部" }]} />
      </Toolbar>

      {q.isPending && <Skeleton h={120} />}
      {q.isError && <BoardState code="加载失败" title={errMsg(q.error, "通知暂时取不到")} hint="请稍后刷新重试。" />}
      {q.data?.items.length === 0 && <BoardState code="暂无" title={unread === "unread" ? "没有未读通知" : "还没有通知"} hint="审批结果和反馈进展会显示在这里。" />}

      <ul className={pg.items}>
        {q.data?.items.map((n) => (
          <li key={n.id}>
            <button
              className={pg.item}
              style={!n.read_time ? { borderLeft: "3px solid var(--orange)" } : undefined}
              onClick={() => open(n)}
            >
              <span className={pg.itemHead}>
                <b>{n.title}</b>
                {!n.read_time && <span className={pg.em}>未读</span>}
              </span>
              <span className={pg.itemLine}>{n.content}</span>
              <small>{n.create_time ? dayjs(n.create_time).format("M月D日 HH:mm") : ""}</small>
            </button>
          </li>
        ))}
      </ul>
      {q.data && <Pager paging={paging} total={q.data.total} onRefresh={() => q.refetch()} refreshing={q.isFetching} />}
    </div>
  );
}
