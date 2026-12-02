import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { request } from "./api-client";
import type { Me } from "./auth";
import { Button, errMsg, Field, FormGrid, inputCls, toast } from "./ui/kit";
import css from "./password-gate.module.css";

/** 管理员新建的学生账号首次登录必须先改密；后端会拦截除改密外的接口。 */
export function PasswordGate({ me }: { me: Me }) {
  const qc = useQueryClient();
  const [f, setF] = useState({ old_password: "", new_password: "", confirm: "" });
  const [tried, setTried] = useState(false);

  const errs: Partial<Record<keyof typeof f, string>> = {};
  if (!f.old_password) errs.old_password = "请填写当前密码";
  if (!f.new_password) errs.new_password = "请设置新密码";
  else if (f.new_password.length < 8) errs.new_password = `至少 8 位，当前 ${f.new_password.length} 位`;
  if (f.confirm !== f.new_password) errs.confirm = "两次输入的新密码不一致";
  const show = (k: keyof typeof f) => (tried ? errs[k] : undefined);

  const m = useMutation({
    mutationFn: async () => request("changePassword", {
      data: { old_password: f.old_password, new_password: f.new_password },
    }),
    onSuccess: async () => {
      toast("密码已修改");
      await qc.invalidateQueries({ queryKey: ["me"] });
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  return (
    <main className={css.wrap}>
      <form
        className={css.card}
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          setTried(true);
          if (Object.keys(errs).length === 0) m.mutate();
        }}
      >
        <h1>首次登录，请修改密码</h1>
        <p>
          {me.real_name}，你的账号由管理员创建，初始密码只能用于登录一次。
          修改后即可进入学生中心。
        </p>
        <FormGrid>
          <Field label="当前密码" span={2}>
            <input
              className={inputCls}
              type="password"
              autoFocus
              autoComplete="current-password"
              value={f.old_password}
              aria-invalid={!!show("old_password")}
              onChange={(e) => setF({ ...f, old_password: e.target.value })}
            />
            {show("old_password") && <small className={css.err}>{show("old_password")}</small>}
          </Field>
          <Field label="新密码" span={2} hint="至少 8 位">
            <input
              className={inputCls}
              type="password"
              autoComplete="new-password"
              value={f.new_password}
              aria-invalid={!!show("new_password")}
              onChange={(e) => setF({ ...f, new_password: e.target.value })}
            />
            {show("new_password") && <small className={css.err}>{show("new_password")}</small>}
          </Field>
          <Field label="再次输入新密码" span={2}>
            <input
              className={inputCls}
              type="password"
              autoComplete="new-password"
              value={f.confirm}
              aria-invalid={!!show("confirm")}
              onChange={(e) => setF({ ...f, confirm: e.target.value })}
            />
            {show("confirm") && <small className={css.err}>{show("confirm")}</small>}
          </Field>
        </FormGrid>
        <Button kind="primary" type="submit" disabled={m.isPending}>
          {m.isPending ? "正在修改…" : "修改密码并进入"}
        </Button>
      </form>
    </main>
  );
}
