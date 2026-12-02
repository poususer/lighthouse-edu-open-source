import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { api, request } from "./api-client";
import type { S } from "./types";
import { Forbidden } from "./forbidden";
import { PasswordGate } from "./password-gate";

const KEY = "lh.token";

export const tokenStore = {
  get: () => localStorage.getItem(KEY),
  set: (t: string) => localStorage.setItem(KEY, t),
  clear: () => localStorage.removeItem(KEY),
};

api.interceptors.request.use((config) => {
  const t = tokenStore.get();
  if (t) config.headers.set("Authorization", `Bearer ${t}`);
  return config;
});

api.interceptors.response.use(undefined, (error) => {
  const onLogin = location.pathname.startsWith("/login");
  if (error?.response?.status === 401 && tokenStore.get() && !onLogin) {
    tokenStore.clear();
    location.assign(`/login?next=${encodeURIComponent(location.pathname)}`);
  }
  return Promise.reject(error);
});

export type Me = S["CurrentUser"];
export type Role = Me["role_code"];

export function useMe() {
  return useQuery({
    queryKey: ["me"],
    enabled: !!tokenStore.get(),
    staleTime: 5 * 60_000,
    queryFn: async () => (await request<Me>("getMe")).data,
  });
}

/** 登录后默认落地页。 */
export function homeFor(me: Me) {
  if (me.role_code === "student") return "/student";
  if (me.role_code === "admin") return "/admin";
  return "/employee";
}

/** 需要登录；roles 不含当前角色时渲染 403（不静默跳转）。 */
export function RequireRole({ roles, children }: { roles: Role[]; children: (me: Me) => ReactNode }) {
  const loc = useLocation();
  const me = useMe();
  if (!tokenStore.get()) return <Navigate to={`/login?next=${encodeURIComponent(loc.pathname)}`} replace />;
  if (me.isPending) return null;
  if (me.isError || !me.data) return <Navigate to="/login" replace />;
  if (me.data.must_change_password) return <PasswordGate me={me.data} />;
  if (!roles.includes(me.data.role_code)) return <Forbidden />;
  return <>{children(me.data)}</>;
}

export const STAFF: Role[] = ["employee", "manager", "team_leader", "admin"];
