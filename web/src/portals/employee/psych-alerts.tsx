import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Link, useOutletContext } from "react-router-dom";
import { request } from "../../shared/api-client";
import type { Me } from "../../shared/auth";
import { dayjs } from "../../shared/format";
import { ALERT_STATUS, RISK, useStaffNames } from "../../shared/labels";
import type { Page, S } from "../../shared/types";
import { Button, Card, Chip, Drawer, errMsg, Facts, Field, inputCls, PageHead, Pager, Segmented, Select, toast, Toolbar, usePaging } from "../../shared/ui/kit";
import { BoardState, Skeleton } from "../../shared/ui/state";
import { Stamp } from "../../shared/ui/stamp";
import p from "../../shared/ui/page.module.css";
import css from "./employee.module.css";

type Alert = S["PsychAlert"];
type Filter = "active" | Alert["status"] | "all";

export function Component() {
  const me = useOutletContext<Me>();
  const { name } = useStaffNames();
  const [filter, setFilter] = useState<Filter>("active");
  const [risk, setRisk] = useState<"" | Alert["risk_level"]>("");
  const pg = usePaging("employee.psych");
  const [open, setOpen] = useState<Alert | null>(null);

  const q = useQuery({
    queryKey: ["psych", "alerts", filter, risk, pg.params],
    placeholderData: keepPreviousData,
    queryFn: async () => {
      // 「需关注」= 待跟进 + 跟进中，后端只支持单一状态，前端合并后按风险排序。
      if (filter === "active") {
        const [a, b] = await Promise.all(
          (["pending", "following"] as const).map(async (s) =>
            (await request<Page<Alert>>("listPsychAlerts", { params: { status: s, risk_level: risk || undefined, page_size: 100 } })).data.items),
        );
        const rank = { high: 0, medium: 1, low: 2 };
        const items = [...a, ...b].sort((x, y) => rank[x.risk_level] - rank[y.risk_level] || +new Date(y.create_time ?? 0) - +new Date(x.create_time ?? 0));
        return { items, total: items.length, page: 1, page_size: items.length || 1 } as Page<Alert>;
      }
      return (await request<Page<Alert>>("listPsychAlerts", {
        params: { status: filter === "all" ? undefined : filter, risk_level: risk || undefined, ...pg.params },
      })).data;
    },
  });

  return (
    <div className={p.page}>
      <PageHead title="心理预警" sub="AI 助手在学生对话中识别到的情绪风险。高危预警请当天联系学生。" />
      <Toolbar>
        <Segmented<Filter>
          value={filter}
          onChange={(v) => { setFilter(v); pg.reset(); }}
          options={[
            { value: "active", label: "需关注" },
            { value: "pending", label: "待跟进" },
            { value: "following", label: "跟进中" },
            { value: "resolved", label: "已解除" },
            { value: "dismissed", label: "已忽略" },
            { value: "all", label: "全部" },
          ]}
        />
        <Select value={risk} onChange={(e) => { setRisk(e.target.value as typeof risk); pg.reset(); }} aria-label="风险等级">
          <option value="">全部等级</option>
          <option value="high">高危</option>
          <option value="medium">中危</option>
          <option value="low">低危</option>
        </Select>
      </Toolbar>

      {q.isPending && <Skeleton h={200} />}
      {q.isError && <BoardState code="加载失败" title={errMsg(q.error)} />}
      {q.data?.items.length === 0 && <BoardState code="暂无" title={filter === "active" ? "目前没有需要关注的预警" : "没有符合条件的预警"} />}
      <div className={css.cards}>
        {q.data?.items.map((a) => (
          <button key={a.id} className={css.itemCard} onClick={() => setOpen(a)}>
            <span className={css.dot} data-risk={a.risk_level} />
            <span>
              <span className={p.row}>
                <b style={{ color: a.risk_level === "high" ? "var(--red)" : undefined }}>{RISK[a.risk_level].zh}</b>
                <span className={p.small}>学生 #{a.student_id}</span>
                <span className={p.small}>负责老师 {name(a.teacher_id)}</span>
              </span>
              <p>{a.trigger_reason}</p>
              {a.follow_record && <p className={p.small}>跟进：{a.follow_record}</p>}
            </span>
            <span className={p.stack} style={{ justifyItems: "end" }}>
              <Chip tone={ALERT_STATUS[a.status].tone}>{ALERT_STATUS[a.status].zh}</Chip>
              <span className={p.small}>{a.create_time ? dayjs(a.create_time).format("M月D日 HH:mm") : ""}</span>
            </span>
          </button>
        ))}
      </div>
      {q.data && filter !== "active" && <Pager paging={pg} total={q.data.total} onRefresh={() => q.refetch()} refreshing={q.isFetching} />}

      <AlertDrawer alert={open} me={me} onClose={() => setOpen(null)} />
    </div>
  );
}

