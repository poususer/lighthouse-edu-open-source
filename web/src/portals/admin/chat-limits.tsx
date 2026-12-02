import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { request } from "../../shared/api-client";
import type { S } from "../../shared/types";
import {
  Button,
  Card,
  Chip,
  ConfirmDialog,
  errMsg,
  PageHead,
  toast,
} from "../../shared/ui/kit";
import p from "../../shared/ui/page.module.css";
import a from "./admin.module.css";

type Impact = S["ChatQuotaImpactResponse"];
type ResetResult = S["ChatQuotaResetResponse"];
type Group = ResetResult["group"];

const GROUPS: Record<Group, {
  title: string;
  description: string;
  button: string;
}> = {
  students: {
    title: "学生",
    description: "清零所有学生今天的每日消息额度和各窗口计数。",
    button: "重置所有学生额度",
  },
  staff: {
    title: "员工与管理员",
    description: "清零员工及管理员今天的每日消息额度和各窗口计数。",
    button: "重置所有员工额度",
  },
  visitors: {
    title: "游客",
    description: "清零所有官网游客今天的每日消息额度和各窗口计数。",
    button: "重置所有游客额度",
  },
};

export function Component() {
  const qc = useQueryClient();
  const [selected, setSelected] = useState<Group | null>(null);
  const impactQ = useQuery({
    queryKey: ["admin", "chat-limits", "impact"],
    queryFn: async () =>
      (await request<Impact>("getChatQuotaImpact")).data,
  });
  const reset = useMutation({
    mutationFn: async (group: Group) =>
      (await request<ResetResult>("resetAllChatQuotas", {
        data: {
          scope: "today",
          group,
          reason: "管理员在 AI 限额页批量重置当天额度",
        },
      })).data,
    onSuccess: (result) => {
      toast(
        `已重置${GROUPS[result.group].title}：${result.affected_accounts} 个账号、${result.reset_windows} 个窗口`,
      );
      setSelected(null);
      qc.invalidateQueries({ queryKey: ["admin", "chat-limits"] });
    },
    onError: (error) => toast(errMsg(error), "err"),
  });

  const byGroup = new Map(
    impactQ.data?.groups.map((item) => [item.group, item]) ?? [],
  );
  const current = selected ? byGroup.get(selected) : undefined;

  return (
    <div className={p.page}>
      <PageHead
        title="AI 限额"
        sub="按北京时间当天批量重置额度。聊天消息、Dify 会话和账号身份都会保留。"
      />

      <Card
        title="今日重置影响"
        extra={
          <Chip tone="navy">
            {impactQ.data ? `${impactQ.data.date} · 当日额度` : "读取中"}
          </Chip>
        }
      >
        {impactQ.isError ? (
          <div className={p.note} data-tone="orange">
            {errMsg(impactQ.error, "暂时无法读取今天的影响数量")}
          </div>
        ) : (
          <div className={a.quotaGrid}>
            {(Object.keys(GROUPS) as Group[]).map((group) => {
              const meta = GROUPS[group];
              const item = byGroup.get(group);
              return (
                <section key={group} className={a.quotaCard}>
                  <div>
                    <h3>{meta.title}</h3>
                    <p>{meta.description}</p>
                  </div>
                  <dl className={a.quotaFacts}>
                    <div>
                      <dt>受影响账号</dt>
                      <dd>{item?.affected_accounts ?? "—"}</dd>
                    </div>
                    <div>
                      <dt>今天窗口</dt>
                      <dd>{item?.reset_windows ?? "—"}</dd>
                    </div>
                    <div>
                      <dt>已用消息</dt>
                      <dd>{item?.messages_used_before ?? "—"}</dd>
                    </div>
                  </dl>
                  <Button
                    kind="danger"
                    disabled={!item || reset.isPending}
                    onClick={() => setSelected(group)}
                  >
                    {meta.button}
                  </Button>
                </section>
              );
            })}
          </div>
        )}
      </Card>

      <ConfirmDialog
        open={selected !== null}
        title={selected ? `确认${GROUPS[selected].button}？` : "确认重置额度"}
        confirmText="确认批量重置"
        pending={reset.isPending}
        onClose={() => !reset.isPending && setSelected(null)}
        onConfirm={() => selected && reset.mutate(selected)}
      >
        <div className={a.form}>
          <div className={p.note} data-tone="orange">
            这会立即影响 {current?.affected_accounts ?? 0} 个账号，并清零
            {current?.reset_windows ?? 0} 个当天窗口计数。只重置今天的额度，不删除任何聊天消息。
          </div>
          <p className={p.small}>
            重置前这些账号今天共使用了 {current?.messages_used_before ?? 0} 条用户消息。
            操作会写入审计日志。
          </p>
        </div>
      </ConfirmDialog>
    </div>
  );
}
