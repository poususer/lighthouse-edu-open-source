import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { request } from "../../shared/api-client";
import { dayjs } from "../../shared/format";
import type { S } from "../../shared/types";
import {
  Chip,
  DataTable,
  Drawer,
  Facts,
  inputCls,
  PageHead,
  Pager,
  Search,
  Segmented,
  Toolbar,
  usePaging,
} from "../../shared/ui/kit";
import p from "../../shared/ui/page.module.css";
import a from "./admin.module.css";

type AuditLog = S["AuditLog"];
type ResultFilter = AuditLog["result"] | "all";

const RESULT = {
  success: { zh: "成功", tone: "green" },
  failed: { zh: "失败", tone: "red" },
} as const;

const ACTOR_KIND = {
  user: "本人",
  ai: "AI 代操作",
  visitor: "访客",
  anonymous: "匿名",
  system: "系统",
} as const;

function actor(log: AuditLog) {
  if (log.actor_user_id != null) {
    return `${ACTOR_KIND[log.actor_kind] ?? log.actor_kind} · #${log.actor_user_id}`;
  }
  if (log.actor_key) return `${ACTOR_KIND[log.actor_kind] ?? log.actor_kind} · ${log.actor_key}`;
  return ACTOR_KIND[log.actor_kind] ?? log.actor_kind;
}

function fieldValue(value: unknown) {
  if (value == null) return "—";
  const text = typeof value === "string" ? value : JSON.stringify(value);
  return text.length > 120 ? `${text.slice(0, 120)}…` : text;
}

