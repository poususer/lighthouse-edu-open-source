import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type CSSProperties } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { request } from "../../shared/api-client";
import { RequireRole, tokenStore } from "../../shared/auth";
import { ChatFloat } from "../../shared/chat-float";
import type { Page, S } from "../../shared/types";
import { ContactEditor } from "./contact-editor";
import css from "./student.module.css";

/** 学生端：顶部导航 + 底部 Tab；≤768px 只显示底部 Tab。反馈已从「办事」拆成独立入口。 */
const TABS = [
  { to: "/student", label: "首页", icon: "◎", end: true },
  { to: "/student/notifications", label: "通知", icon: "◉" },
  { to: "/student/discover", label: "发现", icon: "✧" },
  { to: "/student/progress", label: "进度", icon: "✈" },
  { to: "/student/scores", label: "成绩", icon: "≡" },
  { to: "/student/deadlines", label: "节点", icon: "◷" },
  { to: "/student/leave-requests", label: "请假", icon: "▤" },
  { to: "/student/feedback", label: "反馈", icon: "✉" },
  { to: "/student/materials", label: "材料", icon: "▣" },
];

export function Component() {
  const nav = useNavigate();
  const loc = useLocation();
  const qc = useQueryClient();
  const [contactOpen, setContactOpen] = useState(false);
  const unread = useQuery({
    queryKey: ["notifications", "unread"],
    refetchInterval: 60_000,
    queryFn: async () =>
      (await request<Page<S["Notification"]>>("listNotifications", { params: { unread_only: true, page_size: 1 } })).data.total,
  });
  const unreadCount = unread.data ?? 0;
  const badge = (extra?: CSSProperties) => (
    <span
      style={{
        display: "inline-block",
        minWidth: 16,
        padding: "0 4px",
        borderRadius: 999,
        background: "var(--orange)",
        color: "#fff",
        fontSize: 10.5,
        fontWeight: 700,
        lineHeight: "16px",
        textAlign: "center",
        fontVariantNumeric: "tabular-nums",
        ...extra,
      }}
    >
      {unreadCount > 99 ? "99+" : unreadCount}
    </span>
  );
  const logout = async () => {
    await request("logout").catch(() => undefined);
    tokenStore.clear();
    qc.clear();
    nav("/login", { replace: true });
  };

  return (
    <RequireRole roles={["student"]}>
      {(me) => (
        <div className={css.shell}>
          <header className={css.top}>
            <span className={css.brand}>
              <span className={css.mark}>粤</span>
              <b>学生中心</b>
            </span>
            <nav className={css.topNav}>
              {TABS.map((t) => (
                <NavLink key={t.to} to={t.to} end={t.end}>
                  {t.label}
                  {t.to === "/student/notifications" && unreadCount > 0 && badge({ marginLeft: 4 })}
                </NavLink>
              ))}
            </nav>
            <button className={css.logout} onClick={() => setContactOpen(true)}>
              {me.contact_info ? "手机号" : "补手机号"}
            </button>
            <button className={css.logout} onClick={logout}>退出</button>
          </header>
          <main className={css.main}>
            <Outlet context={me} />
          </main>
          <nav className={css.tabs} aria-label="学生端导航"
               style={{ gridTemplateColumns: `repeat(${TABS.length}, 1fr)` }}>
            {TABS.map((t) => (
              <NavLink key={t.to} to={t.to} end={t.end}>
                <span aria-hidden style={t.to === "/student/notifications" ? { position: "relative" } : undefined}>
                  {t.icon}
                  {t.to === "/student/notifications" && unreadCount > 0 && badge({ position: "absolute", top: -4, right: -12 })}
                </span>
                {t.label}
              </NavLink>
            ))}
          </nav>
          <ChatFloat
            channel="student"
            title="AI 助手"
            sub="查进度、问成绩、请假反馈，直接说就行"
            label="AI"
            aboveTabs
            pagePath="/student/assistant"
            defaultOpen={!!(loc.state as { chat?: boolean } | null)?.chat}
          />
          <ContactEditor
            open={contactOpen}
            me={me}
            onClose={() => setContactOpen(false)}
          />
        </div>
      )}
    </RequireRole>
  );
}
