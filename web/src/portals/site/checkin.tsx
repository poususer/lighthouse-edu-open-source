import { useMutation, useQuery } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { request } from "../../shared/api-client";
import { dayjs } from "../../shared/format";
import type { S } from "../../shared/types";
import { Stamp } from "../../shared/ui/stamp";
import { BoardState, Skeleton } from "../../shared/ui/state";
import css from "./checkin.module.css";

type Info = S["EventCheckinInfo"];
type Result = S["EventCheckinResult"];

type ApiError = {
  response?: {
    status?: number;
    data?: { code?: string; message?: string; details?: { reason?: string } };
  };
};

const when = (e: Info) => {
  const start = dayjs(e.start_time);
  const left = start.format("M月D日 ddd HH:mm");
  if (!e.end_time) return left;
  const end = dayjs(e.end_time);
  return `${left} – ${end.format(end.isSame(start, "day") ? "HH:mm" : "M月D日 HH:mm")}`;
};

/** 公开签到页：现场二维码打开，无需登录。 */
export function Component() {
  const { eventId } = useParams();
  const [params] = useSearchParams();
  const code = params.get("code") ?? "";
  const id = Number(eventId);
  const valid = Number.isInteger(id) && id > 0 && !!code;

  const [contact, setContact] = useState("");
  const [name, setName] = useState("");
  const [needName, setNeedName] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const nameRef = useRef<HTMLInputElement>(null);

  const info = useQuery({
    queryKey: ["checkin-info", id, code],
    enabled: valid,
    queryFn: async () =>
      (await request<Info>("getEventCheckinInfo", { path: { event_id: id }, params: { code } })).data,
  });

  const m = useMutation({
    mutationFn: async () =>
      (await request<Result>("checkInEvent", {
        path: { event_id: id },
        data: { code, contact: contact.trim(), customer_name: name.trim() || undefined },
      })).data,
    onError: (err) => {
      const e = (err as ApiError).response;
      if (e?.status === 404 && e.data?.code === "REGISTRATION_NOT_FOUND") {
        setNeedName(true);
        setError("没有找到这个联系方式的报名记录。请补填姓名后再签到，现场也可以直接登记。");
        setTimeout(() => nameRef.current?.focus(), 0);
        return;
      }
      setError(e?.data?.message || "签到失败，请稍后再试");
    },
  });

  const submit = () => {
    setError(null);
    if (!contact.trim()) {
      setError("请填写报名时使用的手机号或微信");
      return;
    }
    if (needName && !name.trim()) {
      setError("请补填姓名后再签到");
      return;
    }
    m.mutate();
  };

  return (
    <div className={css.page}>
      <header className={css.bar}>
        <Link to="/site" className={css.brand}>
          <span className={css.mark}>粤</span>
          <b>粤教服务</b>
        </Link>
        <span className={css.tag}>活动现场签到</span>
      </header>

      <main className={css.main}>
        {!valid ? (
          <section className={css.card}>
            <BoardState
              code="链接无效"
              title="这个签到链接不完整"
              hint="请重新扫描现场的签到二维码，或联系工作人员。"
            />
          </section>
        ) : info.isPending ? (
          <section className={css.card}>
            <Skeleton h={200} />
          </section>
        ) : info.isError ? (
          <ErrorCard error={info.error} />
        ) : (
          <section className={css.ticket}>
            <div className={css.band} data-open={info.data.open || undefined}>
              <span>签到通行</span>
              <span>{info.data.open ? "签到开放中" : "暂未开放"}</span>
            </div>
            <div className={css.body}>
              <h1 className={css.title}>{info.data.event_name}</h1>
              <dl className={css.meta}>
                <div>
                  <dt>时间</dt>
                  <dd>{when(info.data)}</dd>
                </div>
                <div>
                  <dt>地点</dt>
                  <dd>{info.data.location || "—"}</dd>
                </div>
              </dl>

              {!info.data.open ? (
                <div className={css.closed}>
                  <strong>现在还不能签到</strong>
                  <p>{info.data.reason || "签到尚未开放"}。签到在活动开始前 2 小时开放。</p>
                  <p className={css.hint}>如有问题，请联系现场工作人员。</p>
                </div>
              ) : m.isSuccess ? (
                <div className={css.done}>
                  <Stamp
                    label="已签到"
                    sub={m.data.already_checked_in ? "此前已签到" : dayjs().format("M月D日 HH:mm")}
                    tone="blue"
                    animate
                    size="lg"
                  />
                  <p>
                    <b>{name.trim() || "你"}</b>
                    {m.data.already_checked_in
                      ? "，此前已经签过到了，不用重复签到。"
                      : "，签到成功。"}
                  </p>
                  <p className={css.hint}>登记号 {String(m.data.registration_id).padStart(5, "0")}</p>
                </div>
              ) : (
                <form
                  className={css.form}
                  noValidate
                  onSubmit={(e) => {
                    e.preventDefault();
                    submit();
                  }}
                >
                  <label>
                    <span>手机号或微信</span>
                    <input
                      required
                      maxLength={128}
                      autoComplete="tel"
                      value={contact}
                      placeholder="报名时填写的手机号或微信"
                      onChange={(e) => {
                        setContact(e.target.value);
                        setError(null);
                      }}
                    />
                  </label>
                  <label>
                    <span>姓名{needName ? "（必填）" : "（选填）"}</span>
                    <input
                      ref={nameRef}
                      required={needName}
                      maxLength={64}
                      value={name}
                      placeholder={needName ? "补填姓名后即可现场登记" : "没报过名时填写"}
                      onChange={(e) => {
                        setName(e.target.value);
                        setError(null);
                      }}
                    />
                  </label>
                  {error && <p className={css.err} role="alert">{error}</p>}
                  <button className={css.submit} disabled={m.isPending}>
                    {m.isPending ? "正在签到…" : "确认签到"}
                  </button>
                  <p className={css.hint}>用报名时填写的联系方式签到；没报过名可以现场登记。</p>
                </form>
              )}
            </div>
          </section>
        )}
      </main>

      <p className={css.foot}>签到遇到问题？请联系现场工作人员。</p>
    </div>
  );
}

function ErrorCard({ error }: { error: unknown }) {
  const e = (error as ApiError).response;
  const notFound = e?.status === 404;
  const badCode = e?.data?.code === "INVALID_CHECKIN_CODE";
  return (
    <section className={css.card}>
      <BoardState
        code={notFound ? "未找到" : badCode ? "签到码无效" : "无法打开"}
        title={notFound ? "没有找到这个活动" : badCode ? "二维码可能已经更新" : "签到页暂时打不开"}
        hint={
          notFound
            ? "活动可能已被删除，请核对链接或联系工作人员。"
            : badCode
              ? "请让工作人员重新出示最新的签到二维码。"
              : "请稍后刷新重试，或联系现场工作人员。"
        }
      />
    </section>
  );
}
