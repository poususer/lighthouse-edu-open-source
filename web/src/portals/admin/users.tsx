import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useOutletContext } from "react-router-dom";
import { request } from "../../shared/api-client";
import type { Me } from "../../shared/auth";
import { dayjs } from "../../shared/format";
import { ROLE, STUDENT_STATUS, USER_TYPE } from "../../shared/labels";
import type { Page, S } from "../../shared/types";
import { Button, Chip, DataTable, Drawer, errMsg, Facts, Field, FormGrid, inputCls, Modal, PageHead, Pager, Search, Segmented, Select, toast, Toolbar, usePaging } from "../../shared/ui/kit";
import p from "../../shared/ui/page.module.css";
import a from "./admin.module.css";

type User = S["User"];
type UserType = User["user_type"];
type RoleCode = S["UserCreateRequest"]["role_code"];
type TypeFilter = UserType | "all";
type StatusFilter = User["status"] | "all";
const USERNAME_RE = /^[a-zA-Z0-9_.-]{3,32}$/;

/** 后端要求角色与用户类型匹配。 */
const ROLES_OF: Record<UserType, RoleCode[]> = {
  employee: ["employee", "team_leader", "manager"],
  student: ["student"],
  admin: ["admin"],
};
const USER_STATUS: Record<User["status"], { zh: string; tone: "green" | "muted" }> = {
  normal: { zh: "正常", tone: "green" },
  disabled: { zh: "已停用", tone: "muted" },
};

const Err = ({ m }: { m?: string }) => (m ? <small className={a.err} role="alert">{m}</small> : null);

/** 部门可选值：启用中的组织名称（员工按部门名称归入组织）。 */
function useOrgNames() {
  const q = useQuery({
    queryKey: ["admin", "orgs"],
    queryFn: async () => (await request<S["Organization"][]>("listOrganizations")).data,
  });
  return (q.data ?? []).filter((o) => o.status !== 0).map((o) => o.org_name);
}

