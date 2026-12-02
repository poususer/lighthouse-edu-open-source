import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { useOutletContext, useSearchParams } from "react-router-dom";
import { request } from "../../shared/api-client";
import type { Me } from "../../shared/auth";
import { dayjs, money } from "../../shared/format";
import { REG_STATUS } from "../../shared/labels";
import type { Page, S } from "../../shared/types";
import { Button, Chip, Drawer, errCode, errMsg, Facts, inputCls, PageHead, Segmented, Select, Search, toast, Toolbar } from "../../shared/ui/kit";
import { BoardState, Skeleton } from "../../shared/ui/state";
import p from "../../shared/ui/page.module.css";
import { ContactEditor } from "./contact-editor";
import pg from "./pages.module.css";

type Event = S["Event"];
type Registration = S["Registration"];
type Course = S["Course"];
type Tab = "events" | "courses";

const EVENT_TYPE: Record<Event["event_type"], string> = { online: "线上", offline: "线下", hybrid: "线上 + 线下" };

const span = (e: Event) => {
  const start = dayjs(e.start_time);
  if (!e.end_time) return start.format("YYYY年M月D日 HH:mm");
  const end = dayjs(e.end_time);
  return `${start.format("YYYY年M月D日 HH:mm")} – ${end.isSame(start, "day") ? end.format("HH:mm") : end.format("M月D日 HH:mm")}`;
};
const isOpen = (e: Event) => e.status === "upcoming" || e.status === "ongoing";
const isFull = (e: Event) => !!e.max_participants && (e.current_participants ?? 0) >= e.max_participants;

export function Component() {
  const [sp, setSp] = useSearchParams();
  const tab: Tab = sp.get("tab") === "courses" ? "courses" : "events";

  return (
    <div className={pg.page}>
      <PageHead title="课程与活动" sub="看看在架课程项目，报名近期活动。" />
      <Toolbar>
        <Segmented<Tab>
          value={tab}
          onChange={(v) => setSp(v === "events" ? {} : { tab: v }, { replace: true })}
          options={[
            { value: "events", label: "活动" },
            { value: "courses", label: "课程" },
          ]}
        />
      </Toolbar>
      {tab === "events" ? <Events /> : <Courses />}
    </div>
  );
}

/* ---------------- 活动 ---------------- */

