import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { request } from "../../shared/api-client";
import { AssistantLayout } from "../../shared/assistant";
import css from "../../shared/assistant.module.css";
import { dayjs, daysUntil } from "../../shared/format";
import { DEADLINE_TYPE } from "../../shared/labels";
import type { S } from "../../shared/types";
import { Card } from "../../shared/ui/kit";

type Deadline = S["Deadline"];

const isOpen = (d: Deadline) => d.status === "pending" || d.status === "reminded";

const QUICK = [
  { to: "/student/progress", icon: "✈", title: "申请进度", hint: "当前申请走到哪一步" },
  { to: "/student/scores", icon: "≡", title: "我的成绩", hint: "课程与考试分数" },
  { to: "/student/deadlines", icon: "◷", title: "截止节点", hint: "近期要交的材料" },
  { to: "/student/leave-requests", icon: "▤", title: "请假申请", hint: "提交和查看审批" },
  { to: "/student/feedback", icon: "✉", title: "反馈", hint: "投诉、建议或咨询" },
];

export function Component() {
  const q = useQuery({
    queryKey: ["student", "deadlines"],
    queryFn: async () => (await request<Deadline[]>("listMyDeadlines")).data,
  });
  const upcoming = (q.data ?? [])
    .filter(isOpen)
    .sort((a, b) => +new Date(a.deadline) - +new Date(b.deadline))
    .slice(0, 3);

  return (
    <AssistantLayout
      channel="student"
      title="AI 助手"
      sub="查进度、问成绩、请假反馈，直接说就行。"
      side={
        <>
          <Card title="快捷入口">
            <div className={css.quick}>
              {QUICK.map((x) => (
                <Link key={x.to} className={css.quickItem} to={x.to}>
                  <span className={css.quickIcon} aria-hidden>{x.icon}</span>
                  <span>
                    <b>{x.title}</b>
                    <small>{x.hint}</small>
                  </span>
                </Link>
              ))}
            </div>
          </Card>

          <Card title="近期节点">
            {q.isPending && <span className={css.muted}>加载中…</span>}
            {!q.isPending && upcoming.length === 0 && <span className={css.muted}>暂无待完成节点</span>}
            {upcoming.length > 0 && (
              <ul className={css.infoList}>
                {upcoming.map((d) => {
                  const left = daysUntil(d.deadline);
                  return (
                    <li key={d.id}>
                      <b>{d.title}</b>
                      <small>
                        {DEADLINE_TYPE[d.deadline_type]} · {dayjs(d.deadline).format("M月D日")}
                        {left >= 0 ? ` · 还有 ${left} 天` : ` · 已过期 ${-left} 天`}
                      </small>
                    </li>
                  );
                })}
              </ul>
            )}
            <Link className={css.more} to="/student/deadlines">查看全部节点 →</Link>
          </Card>

          <Card title="AI 能做什么">
            <ul className={css.caps}>
              <li>查申请进度、成绩、截止节点和通知</li>
              <li>提交请假、反馈、活动报名</li>
              <li>办理前会逐项追问，提交前请你确认</li>
            </ul>
          </Card>
        </>
      }
    />
  );
}
