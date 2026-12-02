import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { request } from "../../shared/api-client";
import { dayjs } from "../../shared/format";
import type { S } from "../../shared/types";
import {
  Button,
  Card,
  Chip,
  DataTable,
  Drawer,
  errMsg,
  Facts,
  Field,
  FormGrid,
  inputCls,
  PageHead,
  Segmented,
  Select,
  Toolbar,
  toast,
} from "../../shared/ui/kit";
import p from "../../shared/ui/page.module.css";
import a from "./admin.module.css";

type Feedback = S["AnswerFeedback"];
type Metrics = S["ConversationQualityMetrics"];
type FeedbackStatus = Feedback["status"];
type StatusFilter = FeedbackStatus | "all";
type ChannelFilter = Feedback["channel"] | "all";
type Range = "7" | "30" | "90";

const CHANNEL: Record<Feedback["channel"], string> = {
  site: "官网",
  student: "学生",
  employee: "员工",
};

const STATUS: Record<FeedbackStatus, { zh: string; tone: "orange" | "navy" | "green" }> = {
  open: { zh: "待处理", tone: "orange" },
  reviewed: { zh: "已查看", tone: "navy" },
  resolved: { zh: "已解决", tone: "green" },
};

/** 状态只能向前：open → reviewed → resolved。 */
const RANK: Record<FeedbackStatus, number> = { open: 0, reviewed: 1, resolved: 2 };

const pct = (v?: number) => `${((v ?? 0) * 100).toFixed(1)}%`;
const num = (v?: number) => (v ?? 0).toLocaleString("zh-CN");
const text = (v?: string | null) => v?.trim() || "—";

