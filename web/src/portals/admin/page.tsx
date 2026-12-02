import { RequireRole } from "../../shared/auth";
import { GatePending } from "../../shared/forbidden";
import { StaffShell, type NavItem } from "../../shared/shell/staff-shell";

const MENU: NavItem[] = [
  { to: "/admin/users", label: "用户管理" },
  { to: "/admin/organizations", label: "组织架构" },
  { to: "/admin/courses", label: "课程管理" },
  { to: "/admin/events", label: "活动管理" },
  { to: "/admin/audit-logs", label: "操作日志" },
  { to: "/admin/ai-quality", label: "AI 质量" },
  { to: "/admin/chat-limits", label: "AI 限额" },
];

export function Component() {
  return (
    <RequireRole roles={["admin"]}>
      {(me) => <StaffShell me={me} title="管理后台" groups={[{ items: MENU }]} />}
    </RequireRole>
  );
}

export function Pending() {
  return <GatePending title="管理后台页面正在建设" />;
}
