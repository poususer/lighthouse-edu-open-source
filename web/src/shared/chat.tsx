import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";
import { request } from "./api-client";
import type { S } from "./types";
import { BoardState, Skeleton } from "./ui/state";
import { errMsg } from "./ui/kit";
import css from "./chat.module.css";

export type Channel = "site" | "student" | "employee";

const APP: Record<Channel, string | undefined> = {
  site: import.meta.env.VITE_DIFY_APP_SITE,
  student: import.meta.env.VITE_DIFY_APP_STUDENT,
  employee: import.meta.env.VITE_DIFY_APP_EMPLOYEE,
};
const BASE = (import.meta.env.VITE_DIFY_BASE as string | undefined)?.replace(/\/$/, "");

export function isChatConfigured(channel: Channel) {
  return !!(BASE && APP[channel]);
}
/** 后端聊天令牌有效期 30 分钟；打开气泡时距上次获取超过 25 分钟就换新令牌。 */
const TOKEN_REFRESH_AFTER = 25 * 60_000;

/** 与 Dify embed.js 相同的入参编码：gzip → base64 → URL 编码。 */
async function encodeInput(value: string) {
  const stream = new Blob([value]).stream().pipeThrough(new CompressionStream("gzip"));
  const bytes = new Uint8Array(await new Response(stream).arrayBuffer());
  let bin = "";
  bytes.forEach((b) => (bin += String.fromCharCode(b)));
  return encodeURIComponent(btoa(bin));
}

/**
 * Dify 聊天窗口。登录用户先换一个 30 分钟的聊天令牌作为 user_token 传给 Dify；
 * 访客（官网）不带令牌。未配置 Dify 时显示说明，不放假对话。
 *
 * iframe 会一直复用已取的令牌；Dify 在新对话开始时才校验，所以气泡
 * 打开期间到 25 分钟自动重取并重载 iframe。Dify 会按浏览器恢复上一段
 * 对话，重载不会清空聊天记录。
 */
export function ChatFrame({ channel, active, className }: { channel: Channel; active?: boolean; className?: string }) {
  const app = APP[channel];
  const configured = isChatConfigured(channel);
  const q = useQuery({
    queryKey: ["chat-url", channel],
    enabled: configured,
    staleTime: TOKEN_REFRESH_AFTER,
    gcTime: 0,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    queryFn: async () => {
      let url = `${BASE}/chatbot/${app}`;
      if (channel !== "site") {
        const t = (await request<S["ChatTokenResponse"]>("issueChatToken")).data;
        url += `?user_token=${await encodeInput(t.chat_token)}`;
      }
      return url;
    },
  });

  const { data, dataUpdatedAt, refetch } = q;
  useEffect(() => {
    if (channel === "site" || !active || !data) return;
    const remaining = Math.max(0, dataUpdatedAt + TOKEN_REFRESH_AFTER - Date.now());
    const timer = window.setTimeout(() => refetch(), remaining);
    return () => window.clearTimeout(timer);
  }, [channel, active, data, dataUpdatedAt, refetch]);

  if (!configured) {
    return (
      <div className={`${css.wrap} ${className ?? ""}`}>
        <BoardState code="尚未配置" title="AI 助手还没有接入" hint="请管理员在前端环境变量里配置 Dify 地址和应用分享码。" />
      </div>
    );
  }
  return (
    <div className={`${css.wrap} ${className ?? ""}`}>
      {q.isPending && <Skeleton h={320} />}
      {q.isError && <BoardState code="连接失败" title={errMsg(q.error, "暂时无法连接 AI 助手")} hint="请稍后刷新重试。" />}
      {q.data && <iframe className={css.frame} src={q.data} title="AI 助手" allow="microphone" />}
    </div>
  );
}