export function Component() {
  const [range, setRange] = useState<Range>("7");
  const [status, setStatus] = useState<StatusFilter>("open");
  const [channel, setChannel] = useState<ChannelFilter>("all");
  const [open, setOpen] = useState<Feedback | null>(null);

  const metricsQ = useQuery({
    queryKey: ["admin", "ai-quality", "metrics", range],
    queryFn: async () =>
      (await request<Metrics>("getConversationQualityMetrics", {
        params: { days: Number(range) },
      })).data,
  });

  const feedbackQ = useQuery({
    queryKey: ["admin", "ai-quality", "feedback", status, channel],
    queryFn: async () =>
      (await request<S["AnswerFeedbackList"]>("listAnswerFeedback", {
        params: {
          status: status === "all" ? undefined : status,
          channel: channel === "all" ? undefined : channel,
          limit: 100,
        },
      })).data,
  });

  const m = metricsQ.data;
  const total = feedbackQ.data?.total ?? 0;

  return (
    <div className={p.page}>
      <PageHead
        title="AI 质量"
        sub="AI 回答与动作执行的质量概览、低分反馈处置和未解决热点。数据来自线上对话记录。"
      />

      <Card
        title="对话质量概览"
        extra={
          <Segmented<Range>
            value={range}
            onChange={setRange}
            options={[
              { value: "7", label: "近 7 天" },
              { value: "30", label: "近 30 天" },
              { value: "90", label: "近 90 天" },
            ]}
          />
        }
      >
        {metricsQ.isError ? (
          <div className={p.note} data-tone="orange">
            {errMsg(metricsQ.error, "指标暂时取不到")}
          </div>
        ) : m ? (
          <>
            <div className={p.stats}>
              <div className={p.stat}>
                <small>动作尝试</small>
                <b style={{ fontSize: 24 }}>{num(m.actions.attempts)}</b>
              </div>
              <div className={p.stat}>
                <small>成功率</small>
                <b style={{ fontSize: 24 }}>{pct(m.actions.success_rate)}</b>
              </div>
              <div className={p.stat}>
                <small>失败率</small>
                <b style={{ fontSize: 24, color: m.actions.tool_failure_rate > 0 ? "var(--red)" : undefined }}>
                  {pct(m.actions.tool_failure_rate)}
                </b>
              </div>
              <div className={p.stat}>
                <small>p95 延迟</small>
                <b style={{ fontSize: 24 }}>{num(m.actions.p95_latency_ms)} ms</b>
              </div>
              <div className={p.stat}>
                <small>缓存命中率</small>
                <b style={{ fontSize: 24 }}>{pct(m.cache.hit_rate)}</b>
              </div>
              <div className={p.stat}>
                <small>命中 / 未命中</small>
                <b style={{ fontSize: 24 }}>{num(m.cache.hits)} / {num(m.cache.misses)}</b>
              </div>
              <div className={p.stat}>
                <small>未解决反馈</small>
                <b style={{ fontSize: 24, color: m.unresolved_count > 0 ? "var(--orange)" : undefined }}>
                  {num(m.unresolved_count)}
                </b>
              </div>
            </div>
            <p className={p.small} style={{ margin: "10px 0 0" }}>
              近 {m.days} 天动作执行与缓存统计；成功率、失败率按可判定结果（成功 + 失败）计算。
            </p>
          </>
        ) : (
          <span className={p.muted}>正在加载…</span>
        )}
      </Card>

      <Card
        title="未解决热点"
        extra={<span className={p.small}>按出现次数倒序 · 共 {num(m?.unresolved_count)} 条未解决</span>}
      >
        {metricsQ.isPending ? (
          <span className={p.muted}>正在加载…</span>
        ) : m?.top_unresolved?.length ? (
          <>
            {m.top_unresolved.map((h, i) => (
              <div
                key={`${h.question}-${i}`}
                className={p.spread}
                style={{ padding: "10px 0", borderTop: i ? "1px solid var(--rule)" : undefined }}
              >
                <span className={p.strong} style={{ minWidth: 0, overflowWrap: "anywhere" }}>{h.question}</span>
                <span className={p.row} style={{ flexShrink: 0 }}>
                  <Chip tone="orange">{h.count} 次</Chip>
                  <span className={p.small}>最后 {dayjs(h.last_seen).format("MM-DD HH:mm")}</span>
                </span>
              </div>
            ))}
            <p className={p.small} style={{ margin: "10px 0 0" }}>
              按问题原文聚合，不区分上方时间范围。同类问题出现得多，通常是最该补的知识点。
            </p>
          </>
        ) : (
          <span className={p.muted}>暂无未解决热点。</span>
        )}
      </Card>

      <Card
        title="差评队列"
        extra={<span className={p.small}>共 {num(total)} 条 · 显示最近 100 条</span>}
      >
        <Toolbar>
          <Segmented<StatusFilter>
            value={status}
            onChange={setStatus}
            options={[
              { value: "open", label: "待处理" },
              { value: "reviewed", label: "已查看" },
              { value: "resolved", label: "已解决" },
              { value: "all", label: "全部" },
            ]}
          />
          <Select
            value={channel}
            aria-label="来源通道"
            onChange={(e) => setChannel(e.target.value as ChannelFilter)}
          >
            <option value="all">全部通道</option>
            <option value="site">官网</option>
            <option value="student">学生</option>
            <option value="employee">员工</option>
          </Select>
        </Toolbar>
        {total > 100 && (
          <div className={p.small} style={{ marginBottom: 10 }}>
            当前筛选共 {num(total)} 条，列表只显示最近 100 条。
          </div>
        )}
        <DataTable
          rows={feedbackQ.data?.items}
          loading={feedbackQ.isPending}
          fetching={feedbackQ.isFetching}
          error={feedbackQ.error}
          rowKey={(r) => r.id}
          onRowClick={setOpen}
          empty={status === "open" ? "没有待处理的差评" : "没有符合条件的差评"}
          columns={[
            {
              key: "rating",
              title: "评分",
              width: "4.5rem",
              render: (r) => <Chip tone={r.rating <= 3 ? "red" : "green"}>{r.rating} 分</Chip>,
            },
            {
              key: "channel",
              title: "通道",
              width: "4.5rem",
              render: (r) => CHANNEL[r.channel],
            },
            {
              key: "qa",
              title: "问题 / 回答",
              width: "minmax(0, 1.8fr)",
              render: (r) => (
                <span className={p.stack} style={{ gap: 0 }}>
                  <span className={`${p.strong} ${p.clip}`}>{text(r.question)}</span>
                  <span className={`${p.small} ${p.clip}`}>回答：{text(r.answer)}</span>
                </span>
              ),
            },
            {
              key: "comment",
              title: "用户备注",
              hideBelow: "md",
              render: (r) => <span className={p.clip}>{text(r.comment)}</span>,
            },
            {
              key: "resolution",
              title: "处理说明",
              hideBelow: "md",
              render: (r) => <span className={p.clip}>{text(r.resolution_note)}</span>,
            },
            {
              key: "time",
              title: "时间",
              width: "8.5rem",
              hideBelow: "sm",
              render: (r) => (
                <span className={p.small}>{dayjs(r.create_time).format("MM-DD HH:mm:ss")}</span>
              ),
            },
            {
              key: "status",
              title: "状态",
              width: "4.5rem",
              render: (r) => <Chip tone={STATUS[r.status].tone}>{STATUS[r.status].zh}</Chip>,
            },
          ]}
        />
      </Card>

      {open && (
        <FeedbackDrawer key={open.id} feedback={open} onClose={() => setOpen(null)} onSaved={setOpen} />
      )}
    </div>
  );
}