/** 情绪分走势（0–100，越高越积极），纯 SVG。 */
function Spark({ records }: { records: S["PsychRecordBrief"][] }) {
  const pts = [...records]
    .filter((r) => r.emotion_score != null)
    .sort((a, b) => a.record_date.localeCompare(b.record_date))
    .slice(-14);
  if (pts.length < 2) return <p className={p.small}>记录太少，暂时画不出走势。</p>;
  const W = 300;
  const H = 80;
  const x = (i: number) => 8 + (i * (W - 16)) / (pts.length - 1);
  const y = (v: number) => H - 8 - ((v / 100) * (H - 16));
  const d = pts.map((r, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(r.emotion_score!).toFixed(1)}`).join(" ");
  return (
    <svg className={css.spark} viewBox={`0 0 ${W} ${H + 14}`} role="img" aria-label="近期情绪分走势">
      <line x1="0" x2={W} y1={y(40)} y2={y(40)} stroke="var(--red)" strokeDasharray="3 4" opacity="0.4" />
      <path d={`${d} L${x(pts.length - 1)},${H} L${x(0)},${H} Z`} fill="var(--sky)" />
      <path d={d} fill="none" stroke="var(--navy)" strokeWidth="2" strokeLinejoin="round" />
      {pts.map((r, i) => (
        <circle key={i} cx={x(i)} cy={y(r.emotion_score!)} r="3" fill={r.emotion_score! < 40 ? "var(--red)" : "var(--navy)"}>
          <title>{`${dayjs(r.record_date).format("M月D日")} ${r.emotion_tag ?? ""} ${r.emotion_score}`}</title>
        </circle>
      ))}
      <text x="8" y={H + 12} fontSize="10" fill="var(--muted)">{dayjs(pts[0].record_date).format("M/D")}</text>
      <text x={W - 8} y={H + 12} fontSize="10" fill="var(--muted)" textAnchor="end">{dayjs(pts[pts.length - 1].record_date).format("M/D")}</text>
    </svg>
  );
}

function AlertDrawer({ alert, me, onClose }: { alert: Alert | null; me: Me; onClose: () => void }) {
  const qc = useQueryClient();
  const { name, list: staff } = useStaffNames();
  const [record, setRecord] = useState("");
  const [teacher, setTeacher] = useState("");
  const [latest, setLatest] = useState<Alert | null>(null);
  const recordRef = useRef<HTMLTextAreaElement>(null);

  const profile = useQuery({
    queryKey: ["psych", "profile", alert?.student_id],
    enabled: !!alert,
    queryFn: async () => (await request<S["PsychProfile"]>("getPsychProfile", { path: { student_id: alert!.student_id } })).data,
  });
  const m = useMutation({
    mutationFn: async (status: S["PsychAlertUpdateRequest"]["status"]) =>
      (await request<Alert>("updatePsychAlert", {
        path: { alert_id: alert!.id },
        data: { status, follow_record: record.trim() || undefined, teacher_id: teacher ? Number(teacher) : undefined },
      })).data,
    onSuccess: (a) => {
      setLatest(a);
      setRecord("");
      toast(`已更新为「${ALERT_STATUS[a.status].zh}」`);
      qc.invalidateQueries({ queryKey: ["psych"] });
      qc.invalidateQueries({ queryKey: ["today"] });
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  const close = () => {
    onClose();
    setTimeout(() => {
      setRecord("");
      setTeacher("");
      setLatest(null);
    }, 250);
  };

  const a = latest && latest.id === alert?.id ? latest : alert;
  const active = a && (a.status === "pending" || a.status === "following");
  const boss = me.role_code !== "employee";
  const canDismiss = me.role_code === "manager" || me.role_code === "admin";
  const pf = profile.data;

  /** 后端要求任何状态变更都带跟进记录，前端先提示并聚焦到输入框。 */
  const act = (status: S["PsychAlertUpdateRequest"]["status"]) => {
    if (!record.trim()) {
      toast("请先填写本次跟进记录", "err");
      recordRef.current?.focus();
      return;
    }
    m.mutate(status);
  };

  return (
    <Drawer
      open={!!alert}
      onClose={close}
      wide
      title={a ? `${RISK[a.risk_level].zh}预警 · 学生 #${a.student_id}` : ""}
      sub={a && (
        <>
          <Chip tone={ALERT_STATUS[a.status].tone}>{ALERT_STATUS[a.status].zh}</Chip>
          <span>负责老师 {name(a.teacher_id)}</span>
          <Link className={p.link} to={`/employee/students/${a.student_id}/scores`}>查看成绩 →</Link>
        </>
      )}
      footer={a && active && (
        <>
          {canDismiss && <Button disabled={m.isPending} onClick={() => act("dismissed")}>误报，忽略</Button>}
          {a.status === "pending" && <Button kind="primary" disabled={m.isPending} onClick={() => act("following")}>开始跟进</Button>}
          <Button kind="accent" disabled={m.isPending} onClick={() => act("resolved")}>解除预警</Button>
        </>
      )}
    >
      {a && (
        <>
          <div className={p.stampBox}>
            <div className={p.stack}>
              <span className={p.muted}>触发原因</span>
              <div className={p.note} data-tone={a.risk_level === "high" ? "orange" : undefined}>{a.trigger_reason || "—"}</div>
            </div>
            {a.status === "resolved" && <Stamp className={p.stampCorner} label="已解除" tone="blue" size="lg" animate={!!latest} />}
          </div>
          {a.follow_record && (
            <div className={p.stack}>
              <span className={p.muted}>跟进记录</span>
              <div className={p.note} data-tone="sky">{a.follow_record}</div>
            </div>
          )}

          {active && (
            <div className={p.stack}>
              <Field label="本次跟进记录" hint="开始跟进、解除或忽略前都必须填写；内容会追加到跟进记录。">
                <textarea ref={recordRef} className={inputCls} rows={3} value={record} onChange={(e) => setRecord(e.target.value)} placeholder="如：已电话沟通，约下周面谈" />
              </Field>
              {boss && (
                <Field label="改派负责老师（选填）">
                  <Select value={teacher} onChange={(e) => setTeacher(e.target.value)}>
                    <option value="">不改派</option>
                    {staff.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
                  </Select>
                </Field>
              )}
            </div>
          )}

          <Card title="心理画像">
            {profile.isPending && <Skeleton h={120} />}
            {profile.isError && <BoardState code="加载失败" title={errMsg(profile.error, "心理画像暂时取不到")} />}
            {pf && (
              <div className={p.stack}>
                <Facts
                  items={[
                    { k: "整体风险", v: <Chip tone={RISK[pf.risk_level].tone}>{RISK[pf.risk_level].zh}</Chip> },
                    { k: "最近情绪", v: [pf.latest_emotion_tag, pf.emotion_score != null ? `${pf.emotion_score} 分` : ""].filter(Boolean).join(" · ") || "—" },
                    { k: "最近交流", v: pf.last_interaction_time ? dayjs(pf.last_interaction_time).format("M月D日 HH:mm") : "—" },
                    { k: "历史预警", v: `${pf.alerts.length} 条` },
                  ]}
                />
                <span className={p.muted}>情绪分走势（100 为最积极，虚线为 40 分警戒线）</span>
                <Spark records={pf.records} />
                {pf.records.some((r) => r.trigger_keywords?.length) && (
                  <div className={p.row}>
                    <span className={p.small}>近期关键词</span>
                    {Array.from(new Set(pf.records.flatMap((r) => r.trigger_keywords ?? []))).slice(0, 8).map((k) => <Chip key={k}>{k}</Chip>)}
                  </div>
                )}
              </div>
            )}
          </Card>
        </>
      )}
    </Drawer>
  );
}