export function Component() {
  const me = useOutletContext<Me>();
  const [type, setType] = useState<TypeFilter>("all");
  const [status, setStatus] = useState<StatusFilter>("all");
  const [keyword, setKeyword] = useState("");
  const pg = usePaging("admin.users");
  const [open, setOpen] = useState<User | null>(null);
  const [creating, setCreating] = useState(false);

  const q = useQuery({
    queryKey: ["admin", "users", type, status, keyword, pg.params],
    placeholderData: keepPreviousData,
    queryFn: async () =>
      (await request<Page<User>>("listUsers", {
        params: {
          user_type: type === "all" ? undefined : type,
          status: status === "all" ? undefined : status,
          keyword: keyword.trim() || undefined,
          ...pg.params,
        },
      })).data,
  });

  return (
    <div className={p.page}>
      <PageHead
        title="用户管理"
        sub="员工、学生和管理员账号。停用后账号无法登录，数据保留。"
        actions={<Button kind="primary" onClick={() => setCreating(true)}>新建用户</Button>}
      />
      <Toolbar>
        <Segmented<TypeFilter>
          value={type}
          onChange={(v) => {
            setType(v);
            pg.reset();
          }}
          options={[
            { value: "all", label: "全部" },
            { value: "employee", label: "员工" },
            { value: "student", label: "学生" },
            { value: "admin", label: "管理员" },
          ]}
        />
        <Select
          value={status}
          aria-label="账号状态"
          onChange={(e) => {
            setStatus(e.target.value as StatusFilter);
            pg.reset();
          }}
        >
          <option value="all">全部状态</option>
          <option value="normal">正常</option>
          <option value="disabled">已停用</option>
        </Select>
        <Search
          value={keyword}
          placeholder="搜索用户名或姓名"
          onChange={(v) => {
            setKeyword(v);
            pg.reset();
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
        sort={pg.sort}
        onSort={pg.setSort}
        empty={keyword ? `没有找到「${keyword}」相关的用户` : "没有符合条件的用户"}
        columns={[
          {
            key: "name", sortKey: "real_name",
            title: "姓名",
            width: "minmax(0, 1.2fr)",
            render: (r) => (
              <span className={p.stack} style={{ gap: 0 }}>
                <span className={`${p.strong} ${p.clip}`}>{r.real_name}{r.id === me.id && <span className={p.small}>（我）</span>}</span>
                <span className={`${p.small} ${p.clip}`}>{r.username}</span>
              </span>
            ),
          },
          { key: "type", title: "类型", width: "4.5rem", render: (r) => <Chip tone={r.user_type === "admin" ? "orange" : r.user_type === "employee" ? "navy" : "neutral"}>{USER_TYPE[r.user_type]}</Chip> },
          { key: "role", title: "角色", width: "4.5rem", hideBelow: "sm", render: (r) => (r.role_code ? ROLE[r.role_code as RoleCode] ?? r.role_code : "—") },
          { key: "dept", title: "部门", hideBelow: "md", render: (r) => <span className={p.clip}>{r.department || "—"}</span> },
          { key: "contact", title: "联系方式", hideBelow: "md", render: (r) => <span className={p.clip}>{r.contact_info || "—"}</span> },
          { key: "time", sortKey: "create_time", title: "创建时间", width: "7.5rem", hideBelow: "sm", render: (r) => <span className={p.small}>{r.create_time ? dayjs(r.create_time).format("YYYY-MM-DD") : "—"}</span> },
          { key: "status", title: "状态", width: "4.5rem", render: (r) => <Chip tone={USER_STATUS[r.status].tone}>{USER_STATUS[r.status].zh}</Chip> },
        ]}
      />
      {q.data && <Pager paging={pg} total={q.data.total} onRefresh={() => q.refetch()} refreshing={q.isFetching} />}

      <CreateDrawer open={creating} onClose={() => setCreating(false)} />
      <EditDrawer user={open} me={me} onClose={() => setOpen(null)} onSaved={setOpen} />
    </div>
  );
}

/* ---------------- 新建 ---------------- */

type StudentStatus = S["StudentInfo"]["status"];

const blank = {
  username: "", password: "", real_name: "",
  user_type: "employee" as UserType, role_code: "employee" as RoleCode,
  department: "", contact_info: "",
  student_no: "", school: "", major: "", grade: "", abroad_country: "",
  class_teacher_id: "", enroll_date: "", student_status: "active" as StudentStatus,
};

function useEmployeeOptions(enabled: boolean) {
  const q = useQuery({
    queryKey: ["admin", "employee-options"],
    enabled,
    queryFn: async () => (await request<Page<User>>("listUsers", {
      params: { user_type: "employee", status: "normal", page_size: 200 },
    })).data.items,
  });
  return q.data ?? [];
}

function CreateDrawer({ open, onClose }: { open: boolean; onClose: () => void }) {
  const qc = useQueryClient();
  const orgs = useOrgNames();
  const teachers = useEmployeeOptions(open);
  const [f, setF] = useState(blank);
  const [tried, setTried] = useState(false);
  const set = (patch: Partial<typeof blank>) => setF((x) => ({ ...x, ...patch }));

  const errs: Partial<Record<keyof typeof blank, string>> = {};
  if (!f.username) errs.username = "请填写用户名";
  else if (!USERNAME_RE.test(f.username)) errs.username = "3–32 位，只能包含字母、数字、下划线、点和连字符";
  if (!f.password) errs.password = "请设置初始密码";
  else if (f.password.length < 8) errs.password = `至少 8 位，当前 ${f.password.length} 位`;
  if (!f.real_name.trim()) errs.real_name = "请填写姓名";
  else if (f.real_name.trim().length > 64) errs.real_name = "姓名不超过 64 个字";
  if (f.department.trim().length > 128) errs.department = "部门不超过 128 个字";
  else if (f.user_type === "employee" && f.department && !orgs.includes(f.department)) errs.department = "请从组织架构中选择部门";
  if (f.contact_info.trim().length > 128) errs.contact_info = "联系方式不超过 128 个字";
  if (f.student_no.length > 32) errs.student_no = "学号不超过 32 个字";
  if (f.school.length > 128) errs.school = "院校不超过 128 个字";
  if (f.major.length > 128) errs.major = "专业不超过 128 个字";
  if (f.grade.length > 32) errs.grade = "年级不超过 32 个字";
  if (f.abroad_country.length > 64) errs.abroad_country = "国家不超过 64 个字";
  /** 必填项空着时只在提交后提示，格式问题边输边提示。 */
  const show = (k: keyof typeof blank) => (tried || f[k] !== "" ? errs[k] : undefined);

  const m = useMutation({
    mutationFn: async () =>
      (await request<User>("createUser", {
        data: {
          username: f.username,
          password: f.password,
          real_name: f.real_name.trim(),
          user_type: f.user_type,
          role_code: f.role_code,
          department: f.department.trim() || undefined,
          contact_info: f.contact_info.trim() || undefined,
          student: f.user_type === "student" ? {
            student_no: f.student_no.trim() || undefined,
            school: f.school.trim() || undefined,
            major: f.major.trim() || undefined,
            grade: f.grade.trim() || undefined,
            abroad_country: f.abroad_country.trim() || undefined,
            class_teacher_id: f.class_teacher_id ? Number(f.class_teacher_id) : undefined,
            enroll_date: f.enroll_date || undefined,
            status: f.student_status,
          } : undefined,
        },
      })).data,
    onSuccess: (u) => {
      toast(`已创建用户「${u.real_name}」`);
      qc.invalidateQueries({ queryKey: ["admin", "users"] });
      qc.invalidateQueries({ queryKey: ["org", "tree"] });
      close();
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  const close = () => {
    onClose();
    setTimeout(() => {
      setF(blank);
      setTried(false);
      m.reset();
    }, 250);
  };
  const submit = () => {
    setTried(true);
    if (Object.keys(errs).length === 0) m.mutate();
  };

  return (
    <Drawer
      open={open}
      onClose={close}
      title="新建用户"
      sub="带 * 的为必填项。"
      footer={
        <>
          <Button onClick={close}>取消</Button>
          <Button kind="primary" type="submit" form="user-create" disabled={m.isPending}>{m.isPending ? "正在创建…" : "创建用户"}</Button>
        </>
      }
    >
      <form id="user-create" className={a.form} noValidate onSubmit={(e) => (e.preventDefault(), submit())}>
        <FormGrid>
          <Field label="用户名 *" hint={show("username") ? undefined : "登录用，创建后不能修改"}>
            <input className={inputCls} autoComplete="off" value={f.username} aria-invalid={!!show("username")} onChange={(e) => set({ username: e.target.value.trim() })} />
            <Err m={show("username")} />
          </Field>
          <Field label="初始密码 *" hint={show("password") ? undefined : f.user_type === "student" ? "至少 8 位；学生首次登录必须修改" : "至少 8 位，请线下告知本人"}>
            <input className={inputCls} type="password" autoComplete="new-password" value={f.password} aria-invalid={!!show("password")} onChange={(e) => set({ password: e.target.value })} />
            <Err m={show("password")} />
          </Field>
          <Field label="姓名 *">
            <input className={inputCls} maxLength={64} value={f.real_name} aria-invalid={!!show("real_name")} onChange={(e) => set({ real_name: e.target.value })} />
            <Err m={show("real_name")} />
          </Field>
          <Field label="联系方式">
            <input className={inputCls} maxLength={128} placeholder="手机号或邮箱" value={f.contact_info} aria-invalid={!!show("contact_info")} onChange={(e) => set({ contact_info: e.target.value })} />
            <Err m={show("contact_info")} />
          </Field>
          <Field label="用户类型 *">
            <Select value={f.user_type} onChange={(e) => {
              const t = e.target.value as UserType;
              set({
                user_type: t,
                role_code: ROLES_OF[t][0],
                department: t === "employee" && f.department && !orgs.includes(f.department) ? "" : f.department,
              });
            }}>
              {(Object.keys(USER_TYPE) as UserType[]).map((t) => <option key={t} value={t}>{USER_TYPE[t]}</option>)}
            </Select>
          </Field>
          <Field label="角色 *">
            <Select value={f.role_code} disabled={ROLES_OF[f.user_type].length === 1} onChange={(e) => set({ role_code: e.target.value as RoleCode })}>
              {ROLES_OF[f.user_type].map((r) => <option key={r} value={r}>{ROLE[r]}</option>)}
            </Select>
          </Field>
          <DeptField value={f.department} orgs={orgs} err={show("department")} onChange={(v) => set({ department: v })} employee={f.user_type === "employee"} />
          {f.user_type === "student" && (
            <>
              <Field label="学号">
                <input className={inputCls} maxLength={32} value={f.student_no} onChange={(e) => set({ student_no: e.target.value })} />
                <Err m={show("student_no")} />
              </Field>
              <Field label="学籍状态">
                <Select value={f.student_status} onChange={(e) => set({ student_status: e.target.value as StudentStatus })}>
                  {(Object.keys(STUDENT_STATUS) as StudentStatus[]).map((v) => (
                    <option key={v} value={v}>{STUDENT_STATUS[v].zh}</option>
                  ))}
                </Select>
              </Field>
              <Field label="院校">
                <input className={inputCls} maxLength={128} value={f.school} onChange={(e) => set({ school: e.target.value })} />
                <Err m={show("school")} />
              </Field>
              <Field label="专业">
                <input className={inputCls} maxLength={128} value={f.major} onChange={(e) => set({ major: e.target.value })} />
                <Err m={show("major")} />
              </Field>
              <Field label="年级">
                <input className={inputCls} maxLength={32} value={f.grade} onChange={(e) => set({ grade: e.target.value })} />
                <Err m={show("grade")} />
              </Field>
              <Field label="留学国家">
                <input className={inputCls} maxLength={64} value={f.abroad_country} onChange={(e) => set({ abroad_country: e.target.value })} />
                <Err m={show("abroad_country")} />
              </Field>
              <Field label="班主任">
                <Select value={f.class_teacher_id} onChange={(e) => set({ class_teacher_id: e.target.value })}>
                  <option value="">未分配</option>
                  {teachers.map((t) => <option key={t.id} value={t.id}>{t.real_name}（{t.username}）</option>)}
                </Select>
              </Field>
              <Field label="入学日期">
                <input className={inputCls} type="date" value={f.enroll_date} onChange={(e) => set({ enroll_date: e.target.value })} />
              </Field>
            </>
          )}
        </FormGrid>
      </form>
    </Drawer>
  );
}

function DeptField({ value, orgs, err, onChange, employee }: { value: string; orgs: string[]; err?: string; onChange: (v: string) => void; employee: boolean }) {
  if (!employee) {
    return (
      <Field label="部门 / 院系" span={2}>
        <input className={inputCls} list="admin-org-names" maxLength={128} value={value} aria-invalid={!!err} onChange={(e) => onChange(e.target.value)} />
        <datalist id="admin-org-names">
          {orgs.map((o) => <option key={o} value={o} />)}
        </datalist>
        <Err m={err} />
      </Field>
    );
  }
  const legacy = value !== "" && !orgs.includes(value);
  return (
    <Field label="部门" span={2} hint={err ? undefined : "只能选择组织架构里启用中的组织；留空表示暂未归入组织"}>
      <Select value={value} aria-invalid={!!err} onChange={(e) => onChange(e.target.value)}>
        <option value="">未归入组织</option>
        {orgs.map((o) => <option key={o} value={o}>{o}</option>)}
        {legacy && <option value={value}>{value}（当前填写，不在启用中的组织里）</option>}
      </Select>
      <Err m={err} />
    </Field>
  );
}

/* ---------------- 编辑 ---------------- */

function EditDrawer({ user, me, onClose, onSaved }: { user: User | null; me: Me; onClose: () => void; onSaved: (u: User) => void }) {
  return user ? <EditBody key={user.id} user={user} me={me} onClose={onClose} onSaved={onSaved} /> : null;
}

function EditBody({ user, me, onClose, onSaved }: { user: User; me: Me; onClose: () => void; onSaved: (u: User) => void }) {
  const qc = useQueryClient();
  const orgs = useOrgNames();
  const init = {
    real_name: user.real_name,
    role_code: (user.role_code ?? ROLES_OF[user.user_type][0]) as RoleCode,
    department: user.department ?? "",
    contact_info: user.contact_info ?? "",
    status: user.status,
  };
  const [f, setF] = useState(init);
  const set = (patch: Partial<typeof init>) => setF((x) => ({ ...x, ...patch }));
  const self = user.id === me.id;

  const errs: Partial<Record<keyof typeof init, string>> = {};
  if (!f.real_name.trim()) errs.real_name = "姓名不能为空";
  else if (f.real_name.trim().length > 64) errs.real_name = "姓名不超过 64 个字";
  if (f.department.trim().length > 128) errs.department = "部门不超过 128 个字";
  if (f.contact_info.trim().length > 128) errs.contact_info = "联系方式不超过 128 个字";

  const diff: Record<string, unknown> = {};
  if (f.real_name.trim() !== init.real_name) diff.real_name = f.real_name.trim();
  if (f.role_code !== init.role_code) diff.role_code = f.role_code;
  if (f.department.trim() !== init.department) diff.department = f.department.trim() || null;
  if (f.contact_info.trim() !== init.contact_info) diff.contact_info = f.contact_info.trim() || null;
  if (f.status !== init.status) diff.status = f.status;

  const m = useMutation({
    mutationFn: async () => (await request<User>("updateUser", { path: { user_id: user.id }, data: diff })).data,
    onSuccess: (u) => {
      toast(diff.status === "disabled" ? "已保存，该账号已停用" : diff.status === "normal" ? "已保存，该账号已启用" : "已保存");
      qc.invalidateQueries({ queryKey: ["admin", "users"] });
      qc.invalidateQueries({ queryKey: ["org", "tree"] });
      onSaved(u);
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  const submit = () => {
    if (Object.keys(errs).length) return toast("请先修正标红的内容", "err");
    if (Object.keys(diff).length === 0) return toast("没有需要保存的修改");
    m.mutate();
  };

  const roles = ROLES_OF[user.user_type];
  return (
    <Drawer
      open
      onClose={onClose}
      title={user.real_name}
      sub={
        <>
          <Chip tone={USER_STATUS[user.status].tone}>{USER_STATUS[user.status].zh}</Chip>
          <span>{USER_TYPE[user.user_type]} · {user.username}</span>
        </>
      }
      footer={
        <>
          <ResetPassword user={user} />
          <Button onClick={onClose}>关闭</Button>
          <Button kind="primary" type="submit" form="user-edit" disabled={m.isPending}>{m.isPending ? "正在保存…" : "保存修改"}</Button>
        </>
      }
    >
      <form id="user-edit" className={a.form} noValidate onSubmit={(e) => (e.preventDefault(), submit())}>
        <Facts
          items={[
            { k: "用户名", v: user.username },
            { k: "用户类型", v: USER_TYPE[user.user_type] },
            { k: "用户编号", v: `#${user.id}` },
            { k: "创建时间", v: user.create_time ? dayjs(user.create_time).format("YYYY年M月D日 HH:mm") : "—" },
          ]}
        />
        <FormGrid>
          <Field label="姓名 *">
            <input className={inputCls} maxLength={64} value={f.real_name} aria-invalid={!!errs.real_name} onChange={(e) => set({ real_name: e.target.value })} />
            <Err m={errs.real_name} />
          </Field>
          <Field label="角色" hint={self ? "不能取消自己的管理员角色" : roles.length === 1 ? `${USER_TYPE[user.user_type]}账号只有这一种角色` : undefined}>
            <Select value={f.role_code} disabled={self || roles.length === 1} onChange={(e) => set({ role_code: e.target.value as RoleCode })}>
              {roles.map((r) => <option key={r} value={r}>{ROLE[r]}</option>)}
            </Select>
          </Field>
          <Field label="联系方式">
            <input className={inputCls} maxLength={128} placeholder="手机号或邮箱" value={f.contact_info} aria-invalid={!!errs.contact_info} onChange={(e) => set({ contact_info: e.target.value })} />
            <Err m={errs.contact_info} />
          </Field>
          <Field label="账号状态" hint={self ? "不能停用自己的账号" : f.status === "disabled" && init.status === "normal" ? "保存后该账号立即无法登录" : undefined}>
            <Select value={f.status} disabled={self} onChange={(e) => set({ status: e.target.value as User["status"] })}>
              <option value="normal">正常</option>
              <option value="disabled">停用</option>
            </Select>
          </Field>
          <DeptField value={f.department} orgs={orgs} err={errs.department} onChange={(v) => set({ department: v })} employee={user.user_type === "employee"} />
        </FormGrid>
      </form>
    </Drawer>
  );
}

function ResetPassword({ user }: { user: User }) {
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  /** 临时密码只放在组件状态里，关闭弹窗即清掉，不进请求缓存。 */
  const [pwd, setPwd] = useState<string | null>(null);

  const reset = async () => {
    setBusy(true);
    try {
      const r = await request<{ temporary_password: string }>("resetUserPassword", { path: { user_id: user.id } });
      setConfirm(false);
      setPwd(r.data.temporary_password);
    } catch (e) {
      toast(errMsg(e), "err");
    } finally {
      setBusy(false);
    }
  };
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(pwd ?? "");
      toast("已复制到剪贴板");
    } catch {
      toast("复制失败，请手动选中后复制", "err");
    }
  };

  return (
    <>
      <Button className={a.footLeft} onClick={() => setConfirm(true)}>重置密码</Button>

      <Modal
        open={confirm}
        onClose={() => !busy && setConfirm(false)}
        title="重置密码"
        footer={
          <>
            <Button disabled={busy} onClick={() => setConfirm(false)}>取消</Button>
            <Button kind="danger" disabled={busy} onClick={reset}>{busy ? "正在重置…" : "确认重置"}</Button>
          </>
        }
      >
        <p style={{ margin: 0 }}>将为「{user.real_name}」（{user.username}）生成一个新的临时密码，原密码立即失效。</p>
      </Modal>

      <Modal
        open={pwd != null}
        onClose={() => setPwd(null)}
        title="新的临时密码"
        footer={
          <>
            <Button onClick={copy}>复制密码</Button>
            <Button kind="primary" onClick={() => setPwd(null)}>我已记下</Button>
          </>
        }
      >
        <input className={a.pwd} readOnly value={pwd ?? ""} aria-label="临时密码" onFocus={(e) => e.target.select()} />
        <div className={p.note} data-tone="orange">
          密码只显示这一次，关闭后无法再查看。请复制后通过安全渠道告知「{user.real_name}」，并提醒其登录后尽快修改。
        </div>
      </Modal>
    </>
  );
}