function FeedbackDrawer({ feedback, onClose, onSaved }: {
  feedback: Feedback;
  onClose: () => void;
  onSaved: (f: Feedback) => void;
}) {
  const qc = useQueryClient();
  const [status, setStatus] = useState<FeedbackStatus>(feedback.status);
  const [note, setNote] = useState(feedback.resolution_note ?? "");
  const [tried, setTried] = useState(false);
  const err = tried && !note.trim() ? "请填写处理说明" : undefined;
  const allowed = (Object.keys(RANK) as FeedbackStatus[]).filter((s) => RANK[s] >= RANK[feedback.status]);

  const m = useMutation({
    mutationFn: async () =>
      (await request<Feedback>("updateAnswerFeedback", {
        path: { feedback_id: feedback.id },
        data: { status, resolution_note: note.trim() },
      })).data,
    onSuccess: (f) => {
      toast("已保存");
      qc.invalidateQueries({ queryKey: ["admin", "ai-quality"] });
      onSaved(f);
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  const submit = () => {
    setTried(true);
    if (!note.trim()) return toast("请填写处理说明", "err");
    m.mutate();
  };

  return (
    <Drawer
      open
      onClose={onClose}
      title={`反馈 #${feedback.id}`}
      sub={
        <>
          <Chip tone={STATUS[feedback.status].tone}>{STATUS[feedback.status].zh}</Chip>
          <span> · {CHANNEL[feedback.channel]} · {feedback.rating} 分</span>
        </>
      }
      footer={
        <>
          <Button onClick={onClose}>关闭</Button>
          <Button kind="primary" type="submit" form="feedback-edit" disabled={m.isPending}>
            {m.isPending ? "正在保存…" : "保存"}
          </Button>
        </>
      }
    >
      <form id="feedback-edit" className={a.form} noValidate onSubmit={(e) => (e.preventDefault(), submit())}>
        <Facts
          items={[
            { k: "评分", v: `${feedback.rating} 分` },
            { k: "通道", v: CHANNEL[feedback.channel] },
            { k: "状态", v: STATUS[feedback.status].zh },
            { k: "提交时间", v: dayjs(feedback.create_time).format("YYYY-MM-DD HH:mm:ss") },
            { k: "最近更新", v: dayjs(feedback.update_time).format("YYYY-MM-DD HH:mm:ss") },
            ...(feedback.resolution_note
              ? [{ k: "当前处理说明", v: feedback.resolution_note, span: 2 as const }]
              : []),
          ]}
        />
        <div className={p.stack} style={{ gap: 6 }}>
          <strong>问题原文</strong>
          <div className={p.note}>{text(feedback.question)}</div>
        </div>
        <div className={p.stack} style={{ gap: 6 }}>
          <strong>回答原文</strong>
          <div className={p.note}>{text(feedback.answer)}</div>
        </div>
        {feedback.comment && (
          <div className={p.stack} style={{ gap: 6 }}>
            <strong>用户备注</strong>
            <div className={p.note}>{feedback.comment}</div>
          </div>
        )}
        <FormGrid>
          <Field label="处理状态" hint={feedback.status === "resolved" ? "已解决的反馈不能回退" : "可跳级，但不能往回流"}>
            <Select
              value={status}
              onChange={(e) => setStatus(e.target.value as FeedbackStatus)}
            >
              {allowed.map((s) => (
                <option key={s} value={s}>{STATUS[s].zh}</option>
              ))}
            </Select>
          </Field>
          <Field
            label="处理说明 *"
            span={2}
            hint={err ? undefined : "一句话说明：回复用户 / 已改提示词 / 知识库已补 / 误报"}
          >
            <textarea
              className={inputCls}
              rows={3}
              maxLength={1000}
              value={note}
              aria-invalid={!!err}
              onChange={(e) => setNote(e.target.value)}
            />
            {err && <small className={a.err} role="alert">{err}</small>}
          </Field>
        </FormGrid>
      </form>
    </Drawer>
  );
}
