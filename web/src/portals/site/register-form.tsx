import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { request } from "../../shared/api-client";
import type { S } from "../../shared/types";
import { Stamp } from "../../shared/ui/stamp";
import t from "../../shared/ui/ticket.module.css";
import css from "./site.module.css";

/** 活动报名表单：活动弹窗和课程详情里共用。成功后盖「已报名」章。 */
export function RegisterForm({ event, onClose }: { event: S["Event"]; onClose: () => void }) {
  const qc = useQueryClient();
  const [form, setForm] = useState({ customer_name: "", contact_info: "", remark: "" });
  const m = useMutation({
    mutationFn: async () =>
      (await request<S["Registration"]>("registerForEvent", { path: { event_id: event.id }, data: form })).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["events"] }),
  });
  const err = (m.error as { response?: { data?: S["Error"] } } | null)?.response?.data?.message
    ?? (m.isError ? "提交失败，请稍后再试" : null);

  if (m.isSuccess) {
    return (
      <div className={css.regDone}>
        <Stamp label="已报名" sub={`登记号 ${String(m.data.id).padStart(5, "0")}`} tone="blue" animate size="lg" />
        <p>{form.customer_name}，我们已经收到你的报名。顾问会通过 {form.contact_info} 与你确认。</p>
        <button className={css.ctaMain} onClick={onClose}>好的</button>
      </div>
    );
  }

  return (
    <form
      className={css.regForm}
      onSubmit={(e) => {
        e.preventDefault();
        m.mutate();
      }}
    >
      <label>
        <span className={t.label}>姓名</span>
        <input required maxLength={64} value={form.customer_name} onChange={(e) => setForm({ ...form, customer_name: e.target.value })} />
      </label>
      <label>
        <span className={t.label}>手机或微信</span>
        <input required maxLength={128} value={form.contact_info} onChange={(e) => setForm({ ...form, contact_info: e.target.value })} />
      </label>
      <label>
        <span className={t.label}>想了解什么（选填）</span>
        <textarea rows={2} maxLength={500} value={form.remark} onChange={(e) => setForm({ ...form, remark: e.target.value })} />
      </label>
      {err && <p className={css.err} role="alert">{err}</p>}
      <button className={css.ctaMain} disabled={m.isPending}>{m.isPending ? "提交中…" : "确认报名"}</button>
    </form>
  );
}
