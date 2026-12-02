import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { request } from "../../shared/api-client";
import { homeFor, tokenStore } from "../../shared/auth";
import { dayjs } from "../../shared/format";
import type { S } from "../../shared/types";
import { barcode } from "../../shared/ui/barcode";
import { SplitFlap } from "../../shared/ui/split-flap";
import { Stamp } from "../../shared/ui/stamp";
import t from "../../shared/ui/ticket.module.css";
import css from "./login.module.css";

const ROLE: Record<S["CurrentUser"]["role_code"], string> = {
  admin: "管理员",
  manager: "经理",
  team_leader: "组长",
  employee: "员工",
  student: "学生",
};

export function Component() {
  const nav = useNavigate();
  const [sp] = useSearchParams();
  const qc = useQueryClient();
  const [form, setForm] = useState({ username: "", password: "" });
  const [shake, setShake] = useState(0);

  const m = useMutation({
    mutationFn: async () => (await request<S["TokenResponse"]>("login", { data: form })).data,
    onSuccess: (r) => {
      tokenStore.set(r.access_token);
      qc.setQueryData(["me"], r.user);
      setTimeout(() => nav(sp.get("next") || homeFor(r.user), { replace: true }), 1100);
    },
    onError: () => setShake((n) => n + 1),
  });
  const user = m.data?.user;
  const err = (m.error as { response?: { data?: S["Error"] } } | null)?.response?.data?.message
    ?? (m.isError ? "暂时无法登录，请稍后再试" : null);

  return (
    <main className={css.page}>
      <div className={css.top}>
        <Link to="/site" className={css.back}>← 返回官网</Link>
        <span>{dayjs().format("YYYY年M月D日 dddd")}</span>
      </div>

      <div className={css.center}>
        <SplitFlap text={user ? `你好，${user.real_name}` : "欢迎登录"} length={6} size="xl" tone={user ? "accent" : "light"} className={css.flap} />

        <form
          key={shake}
          className={`${t.ticket} ${css.pass}`}
          data-state={m.isSuccess ? "torn" : m.isError ? "denied" : undefined}
          onSubmit={(e) => {
            e.preventDefault();
            m.mutate();
          }}
        >
          <div className={css.main}>
            <div className={css.band}>
              <span>粤教服务 · 内部系统</span>
              <span>员工 / 管理员 / 学生</span>
            </div>
            <div className={css.fields}>
              <label>
                <span className={t.label}>账号</span>
                <input
                  autoFocus
                  required
                  autoComplete="username"
                  value={form.username}
                  onChange={(e) => setForm({ ...form, username: e.target.value })}
                  disabled={m.isSuccess}
                />
              </label>
              <label>
                <span className={t.label}>密码</span>
                <input
                  required
                  type="password"
                  autoComplete="current-password"
                  value={form.password}
                  onChange={(e) => setForm({ ...form, password: e.target.value })}
                  disabled={m.isSuccess}
                />
              </label>
            </div>
            <p className={css.err} role="alert">{err ?? " "}</p>
          </div>

          <span className={t.perfV} />

          <div className={css.stub}>
            <span className={t.label}>身份</span>
            <b className={css.role}>{user ? ROLE[user.role_code] : "—"}</b>
            {user?.department && <small className={css.dept}>{user.department}</small>}
            <div className={t.barcode} style={{ ["--bars" as string]: barcode(user?.id ?? "lighthouse") }} />
            <button className={css.board} disabled={m.isPending || m.isSuccess}>
              {m.isPending ? "验证中…" : m.isSuccess ? "登录成功" : "登录"}
            </button>
            {m.isSuccess && <Stamp label="已验证" sub={dayjs().format("M月D日")} tone="blue" animate className={css.stamp} />}
          </div>
        </form>

        <p className={css.foot}>忘记密码请联系管理员重置。</p>
      </div>
    </main>
  );
}
