import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { request } from "../api-client";
import { tokenStore, type Me, type Role } from "../auth";
import { ChatFloat } from "../chat-float";
import type { Page, S } from "../types";
import { Drawer } from "../ui/kit";
import css from "./staff-shell.module.css";

export type NavItem = { to: string; label: string; roles?: Role[]; end?: boolean; sub?: boolean };
export type NavGroup = { label?: string; items: NavItem[] };

const ROLE: Record<Role, string> = {
  admin: "管理员",
  manager: "经理",
  team_leader: "组长",
  employee: "员工",
  student: "学生",
};

/** 员工门户与管理后台共用的外壳。 */
export function StaffShell({ me, title, groups }: { me: Me; title: string; groups: NavGroup[] }) {
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem("lh.nav") === "1");
  const [menuOpen, setMenuOpen] = useState(false);
  const nav = useNavigate();
  const loc = useLocation();
  // 详情页（如线索详情）不在任何菜单路径下，用来源页签保持左侧高亮。
  const stateBack = (loc.state as { back?: string } | null)?.back;
  const qc = useQueryClient();
  const unread = useQuery({
    queryKey: ["notifications", "unread-count"],
    refetchInterval: 60_000,
    queryFn: async () =>
      (await request<Page<S["Notification"]>>("listNotifications", { params: { unread_only: true, page_size: 1 } })).data.total,
  });
  const unreadCount = unread.data ?? 0;

  useEffect(() => setMenuOpen(false), [loc.pathname]);

  const toggle = () => {
    localStorage.setItem("lh.nav", collapsed ? "0" : "1");
    setCollapsed(!collapsed);
  };
  const logout = async () => {
    await request("logout").catch(() => undefined);
    tokenStore.clear();
    qc.clear();
    nav("/login", { replace: true });
  };

  const link = (i: NavItem, onClick?: () => void) => (
    <NavLink key={i.to} to={i.to} end={i.end}
      className={({ isActive }) => `${css.item}${isActive || i.to === stateBack ? " active" : ""}`}
      data-sub={i.sub || undefined} title={i.label} onClick={onClick}>
      <span className={css.dot} aria-hidden>{i.label.slice(0, 1)}</span>
      <span className={css.label}>{i.label}</span>
      {i.to.endsWith("/notifications") && !!unread.data && <span className={css.badge}>{unread.data}</span>}
    </NavLink>
  );
  const visibleGroups = groups
    .map((group) => ({
      ...group,
      items: group.items.filter((i) => !i.roles || i.roles.includes(me.role_code)),
    }))
    .filter((group) => group.items.length > 0);
  const renderGroups = (onClick?: () => void) =>
    visibleGroups.map((group) => (
      <section key={group.label ?? "default"} className={css.group} aria-label={group.label}>
        {group.label && <div className={css.groupLabel}>{group.label}</div>}
        {group.items.map((i) => link(i, onClick))}
      </section>
    ));

  return (
    <div className={css.shell} data-collapsed={collapsed || undefined}>
      <aside className={css.side}>
        <div className={css.logo}>
          <span className={css.mark}>粤</span>
          <span className={css.logoText}>
            <b>粤教服务</b>
            <small>{title}</small>
          </span>
        </div>
        <nav className={css.menu}>
          {renderGroups()}
        </nav>
        <button className={css.collapse} onClick={toggle} aria-label={collapsed ? "展开侧边栏" : "收起侧边栏"}>
          {collapsed ? "»" : "« 收起菜单"}
        </button>
      </aside>

      <div className={css.body}>
        <header className={css.top}>
          <button className={css.menuBtn} onClick={() => setMenuOpen(true)} aria-label="打开菜单" aria-expanded={menuOpen}>☰</button>
          <Link
            to="/employee/notifications"
            className={css.who}
            title="通知"
            aria-label={`通知${unreadCount ? `，${unreadCount} 条未读` : ""}`}
          >
            <span className={css.avatarWrap}>
              <span className={css.avatar}>{me.real_name.slice(-1)}</span>
              {unreadCount > 0 && (
                <span className={css.avatarBadge}>{unreadCount > 99 ? "99+" : unreadCount}</span>
              )}
            </span>
            <span>
              <b>{me.real_name}</b>
              <small>{ROLE[me.role_code]}{me.department ? ` · ${me.department}` : ""}</small>
            </span>
          </Link>
          <button className={css.logout} onClick={logout}>退出</button>
        </header>
        <main className={css.main}>
          <Outlet context={me} />
        </main>
      </div>
      <Drawer
        open={menuOpen}
        onClose={() => setMenuOpen(false)}
        side="left"
        title={title}
        sub={`${me.real_name} · ${ROLE[me.role_code]}${me.department ? ` · ${me.department}` : ""}`}
      >
        <nav className={css.sheetNav}>
          {renderGroups(() => setMenuOpen(false))}
        </nav>
      </Drawer>
      <ChatFloat
        channel="employee"
        title="AI 助手"
        sub="查线索、记跟进、写日报、批请假，直接说就行"
        label="AI"
        pagePath="/employee/assistant"
        defaultOpen={!!(loc.state as { chat?: boolean } | null)?.chat}
      />
    </div>
  );
}
