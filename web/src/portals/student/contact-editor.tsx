import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { request } from "../../shared/api-client";
import type { Me } from "../../shared/auth";
import { Button, errMsg, Field, inputCls, Modal, toast } from "../../shared/ui/kit";
import p from "../../shared/ui/page.module.css";

const MOBILE = /^1[3-9]\d{9}$/;

function normalizeMobile(value: string) {
  const compact = value.trim().replace(/[\s-]/g, "");
  return compact.startsWith("+86") ? compact.slice(3) : compact;
}

export function ContactEditor({
  open,
  me,
  onClose,
}: {
  open: boolean;
  me: Me;
  onClose: () => void;
}) {
  const qc = useQueryClient();
  const [value, setValue] = useState(me.contact_info ?? "");
  const [touched, setTouched] = useState(false);

  useEffect(() => {
    if (open) {
      setValue(me.contact_info ?? "");
      setTouched(false);
    }
  }, [me.contact_info, open]);

  const normalized = normalizeMobile(value);
  const valid = MOBILE.test(normalized);
  const error = touched && !valid ? "请输入有效的中国大陆手机号" : undefined;

  const save = useMutation({
    mutationFn: async () =>
      (await request<Me>("updateMyContact", {
        data: { contact_info: value.trim() },
      })).data,
    onSuccess: (updated) => {
      qc.setQueryData(["me"], updated);
      toast("手机号已保存");
      onClose();
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  const submit = () => {
    setTouched(true);
    if (valid) save.mutate();
  };

  return (
    <Modal
      open={open}
      onClose={() => !save.isPending && onClose()}
      title="联系方式"
      footer={
        <>
          <Button onClick={onClose} disabled={save.isPending}>取消</Button>
          <Button
            kind="primary"
            type="submit"
            form="student-contact-form"
            disabled={save.isPending}
          >
            {save.isPending ? "正在保存" : "保存手机号"}
          </Button>
        </>
      }
    >
      <form
        id="student-contact-form"
        noValidate
        onSubmit={(event) => {
          event.preventDefault();
          submit();
        }}
      >
        <div className={p.stack}>
          <Field
            label="手机号 *"
            hint={error ?? "用于活动报名和必要时的人工联系，不会作为登录密码。"}
          >
            <input
              className={inputCls}
              type="tel"
              autoComplete="tel"
              maxLength={32}
              placeholder="请输入 11 位中国大陆手机号"
              value={value}
              aria-invalid={!!error}
              autoFocus
              onChange={(event) => setValue(event.target.value)}
              onBlur={() => setTouched(true)}
            />
          </Field>
        </div>
      </form>
    </Modal>
  );
}