export function Component() {
  const [result, setResult] = useState<ResultFilter>("all");
  const [operationId, setOperationId] = useState("");
  const [objectType, setObjectType] = useState("");
  const [objectId, setObjectId] = useState("");
  const [actorId, setActorId] = useState("");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [open, setOpen] = useState<AuditLog | null>(null);
  const pg = usePaging("admin.audit-logs");

  const q = useQuery({
    queryKey: [
      "admin", "audit-logs", result, operationId, objectType, objectId,
      actorId, startDate, endDate, pg.params,
    ],
    placeholderData: keepPreviousData,
    queryFn: async () =>
      (await request<S["AuditLogPage"]>("listAuditLogs", {
        params: {
          result: result === "all" ? undefined : result,
          operation_id: operationId.trim() || undefined,
          object_type: objectType.trim() || undefined,
          object_id: objectId.trim() || undefined,
          actor_user_id: actorId.trim() ? Number(actorId) : undefined,
          start_time: startDate ? `${startDate}T00:00:00+08:00` : undefined,
          end_time: endDate ? `${endDate}T23:59:59+08:00` : undefined,
          ...pg.params,
        },
      })).data,
  });

  const reset = () => pg.reset();
  return (
    <div className={p.page}>
      <PageHead
        title="操作日志"
        sub="只读查询。记录业务写入、登录改密和敏感数据查看；正文、密码与令牌不记录。"
      />
      <Toolbar>
        <Segmented<ResultFilter>
          value={result}
          onChange={(v) => (setResult(v), reset())}
          options={[
            { value: "all", label: "全部" },
            { value: "success", label: "成功" },
            { value: "failed", label: "失败" },
          ]}
        />
        <Search
          value={operationId}
          placeholder="操作 ID，例如 updateLead"
          onChange={(v) => (setOperationId(v), reset())}
        />
        <input
          className={inputCls}
          value={actorId}
          inputMode="numeric"
          placeholder="操作人用户 ID"
          aria-label="操作人用户 ID"
          onChange={(e) => {
            setActorId(e.target.value.replace(/\D/g, ""));
            reset();
          }}
        />
      </Toolbar>
      <Toolbar>
        <input
          className={inputCls}
          value={objectType}
          placeholder="对象类型，例如 crm_lead"
          aria-label="对象类型"
          onChange={(e) => {
            setObjectType(e.target.value);
            reset();
          }}
        />
        <input
          className={inputCls}
          value={objectId}
          placeholder="对象 ID"
          aria-label="对象 ID"
          onChange={(e) => {
            setObjectId(e.target.value);
            reset();
          }}
        />
        <input
          className={inputCls}
          type="date"
          value={startDate}
          aria-label="开始日期"
          onChange={(e) => {
            setStartDate(e.target.value);
            reset();
          }}
        />
        <input
          className={inputCls}
          type="date"
          value={endDate}
          aria-label="结束日期"
          onChange={(e) => {
            setEndDate(e.target.value);
            reset();
          }}
        />
      </Toolbar>

      <DataTable
        rows={q.data?.items}
        loading={q.isPending}
        fetching={q.isFetching}
        error={q.error}
        rowKey={(r) => r.id}
        onRowClick={setOpen}
        empty="没有符合条件的操作记录"
        columns={[
          {
            key: "time",
            title: "时间",
            width: "8.5rem",
            render: (r) => (
              <span className={p.small}>{dayjs(r.create_time).format("MM-DD HH:mm:ss")}</span>
            ),
          },
          {
            key: "actor",
            title: "操作人",
            width: "minmax(0, 1.2fr)",
            render: (r) => (
              <span className={p.stack} style={{ gap: 0 }}>
                <span className={`${p.strong} ${p.clip}`}>{actor(r)}</span>
                <span className={`${p.small} ${p.clip}`}>{r.source_ip || "来源未知"}</span>
              </span>
            ),
          },
          {
            key: "operation",
            title: "操作",
            width: "minmax(0, 1.2fr)",
            render: (r) => (
              <span className={p.stack} style={{ gap: 0 }}>
                <span className={`${p.strong} ${p.clip}`}>{r.operation_id}</span>
                <span className={`${p.small} ${p.clip}`}>{r.action} · {r.http_method}</span>
              </span>
            ),
          },
          {
            key: "object",
            title: "对象",
            hideBelow: "md",
            render: (r) =>
              r.object_type
                ? `${r.object_type}${r.object_id ? ` #${r.object_id}` : ""}`
                : "—",
          },
          {
            key: "changes",
            title: "变更",
            width: "4.5rem",
            align: "right",
            render: (r) => (r.changes.length ? `${r.changes.length} 项` : "—"),
          },
          {
            key: "result",
            title: "结果",
            width: "4.5rem",
            render: (r) => <Chip tone={RESULT[r.result].tone}>{RESULT[r.result].zh}</Chip>,
          },
        ]}
        mobileCard={(r) => (
          <>
            <div className={p.spread}>
              <span className={p.strong}>{r.operation_id}</span>
              <Chip tone={RESULT[r.result].tone}>{RESULT[r.result].zh}</Chip>
            </div>
            <span className={p.small}>{dayjs(r.create_time).format("YYYY-MM-DD HH:mm:ss")}</span>
            <span className={p.small}>{actor(r)} · {r.action} {r.http_method}</span>
            {r.object_type && (
              <span className={p.small}>对象 {r.object_type}{r.object_id ? ` #${r.object_id}` : ""}</span>
            )}
            {r.changes.length > 0 && <span className={p.small}>变更 {r.changes.length} 项</span>}
          </>
        )}
      />
      {q.data && (
        <Pager
          paging={pg}
          total={q.data.total}
          onRefresh={() => q.refetch()}
          refreshing={q.isFetching}
        />
      )}

      <Drawer
        open={!!open}
        onClose={() => setOpen(null)}
        title={open?.operation_id ?? "操作详情"}
        sub={open ? `${dayjs(open.create_time).format("YYYY-MM-DD HH:mm:ss")} · ${open.result}` : undefined}
      >
        {open && (
          <div className={a.form}>
            <Facts
              items={[
                { k: "操作人", v: actor(open) },
                { k: "来源 IP", v: open.source_ip || "—" },
                { k: "请求 ID", v: open.request_id },
                { k: "对象", v: open.object_type ? `${open.object_type}${open.object_id ? ` #${open.object_id}` : ""}` : "—" },
                { k: "耗时", v: `${open.duration_ms} ms` },
                { k: "会话", v: open.chat_session_id || "—", span: 2 },
                { k: "路径", v: `${open.http_method} ${open.path}`, span: 2 },
                ...(open.error_code ? [{ k: "错误码", v: open.error_code, span: 2 as const }] : []),
              ]}
            />
            <div className={p.note} data-tone="sky">
              正文、密码和令牌不会写入日志；敏感表和敏感字段只显示是否变化。
            </div>
            <div className={p.stack}>
              <strong>字段变更</strong>
              {open.changes.length === 0 ? (
                <span className={p.muted}>该操作没有字段级变更。</span>
              ) : (
                open.changes.map((c, i) => (
                  <div key={`${c.object_type}-${c.object_id}-${c.field_name}-${i}`} className={p.stack} style={{ gap: 4, padding: "10px 12px", border: "1px solid var(--rule)", borderRadius: 10 }}>
                    <span className={p.strong}>
                      {c.object_type}{c.object_id ? ` #${c.object_id}` : ""} · {c.field_name}
                    </span>
                    {c.value_redacted ? (
                      <span className={p.small}>值已脱敏，仅记录该字段发生变化。</span>
                    ) : (
                      <span className={p.small}>
                        {fieldValue(c.old_value)} → {fieldValue(c.new_value)}
                      </span>
                    )}
                  </div>
                ))
              )}
            </div>
          </div>
        )}
      </Drawer>
    </div>
  );
}
