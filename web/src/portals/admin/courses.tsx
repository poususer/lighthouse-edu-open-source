import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { request } from "../../shared/api-client";
import { money } from "../../shared/format";
import type { Page, S } from "../../shared/types";
import { Button, Chip, DataTable, Drawer, errMsg, Field, FormGrid, inputCls, Modal, PageHead, Pager, Search, Segmented, Select, toast, Toolbar, usePaging } from "../../shared/ui/kit";
import p from "../../shared/ui/page.module.css";
import a from "./admin.module.css";

type Course = S["Course"];
type StatusFilter = "all" | "1" | "0";

const Err = ({ m }: { m?: string }) => (m ? <small className={a.err} role="alert">{m}</small> : null);
const COURSE_STATUS = { 1: { zh: "已上架", tone: "green" }, 0: { zh: "已下架", tone: "muted" } } as const;
const splitTags = (s: string) => Array.from(new Set(s.split(/[,，、;；\n]/).map((t) => t.trim()).filter(Boolean)));

export function Component() {
  const [status, setStatus] = useState<StatusFilter>("all");
  const [category, setCategory] = useState("");
  const [keyword, setKeyword] = useState("");
  const pg = usePaging("admin.courses");
  const [open, setOpen] = useState<Course | null>(null);
  const [creating, setCreating] = useState(false);
  const [offing, setOffing] = useState<Course | null>(null);

  // 管理员登录时，不传 status 后端返回上架和下架的全部课程。
  const q = useQuery({
    queryKey: ["admin", "courses", status, category, keyword, pg.params],
    placeholderData: keepPreviousData,
    queryFn: async () =>
      (await request<Page<Course>>("listCourses", {
        params: {
          status: status === "all" ? undefined : Number(status),
          category: category || undefined,
          keyword: keyword.trim() || undefined,
          ...pg.params,
        },
      })).data,
  });
  /** 类别没有单独接口，从全部课程里汇总。 */
  const cats = useQuery({
    queryKey: ["admin", "courses", "categories"],
    queryFn: async () => {
      const items = (await request<Page<Course>>("listCourses", { params: { page_size: 200 } })).data.items;
      return Array.from(new Set(items.map((c) => c.category).filter((c): c is string => !!c)));
    },
  });

  const qc = useQueryClient();
  const on = useMutation({
    mutationFn: async (c: Course) =>
      (await request<Course>("updateCourse", { path: { course_id: c.id }, data: { project_name: c.project_name, status: 1 } })).data,
    onSuccess: (c) => {
      toast(`「${c.project_name}」已上架`);
      qc.invalidateQueries({ queryKey: ["admin", "courses"] });
      setOpen((o) => (o?.id === c.id ? c : o));
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  const reset = () => pg.reset();
  return (
    <div className={p.page}>
      <PageHead
        title="课程管理"
        sub="课程与项目会展示在官网，并用于 AI 推荐。下架后不再对外展示，记录保留。"
        actions={<Button kind="primary" onClick={() => setCreating(true)}>新建课程</Button>}
      />
      <Toolbar>
        <Segmented<StatusFilter>
          value={status}
          onChange={(v) => (setStatus(v), reset())}
          options={[
            { value: "all", label: "全部" },
            { value: "1", label: "已上架" },
            { value: "0", label: "已下架" },
          ]}
        />
        <Select value={category} aria-label="类别" onChange={(e) => (setCategory(e.target.value), reset())}>
          <option value="">全部类别</option>
          {cats.data?.map((c) => <option key={c} value={c}>{c}</option>)}
        </Select>
        <Search value={keyword} placeholder="搜索课程名称" onChange={(v) => (setKeyword(v), reset())} />
      </Toolbar>

      <DataTable
        rows={q.data?.items}
        loading={q.isPending}
        fetching={q.isFetching}
        error={q.error}
        rowKey={(r) => r.id}
        onRowClick={setOpen}
        sort={pg.sort}
        onSort={pg.setSort}
        empty={keyword ? `没有找到「${keyword}」相关的课程` : "没有符合条件的课程"}
        columns={[
          {
            key: "name", sortKey: "project_name",
            title: "课程名称",
            width: "minmax(0, 1.6fr)",
            render: (r) => (
              <span className={p.stack} style={{ gap: 0 }}>
                <span className={`${p.strong} ${p.clip}`}>{r.project_name}</span>
                <span className={`${p.small} ${p.clip}`}>{[r.category, r.duration].filter(Boolean).join(" · ") || "—"}</span>
              </span>
            ),
          },
          { key: "aud", title: "适合人群", hideBelow: "md", render: (r) => <span className={p.clip}>{r.target_audience || "—"}</span> },
          {
            key: "tags",
            title: "标签",
            hideBelow: "md",
            render: (r) => (r.tags?.length ? <span className={a.tags}>{r.tags.slice(0, 3).map((t) => <Chip key={t}>{t}</Chip>)}{r.tags.length > 3 && <span className={p.small}>+{r.tags.length - 3}</span>}</span> : "—"),
          },
          { key: "price", sortKey: "price", title: "价格", width: "6.5rem", align: "right", hideBelow: "sm", render: (r) => money(r.price) ?? <span className={p.small}>面议</span> },
          { key: "status", title: "状态", width: "4.5rem", render: (r) => <Chip tone={COURSE_STATUS[r.status].tone}>{COURSE_STATUS[r.status].zh}</Chip> },
          {
            key: "op",
            title: "",
            width: "4rem",
            align: "right",
            render: (r) => (
              <span onClick={(e) => e.stopPropagation()} onKeyDown={(e) => e.stopPropagation()}>
                {r.status === 1 ? (
                  <Button size="sm" kind="danger" onClick={() => setOffing(r)}>下架</Button>
                ) : (
                  <Button size="sm" disabled={on.isPending && on.variables?.id === r.id} onClick={() => on.mutate(r)}>上架</Button>
                )}
              </span>
            ),
          },
        ]}
      />
      {q.data && <Pager paging={pg} total={q.data.total} onRefresh={() => q.refetch()} refreshing={q.isFetching} />}

      {creating && <CourseDrawer categories={cats.data ?? []} onClose={() => setCreating(false)} />}
      {open && (
        <CourseDrawer
          key={open.id}
          course={open}
          categories={cats.data ?? []}
          onClose={() => setOpen(null)}
          onOff={() => setOffing(open)}
          onOn={() => on.mutate(open)}
          toggling={on.isPending}
        />
      )}
      <OffModal course={offing} onClose={() => setOffing(null)} onDone={(id) => setOpen((o) => (o?.id === id ? { ...o, status: 0 } : o))} />
    </div>
  );
}

/** 下架走 deleteCourse：后端为软删除，只把状态改为下架，记录保留。 */
function OffModal({ course, onClose, onDone }: { course: Course | null; onClose: () => void; onDone: (id: number) => void }) {
  const qc = useQueryClient();
  const m = useMutation({
    mutationFn: async (c: Course) => {
      await request("deleteCourse", { path: { course_id: c.id } });
      return c;
    },
    onSuccess: (c) => {
      toast(`「${c.project_name}」已下架`);
      qc.invalidateQueries({ queryKey: ["admin", "courses"] });
      onDone(c.id);
      onClose();
    },
    onError: (e) => toast(errMsg(e), "err"),
  });
  return (
    <Modal
      open={!!course}
      onClose={() => !m.isPending && onClose()}
      title="下架课程"
      footer={
        <>
          <Button disabled={m.isPending} onClick={onClose}>取消</Button>
          <Button kind="danger" disabled={m.isPending} onClick={() => course && m.mutate(course)}>{m.isPending ? "正在下架…" : "确认下架"}</Button>
        </>
      }
    >
      <p style={{ margin: 0 }}>确定下架「{course?.project_name}」吗？</p>
      <p className={p.muted} style={{ margin: 0 }}>下架后官网和 AI 推荐将不再展示这门课程。课程记录会保留，可以随时重新上架。</p>
    </Modal>
  );
}

/* ---------------- 新建 / 编辑 ---------------- */

function CourseDrawer({ course, categories, onClose, onOff, onOn, toggling }: {
  course?: Course;
  categories: string[];
  onClose: () => void;
  onOff?: () => void;
  onOn?: () => void;
  toggling?: boolean;
}) {
  const qc = useQueryClient();
  const init = {
    project_name: course?.project_name ?? "",
    category: course?.category ?? "",
    price: course?.price == null ? "" : String(course.price),
    duration: course?.duration ?? "",
    target_audience: course?.target_audience ?? "",
    tags: course?.tags?.join("、") ?? "",
    description: course?.description ?? "",
    status: String(course?.status ?? 1),
  };
  const [f, setF] = useState(init);
  const [tried, setTried] = useState(false);
  const set = (patch: Partial<typeof f>) => setF((x) => ({ ...x, ...patch }));
  const tags = splitTags(f.tags);

  const errs: Partial<Record<keyof typeof f, string>> = {};
  if (!f.project_name.trim()) errs.project_name = "请填写课程名称";
  else if (f.project_name.trim().length > 255) errs.project_name = "名称不超过 255 个字";
  if (f.category.trim().length > 64) errs.category = "类别不超过 64 个字";
  if (f.price.trim() && !/^\d{1,8}(\.\d{1,2})?$/.test(f.price.trim())) errs.price = "请填写不小于 0 的金额，最多两位小数";
  if (f.duration.trim().length > 64) errs.duration = "周期不超过 64 个字";
  if (f.target_audience.trim().length > 255) errs.target_audience = "不超过 255 个字";
  if (tags.some((t) => t.length > 20)) errs.tags = "单个标签不超过 20 个字";
  const show = (k: keyof typeof f) => (tried || f[k] !== "" ? errs[k] : undefined);

  const body = () => {
    const opt = (v: string) => v.trim() || (course ? null : undefined);
    return {
      project_name: f.project_name.trim(),
      category: opt(f.category),
      price: f.price.trim() ? Number(f.price) : course ? null : undefined,
      duration: opt(f.duration),
      target_audience: opt(f.target_audience),
      tags: tags.length ? tags : course ? [] : undefined,
      description: opt(f.description),
      ...(course ? {} : { status: Number(f.status) }),
    };
  };

  const m = useMutation({
    mutationFn: async () =>
      course
        ? (await request<Course>("updateCourse", { path: { course_id: course.id }, data: body() })).data
        : (await request<Course>("createCourse", { data: body() })).data,
    onSuccess: (c) => {
      toast(course ? "已保存" : `已新建「${c.project_name}」`);
      qc.invalidateQueries({ queryKey: ["admin", "courses"] });
      onClose();
    },
    onError: (e) => toast(errMsg(e), "err"),
  });
  const submit = () => {
    setTried(true);
    if (Object.keys(errs).length) return;
    if (course && JSON.stringify(f) === JSON.stringify(init)) return toast("没有需要保存的修改");
    m.mutate();
  };

  return (
    <Drawer
      open
      onClose={onClose}
      title={course ? course.project_name : "新建课程"}
      sub={course ? <Chip tone={COURSE_STATUS[course.status].tone}>{COURSE_STATUS[course.status].zh}</Chip> : "带 * 的为必填项。"}
      footer={
        <>
          {course && (course.status === 1
            ? <Button kind="danger" className={a.footLeft} onClick={onOff}>下架</Button>
            : <Button className={a.footLeft} disabled={toggling} onClick={onOn}>重新上架</Button>)}
          <Button onClick={onClose}>取消</Button>
          <Button kind="primary" type="submit" form="course-form" disabled={m.isPending}>{m.isPending ? "正在保存…" : course ? "保存修改" : "创建课程"}</Button>
        </>
      }
    >
      <form id="course-form" className={a.form} noValidate onSubmit={(e) => (e.preventDefault(), submit())}>
        <FormGrid>
          <Field label="课程名称 *" span={2}>
            <input className={inputCls} maxLength={255} value={f.project_name} aria-invalid={!!show("project_name")} onChange={(e) => set({ project_name: e.target.value })} />
            <Err m={show("project_name")} />
          </Field>
          <Field label="类别" hint={show("category") ? undefined : "可选已有类别，也可以直接输入新类别"}>
            <input className={inputCls} list="admin-course-cats" maxLength={64} value={f.category} aria-invalid={!!show("category")} onChange={(e) => set({ category: e.target.value })} />
            <datalist id="admin-course-cats">{categories.map((c) => <option key={c} value={c} />)}</datalist>
            <Err m={show("category")} />
          </Field>
          <Field label="价格（元）" hint={show("price") ? undefined : "不填表示面议"}>
            <input className={inputCls} inputMode="decimal" value={f.price} aria-invalid={!!show("price")} onChange={(e) => set({ price: e.target.value })} />
            <Err m={show("price")} />
          </Field>
          <Field label="周期">
            <input className={inputCls} maxLength={64} placeholder="例如：1 年、6–12 个月" value={f.duration} aria-invalid={!!show("duration")} onChange={(e) => set({ duration: e.target.value })} />
            <Err m={show("duration")} />
          </Field>
          {course ? (
            <Field label="状态" hint="用底部按钮上架或下架">
              <input className={inputCls} value={COURSE_STATUS[course.status].zh} readOnly disabled />
            </Field>
          ) : (
            <Field label="创建后">
              <Select value={f.status} onChange={(e) => set({ status: e.target.value })}>
                <option value="1">直接上架</option>
                <option value="0">先不上架</option>
              </Select>
            </Field>
          )}
          <Field label="适合人群" span={2}>
            <input className={inputCls} maxLength={255} value={f.target_audience} aria-invalid={!!show("target_audience")} onChange={(e) => set({ target_audience: e.target.value })} />
            <Err m={show("target_audience")} />
          </Field>
          <Field label="标签" span={2} hint={show("tags") ? undefined : "用逗号或顿号分隔，用于 AI 推荐匹配"}>
            <input className={inputCls} value={f.tags} aria-invalid={!!show("tags")} onChange={(e) => set({ tags: e.target.value })} />
            {tags.length > 0 && <span className={a.tags}>{tags.map((t) => <Chip key={t} tone="navy">{t}</Chip>)}</span>}
            <Err m={show("tags")} />
          </Field>
          <Field label="课程介绍" span={2}>
            <textarea className={inputCls} rows={5} value={f.description} onChange={(e) => set({ description: e.target.value })} />
          </Field>
        </FormGrid>
      </form>
    </Drawer>
  );
}