function Events() {
  const qc = useQueryClient();
  const me = useOutletContext<Me>();
  const [contactOpen, setContactOpen] = useState(false);

  const q = useQuery({
    queryKey: ["student", "discover", "events"],
    queryFn: async () => {
      const params = { page_size: 200, sort: "start_time" } as const;
      const [upcoming, ongoing] = await Promise.all([
        request<Page<Event>>("listEvents", { params: { ...params, status: "upcoming" } }),
        request<Page<Event>>("listEvents", { params: { ...params, status: "ongoing" } }),
      ]);
      return [...ongoing.data.items, ...upcoming.data.items]
        .sort((a, b) => +new Date(a.start_time) - +new Date(b.start_time));
    },
  });

  const mine = useQuery({
    queryKey: ["student", "event-registrations"],
    queryFn: async () => (await request<Registration[]>("listMyEventRegistrations")).data,
  });

  const byEvent = useMemo(
    () => new Map((mine.data ?? []).map((r) => [r.event_id, r])),
    [mine.data],
  );

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["student", "discover", "events"] });
    qc.invalidateQueries({ queryKey: ["student", "event-registrations"] });
  };

  const join = useMutation({
    mutationFn: async (eventId: number) =>
      (await request<Registration>("registerForEvent", { path: { event_id: eventId }, data: {} })).data,
    onSuccess: () => {
      toast("报名成功");
      refresh();
    },
    onError: (e) => {
      if (errCode(e) === "CONTACT_REQUIRED") {
        toast("请先补充手机号", "err");
        setContactOpen(true);
        return;
      }
      toast(errMsg(e), "err");
    },
  });

  const cancel = useMutation({
    mutationFn: async (reg: Registration) =>
      (await request<Registration>("updateRegistration", {
        path: { registration_id: reg.id },
        data: { status: "cancelled" },
      })).data,
    onSuccess: () => {
      toast("已取消报名");
      refresh();
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  const confirmCancel = (reg: Registration, name: string) => {
    if (window.confirm(`确定取消「${name}」的报名吗？取消后名额会释放，可以重新报名。`)) {
      cancel.mutate(reg);
    }
  };

  const events = q.data ?? [];

  return (
    <>
      {(q.isPending || mine.isPending) && <Skeleton h={160} />}
      {(q.isError || mine.isError) && (
        <BoardState code="加载失败" title={errMsg(q.error ?? mine.error, "活动暂时取不到")} hint="请稍后刷新重试。" />
      )}
      {q.data && mine.data && events.length === 0 && (
        <BoardState code="暂无" title="近期没有可报名的活动" hint="有新的说明会、分享会时会出现在这里。" />
      )}

      {events.length > 0 && mine.data && (
        <ul className={pg.items}>
          {events.map((e) => {
            const reg = byEvent.get(e.id);
            const closed = !isOpen(e);
            const full = isFull(e);
            const busy = (join.isPending && join.variables === e.id)
              || (cancel.isPending && cancel.variables?.event_id === e.id);
            const reason = closed ? "活动已结束" : full ? "名额已满" : "";
            const joinDisabled = busy || closed || full;
            return (
              <li key={e.id}>
                <article className={pg.item} style={{ cursor: "default" }}>
                  <span className={pg.itemHead}>
                    <b>{e.event_name}</b>
                    <Chip tone={e.status === "ongoing" ? "orange" : "navy"}>
                      {e.status === "ongoing" ? "进行中" : "即将开始"}
                    </Chip>
                  </span>
                  <span className={pg.itemLine}>{EVENT_TYPE[e.event_type]} · {span(e)}</span>
                  {e.location && <span className={pg.itemClip}>{e.location}</span>}
                  <small>
                    已报名 {e.current_participants ?? 0}
                    {e.max_participants ? ` / ${e.max_participants}` : ""}
                  </small>

                  <span style={{ display: "flex", alignItems: "center", gap: 8, marginTop: 6 }}>
                    {reg?.status === "registered" ? (
                      <Button kind="danger" size="sm" disabled={busy}
                              onClick={() => confirmCancel(reg, e.event_name)}>
                        已报名 · 取消报名
                      </Button>
                    ) : reg?.status === "cancelled" ? (
                      <Button kind="primary" size="sm" disabled={joinDisabled}
                              onClick={() => join.mutate(e.id)}>
                        重新报名
                      </Button>
                    ) : reg ? (
                      <Chip tone={REG_STATUS[reg.status].tone}>{REG_STATUS[reg.status].zh}</Chip>
                    ) : (
                      <Button kind="primary" size="sm" disabled={joinDisabled}
                              onClick={() => join.mutate(e.id)}>
                        报名
                      </Button>
                    )}
                    {reason && <small>{reason}</small>}
                  </span>
                </article>
              </li>
            );
          })}
        </ul>
      )}
      <ContactEditor
        open={contactOpen}
        me={me}
        onClose={() => setContactOpen(false)}
      />
    </>
  );
}

/* ---------------- 课程 ---------------- */

function Courses() {
  const [category, setCategory] = useState("");
  const [keyword, setKeyword] = useState("");
  const [opening, setOpening] = useState<Course | null>(null);

  const catalog = useQuery({
    queryKey: ["student", "discover", "course-categories"],
    queryFn: async () => (await request<Page<Course>>("listCourses", { params: { status: 1, page_size: 200 } })).data,
  });

  const categories = useMemo(
    () => Array.from(new Set((catalog.data?.items ?? []).map((c) => c.category).filter((c): c is string => !!c))),
    [catalog.data],
  );

  const q = useQuery({
    queryKey: ["student", "discover", "courses", category, keyword],
    queryFn: async () => (await request<Page<Course>>("listCourses", {
      params: {
        status: 1,
        page_size: 200,
        ...(category ? { category } : {}),
        ...(keyword.trim() ? { keyword: keyword.trim() } : {}),
      },
    })).data,
  });

  const list = q.data?.items ?? [];
  const filtered = !!(category || keyword.trim());

  return (
    <>
      <Toolbar>
        <Select value={category} onChange={(e) => setCategory(e.target.value)}
                aria-label="按分类筛选" style={{ width: "auto" }}>
          <option value="">全部分类</option>
          {categories.map((c) => <option key={c} value={c}>{c}</option>)}
        </Select>
        <Search value={keyword} onChange={setKeyword} placeholder="搜索课程名称" />
      </Toolbar>

      {q.isPending && <Skeleton h={160} />}
      {q.isError && <BoardState code="加载失败" title={errMsg(q.error, "课程暂时取不到")} hint="请稍后刷新重试。" />}
      {q.data && list.length === 0 && (
        <BoardState code="暂无" title={filtered ? "没有符合条件的课程" : "暂时没有在架课程"}
                    hint={filtered ? "换个分类或关键词试试。" : "新项目上架后会显示在这里。"} />
      )}

      {list.length > 0 && (
        <ul className={pg.items}>
          {list.map((c) => (
            <li key={c.id}>
              <button className={pg.item} onClick={() => setOpening(c)}>
                <span className={pg.itemHead}>
                  <b>{c.project_name}</b>
                  {c.category && <Chip>{c.category}</Chip>}
                </span>
                <span className={pg.itemLine}>
                  {[c.target_audience, c.duration].filter(Boolean).join(" · ") || "详情见项目介绍"}
                </span>
                {c.description && <span className={pg.itemClip}>{c.description}</span>}
                <small>{money(c.price) ?? "价格咨询"}</small>
              </button>
            </li>
          ))}
        </ul>
      )}

      <CourseDrawer course={opening} onClose={() => setOpening(null)} />
    </>
  );
}

function CourseDrawer({ course, onClose }: { course: Course | null; onClose: () => void }) {
  return (
    <Drawer
      open={!!course}
      onClose={onClose}
      title={course?.project_name ?? ""}
      sub={course && (
        <>
          {course.category && <Chip>{course.category}</Chip>}
          {course.tags?.map((tag) => <Chip key={tag} tone="navy">{tag}</Chip>)}
        </>
      )}
    >
      {course && (
        <>
          <Facts
            items={[
              { k: "分类", v: course.category || "—" },
              { k: "面向人群", v: course.target_audience || "—" },
              { k: "周期", v: course.duration || "—" },
              { k: "价格", v: money(course.price) ?? "价格咨询" },
            ]}
          />
          <div className={p.stack}>
            <span className={p.muted}>项目简介</span>
            <div className={p.note}>{course.description || "该项目暂未填写简介，可咨询班主任了解详情。"}</div>
          </div>
        </>
      )}
    </Drawer>
  );
}
