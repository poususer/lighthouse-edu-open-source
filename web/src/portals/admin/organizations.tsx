import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { request } from "../../shared/api-client";
import { ROLE } from "../../shared/labels";
import type { Page, S } from "../../shared/types";
import { Button, Card, Checkbox, Chip, Drawer, errMsg, Facts, Field, FormGrid, inputCls, Modal, PageHead, Select, toast } from "../../shared/ui/kit";
import { BoardState, Skeleton } from "../../shared/ui/state";
import p from "../../shared/ui/page.module.css";
import a from "./admin.module.css";

type Org = S["Organization"];
type TreeNode = S["OrganizationTreeNode"];
type User = S["User"];
type Row = Org & { depth: number };
type Member = NonNullable<TreeNode["employees"]>[number];
type MemberTarget = { id: number; member: Member; org: Row };

const LEVEL = ["", "一级", "二级", "三级"];
const Err = ({ m }: { m?: string }) => (m ? <small className={a.err} role="alert">{m}</small> : null);

/** 平铺列表按 parent_id 拼成树，再按「排序值、编号」深度优先展开。 */
function flatten(list: Org[]): Row[] {
  const ids = new Set(list.map((o) => o.id));
  const kids = new Map<number | null, Org[]>();
  for (const o of list) {
    const k = o.parent_id != null && ids.has(o.parent_id) ? o.parent_id : null;
    kids.set(k, [...(kids.get(k) ?? []), o]);
  }
  const out: Row[] = [];
  const walk = (parent: number | null, depth: number) => {
    const xs = (kids.get(parent) ?? []).sort((x, y) => (x.sort_order ?? 0) - (y.sort_order ?? 0) || x.id - y.id);
    for (const o of xs) {
      out.push({ ...o, depth });
      walk(o.id, depth + 1);
    }
  };
  walk(null, 0);
  return out;
}

/** 可担任负责人的账号：员工和管理员。 */
function useManagers() {
  const q = useQuery({
    queryKey: ["admin", "users", "managers"],
    staleTime: 60_000,
    queryFn: async () => {
      const get = async (user_type: "employee" | "admin") =>
        (await request<Page<User>>("listUsers", { params: { user_type, page_size: 200 } })).data.items;
      const [e, ad] = await Promise.all([get("employee"), get("admin")]);
      return [...e, ...ad];
    },
  });
  const all = q.data ?? [];
  const map = new Map(all.map((u) => [u.id, u]));
  const name = (id?: number | null) => (id == null ? "未设置" : map.get(id)?.real_name ?? `#${id}`);
  return { all, name, map };
}

export function Component() {
  const orgs = useQuery({
    queryKey: ["admin", "orgs"],
    queryFn: async () => (await request<Org[]>("listOrganizations")).data,
  });
  const tree = useQuery({
    queryKey: ["org", "tree"],
    queryFn: async () => (await request<TreeNode[]>("getOrgTree")).data,
  });
  const managers = useManagers();
  const unassigned = useQuery({
    queryKey: ["admin", "users", "unassigned"],
    queryFn: async () =>
      (await request<Page<User>>("listUsers", {
        params: { user_type: "employee", status: "normal", unassigned: true, page_size: 200 },
      })).data,
  });
  const [sel, setSel] = useState<number | null>(null);
  const [expanded, setExpanded] = useState<Set<number>>(new Set());
  const toggle = (id: number) =>
    setExpanded((x) => {
      const n = new Set(x);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });
  const [editing, setEditing] = useState<Org | null>(null);
  const [creating, setCreating] = useState<{ parent: number | null } | null>(null);
  const [search, setSearch] = useState("");
  const [cursor, setCursor] = useState(-1);
  const [memberOpen, setMemberOpen] = useState<MemberTarget | null>(null);

  const rows = useMemo(() => flatten(orgs.data ?? []), [orgs.data]);
  const rowsById = useMemo(() => new Map(rows.map((r) => [r.id, r])), [rows]);
  const members = useMemo(() => {
    const map = new Map<number, Member[]>();
    const walk = (ns: TreeNode[] = []) => ns.forEach((n) => (map.set(n.id, n.employees ?? []), walk(n.children)));
    walk(tree.data);
    return map;
  }, [tree.data]);

  const keyword = search.trim().toLowerCase();
  const matches = useMemo(() => {
    if (!keyword) return [] as { kind: "org" | "member"; orgId: number; memberId?: number }[];
    const out: { kind: "org" | "member"; orgId: number; memberId?: number }[] = [];
    for (const r of rows) {
      if (r.org_name.toLowerCase().includes(keyword)) out.push({ kind: "org", orgId: r.id });
      for (const e of members.get(r.id) ?? []) {
        if ((e.real_name ?? "").toLowerCase().includes(keyword)) out.push({ kind: "member", orgId: r.id, memberId: e.id });
      }
    }
    return out;
  }, [keyword, rows, members]);
  const hitOrgs = useMemo(() => new Set(matches.filter((m) => m.kind === "org").map((m) => m.orgId)), [matches]);
  const hitMembers = useMemo(
    () => new Set(matches.flatMap((m) => (m.kind === "member" && m.memberId != null ? [m.memberId] : []))),
    [matches],
  );

  useEffect(() => setCursor(-1), [keyword]);
  useEffect(() => {
    if (!keyword || matches.length === 0) return;
    setExpanded((prev) => {
      const next = new Set(prev);
      for (const m of matches) {
        next.add(m.orgId);
        let parent = rowsById.get(m.orgId)?.parent_id;
        while (parent != null) {
          next.add(parent);
          parent = rowsById.get(parent)?.parent_id;
        }
      }
      if (next.size === prev.size && [...next].every((id) => prev.has(id))) return prev;
      return next;
    });
  }, [keyword, matches, rowsById]);

  const expandFor = (orgId: number) =>
    setExpanded((prev) => {
      const next = new Set(prev);
      next.add(orgId);
      let parent = rowsById.get(orgId)?.parent_id;
      while (parent != null) {
        next.add(parent);
        parent = rowsById.get(parent)?.parent_id;
      }
      return next;
    });

  const jumpTo = (index: number) => {
    const match = matches[index];
    if (!match) return;
    setSel(match.orgId);
    expandFor(match.orgId);
    const id = match.kind === "org" ? `org-node-${match.orgId}` : `member-node-${match.memberId}`;
    requestAnimationFrame(() => document.getElementById(id)?.scrollIntoView({ block: "nearest" }));
  };

  const cur = rows.find((r) => r.id === sel) ?? rows[0];
  const parentOf = (o: Org) => rows.find((r) => r.id === o.parent_id);

  return (
    <div className={p.page}>
      <PageHead
        title="组织架构"
        sub="最多三级。点击成员查看详情；搜索姓名或组织名可快速定位。"
        actions={<Button kind="primary" onClick={() => setCreating({ parent: null })}>新建组织</Button>}
      />

      <div className={p.two}>
        <Card title="组织树" extra={orgs.data && <span className={p.small}>共 {orgs.data.length} 个组织</span>}>
          <div className={a.treeSearch}>
            <input
              className={inputCls}
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  if (matches.length) {
                    const next = (cursor + 1) % matches.length;
                    setCursor(next);
                    jumpTo(next);
                  }
                } else if (e.key === "Escape") {
                  setSearch("");
                }
              }}
              placeholder="搜索组织名或成员姓名，回车定位"
              aria-label="搜索组织或成员"
            />
            {search && (
              <button type="button" className={a.searchClear} onClick={() => setSearch("")} aria-label="清除搜索">
                ×
              </button>
            )}
          </div>
          {keyword && (
            <p className={a.searchHint} role="status">
              {matches.length ? `共 ${matches.length} 项 · Enter 逐个定位` : `没有找到「${search.trim()}」相关的组织或成员`}
            </p>
          )}
          {orgs.isPending && <div className={p.stack}>{[0, 1, 2, 3].map((i) => <Skeleton key={i} h={22} />)}</div>}
          {orgs.isError && <BoardState code="加载失败" title={errMsg(orgs.error, "组织数据暂时取不到")} hint="请稍后刷新重试。" />}
          {orgs.data && rows.length === 0 && <BoardState code="暂无" title="还没有组织" hint="点右上角「新建组织」开始搭建。" />}
          <div className={a.tree} role="tree">
            {rows.map((r) => {
              const list = members.get(r.id) ?? [];
              const open = expanded.has(r.id);
              return (
                <div key={r.id} role="none">
                  <button
                    id={`org-node-${r.id}`}
                    type="button"
                    role="treeitem"
                    aria-expanded={open}
                    className={a.treeRow}
                    style={{ ["--depth" as string]: r.depth }}
                    data-level={r.org_level}
                    data-off={r.status === 0 || undefined}
                    data-match={hitOrgs.has(r.id) || undefined}
                    aria-current={cur?.id === r.id}
                    onClick={() => {
                      setSel(r.id);
                      if (cur?.id === r.id || !open) toggle(r.id);
                    }}
                  >
                    <span className={a.treeName}>
                      <i className={a.caret} data-open={open || undefined} aria-hidden>▸</i>
                      <b>{r.org_name}</b>
                      {r.status === 0 && <Chip tone="muted">已停用</Chip>}
                    </span>
                    <span className={a.treeMeta}>
                      {r.manager_id != null && <span data-hide-sm>负责人 {managers.name(r.manager_id)}</span>}
                      <span>{list.length} 人</span>
                    </span>
                  </button>
                  {open && (
                    <ul className={a.treeMembers} role="group" style={{ ["--depth" as string]: r.depth + 1 }}>
                      {tree.isPending && <li className={p.small + " " + a.treeEmpty}>加载成员…</li>}
                      {!tree.isPending && list.length === 0 && <li className={p.small + " " + a.treeEmpty}>暂无成员</li>}
                      {list.map((e) => (
                        <li key={e.id} id={`member-node-${e.id}`} data-match={(e.id != null && hitMembers.has(e.id)) || undefined}>
                          <button type="button" className={a.treeMember} onClick={() => e.id != null && setMemberOpen({ id: e.id, member: e, org: r })}>
                            <span className={a.avatar}>{e.real_name?.slice(-1)}</span>
                            <span>{e.real_name}</span>
                            {e.id === r.manager_id && <Chip tone="orange">负责人</Chip>}
                            <span className={a.memberGo} aria-hidden>›</span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              );
            })}
          </div>
        </Card>

        {cur && (
          <Card
            title={cur.org_name}
            extra={
              <span className={p.row}>
                <Button size="sm" onClick={() => setEditing(cur)}>编辑</Button>
                <Button
                  size="sm"
                  kind="primary"
                  disabled={cur.org_level >= 3 || cur.status === 0}
                  title={cur.org_level >= 3 ? "三级组织下不能再建下级" : cur.status === 0 ? "已停用的组织不能新建下级" : undefined}
                  onClick={() => setCreating({ parent: cur.id })}
                >
                  新建下级
                </Button>
              </span>
            }
          >
            <div className={p.stack} style={{ gap: 18 }}>
              <Facts
                items={[
                  { k: "层级", v: LEVEL[cur.org_level] ?? cur.org_level },
                  { k: "上级组织", v: parentOf(cur)?.org_name ?? "无（一级组织）" },
                  { k: "负责人", v: managers.name(cur.manager_id) },
                  { k: "排序值", v: cur.sort_order ?? 0 },
                  { k: "状态", v: cur.status === 0 ? <Chip tone="muted">已停用</Chip> : <Chip tone="green">启用</Chip> },
                  { k: "成员", v: `${members.get(cur.id)?.length ?? 0} 人` },
                ]}
              />
              <Members
                org={cur}
                members={members.get(cur.id) ?? []}
                loading={tree.isPending}
                users={managers.all}
                onOpen={(m) => m.id != null && setMemberOpen({ id: m.id, member: m, org: cur })}
              />
            </div>
          </Card>
        )}
      </div>

      <Card
        title="未归入组织的员工"
        extra={unassigned.data && <span className={p.small}>共 {unassigned.data.total} 人</span>}
      >
        {unassigned.isPending && <Skeleton h={20} />}
        {unassigned.isError && (
          <p className={p.small} style={{ margin: 0 }}>{errMsg(unassigned.error, "未归入组织的数据暂时取不到")}</p>
        )}
        {unassigned.data && unassigned.data.total === 0 && (
          <p className={p.small} style={{ margin: 0 }}>所有在职员工都已归入组织。</p>
        )}
        {unassigned.data && unassigned.data.total > 0 && (
          <div className={p.stack} style={{ gap: 10 }}>
            <p className={p.small} style={{ margin: 0 }}>
              部门为空，或填写的名称不在组织架构里。请到「用户管理」逐个把部门改成启用中的组织。
            </p>
            <ul className={a.members}>
              {unassigned.data.items.map((u) => (
                <li key={u.id}>
                  <span className={a.memberRow} style={{ cursor: "default" }}>
                    <span className={a.avatar}>{u.real_name.slice(-1)}</span>
                    <span className={p.stack} style={{ gap: 0, minWidth: 0 }}>
                      <span className={p.strong}>{u.real_name}</span>
                      <span className={p.small + " " + p.clip}>
                        {u.department ? `当前填写：${u.department}` : "未填写部门"}
                      </span>
                    </span>
                  </span>
                </li>
              ))}
            </ul>
            {unassigned.data.total > unassigned.data.items.length && (
              <p className={p.small} style={{ margin: 0 }}>
                仅列出前 {unassigned.data.items.length} 人，其余请到「用户管理」继续处理。
              </p>
            )}
          </div>
        )}
      </Card>

      {creating && (
        <CreateDrawer
          parent={creating.parent}
          rows={rows}
          managers={managers.all}
          onClose={() => setCreating(null)}
          onDone={(o) => setSel(o.id)}
        />
      )}
      {editing && <EditDrawer key={editing.id} org={editing} rows={rows} managers={managers.all} onClose={() => setEditing(null)} />}
      {memberOpen && (
        <MemberDrawer
          key={memberOpen.id}
          target={memberOpen}
          rows={rows}
          users={managers.all}
          onClose={() => setMemberOpen(null)}
        />
      )}
    </div>
  );
}

/* ---------------- 成员分配 ---------------- */

/** 员工所属组织就是账号的「部门」字段，分配即修改部门（updateUser）。 */
function Members({ org, members, loading, users, onOpen }: {
  org: Row;
  members: Member[];
  loading: boolean;
  users: User[];
  onOpen: (m: Member) => void;
}) {
  const [adding, setAdding] = useState(false);

  return (
    <div className={p.stack} style={{ gap: 10 }}>
      <div className={p.spread}>
        <span className={p.muted}>成员（{members.length}）· 点击成员查看详情</span>
        <Button
          size="sm"
          kind="primary"
          disabled={org.status === 0}
          title={org.status === 0 ? "已停用的组织不能添加成员" : undefined}
          onClick={() => setAdding(true)}
        >
          + 添加成员
        </Button>
      </div>
      {loading ? (
        <Skeleton h={20} />
      ) : members.length === 0 ? (
        <p className={p.small} style={{ margin: 0 }}>暂无成员，点「添加成员」加入员工。</p>
      ) : (
        <ul className={a.members}>
          {members.map((e) => {
            const u = users.find((x) => x.id === e.id);
            return (
              <li key={e.id}>
                <button type="button" className={a.memberRow} onClick={() => onOpen(e)}>
                  <span className={a.avatar}>{e.real_name?.slice(-1)}</span>
                  <span className={p.stack} style={{ gap: 0, minWidth: 0 }}>
                    <span className={p.strong}>
                      {e.real_name}
                      {e.id === org.manager_id && <> <Chip tone="orange">负责人</Chip></>}
                    </span>
                    <span className={p.small + " " + p.clip}>
                      {[u?.role_code && ROLE[u.role_code as keyof typeof ROLE], u?.contact_info || e.contact_info].filter(Boolean).join(" · ") || "点击查看详情"}
                    </span>
                  </span>
                  <span className={a.memberGo} aria-hidden>›</span>
                </button>
              </li>
            );
          })}
        </ul>
      )}
      {adding && <AddMembers org={org} members={members} users={users} onClose={() => setAdding(false)} />}
    </div>
  );
}

/** 添加成员：搜索姓名/现属部门，多选后逐个保存。 */
function AddMembers({ org, members, users, onClose }: { org: Row; members: Member[]; users: User[]; onClose: () => void }) {
  const qc = useQueryClient();
  const [keyword, setKeyword] = useState("");
  const [picked, setPicked] = useState<Set<number>>(new Set());
  const memberIds = useMemo(() => new Set(members.map((m) => m.id)), [members]);
  const k = keyword.trim().toLowerCase();
  const candidates = useMemo(
    () => users
      .filter((u) => u.user_type === "employee" && u.status === "normal" && !memberIds.has(u.id))
      .filter((u) => !k || u.real_name.toLowerCase().includes(k) || (u.department ?? "").toLowerCase().includes(k))
      .sort((x, y) => Number(!!x.department) - Number(!!y.department) || x.real_name.localeCompare(y.real_name, "zh")),
    [users, memberIds, k],
  );
  const toggle = (id: number) =>
    setPicked((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  const m = useMutation({
    mutationFn: async () => {
      const ids = [...picked];
      const results = await Promise.allSettled(
        ids.map((id) => request<User>("updateUser", { path: { user_id: id }, data: { department: org.org_name } })),
      );
      const failed = ids.filter((_, i) => results[i].status === "rejected");
      return { ok: ids.length - failed.length, failed };
    },
    onSuccess: ({ ok, failed }) => {
      qc.invalidateQueries({ queryKey: ["org", "tree"] });
      qc.invalidateQueries({ queryKey: ["admin", "users"] });
      if (failed.length === 0) {
        toast(`已加入 ${ok} 人`);
        onClose();
      } else {
        setPicked(new Set(failed));
        toast(`已加入 ${ok} 人，${failed.length} 人失败，请重试`, "err");
      }
    },
  });

  return (
    <Modal
      open
      onClose={onClose}
      title={`添加成员到「${org.org_name}」`}
      footer={
        <>
          <Button onClick={onClose}>取消</Button>
          <Button kind="primary" disabled={!picked.size || m.isPending} onClick={() => m.mutate()}>
            {m.isPending ? "正在加入…" : `加入 ${picked.size} 人`}
          </Button>
        </>
      }
    >
      <div className={a.addSearch}>
        <input
          className={inputCls}
          value={keyword}
          onChange={(e) => setKeyword(e.target.value)}
          placeholder="搜索姓名或部门"
          aria-label="搜索候选成员"
        />
      </div>
      <div className={a.addList}>
        {candidates.length === 0 && (
          <p className={p.small} style={{ margin: 0 }}>
            {k ? `没有找到「${keyword.trim()}」相关的员工` : "所有员工都已经在本组织里。"}
          </p>
        )}
        {candidates.map((u) => (
          <label key={u.id} className={a.addRow}>
            <Checkbox checked={picked.has(u.id)} onChange={() => toggle(u.id)} />
            <span className={p.strong}>{u.real_name}</span>
            <span className={p.small}>{u.department ? `现属 ${u.department}` : "未分配"}</span>
          </label>
        ))}
      </div>
      <p className={a.addHint}>调动的只是员工所属组织，账号和角色不变。</p>
    </Modal>
  );
}

/** 成员详情：查看资料、调到其他组织、移出组织。 */
function MemberDrawer({ target, rows, users, onClose }: {
  target: MemberTarget;
  rows: Row[];
  users: User[];
  onClose: () => void;
}) {
  const qc = useQueryClient();
  const [moving, setMoving] = useState(false);
  const [confirmOut, setConfirmOut] = useState(false);
  const user = users.find((u) => u.id === target.id);
  const name = user?.real_name ?? target.member.real_name;
  const options = rows.filter((r) => r.id !== target.org.id && r.status !== 0);

  const m = useMutation({
    mutationFn: async ({ department, label }: { department: string; label: string }) =>
      (await request<User>("updateUser", { path: { user_id: target.id }, data: { department } })).data,
    onSuccess: (_u, v) => {
      toast(v.label);
      qc.invalidateQueries({ queryKey: ["org", "tree"] });
      qc.invalidateQueries({ queryKey: ["admin", "users"] });
      onClose();
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  return (
    <Drawer
      open
      onClose={onClose}
      title={name}
      sub={
        <>
          <Chip tone="navy">员工</Chip>
          <span>{target.org.org_name}</span>
          {target.id === target.org.manager_id && <Chip tone="orange">负责人</Chip>}
        </>
      }
      footer={
        <>
          <Button kind="danger" disabled={m.isPending} onClick={() => setConfirmOut(true)}>移出组织</Button>
          <Button onClick={onClose}>关闭</Button>
        </>
      }
    >
      <Facts
        items={[
          { k: "所属组织", v: target.org.org_name },
          { k: "角色", v: user?.role_code ? ROLE[user.role_code as keyof typeof ROLE] ?? user.role_code : "—" },
          { k: "联系方式", v: user?.contact_info || target.member.contact_info || "—" },
          { k: "账号状态", v: user ? <Chip tone={user.status === "normal" ? "green" : "muted"}>{user.status === "normal" ? "正常" : "已停用"}</Chip> : "—" },
          { k: "用户编号", v: `#${target.id}` },
        ]}
      />
      <div className={p.stack} style={{ gap: 8 }}>
        <div className={p.spread}>
          <span className={p.muted}>调整组织</span>
          <Button size="sm" onClick={() => setMoving((v) => !v)}>{moving ? "收起" : "调到其他组织"}</Button>
        </div>
        {moving && (
          <div className={a.orgPicker} role="listbox" aria-label="选择目标组织">
            {options.map((r) => (
              <button
                key={r.id}
                type="button"
                role="option"
                className={a.orgPick}
                style={{ ["--depth" as string]: r.depth }}
                disabled={m.isPending}
                onClick={() => m.mutate({ department: r.org_name, label: `${name} 已调到「${r.org_name}」` })}
              >
                {r.org_name}
              </button>
            ))}
            {options.length === 0 && <span className={p.small}>没有其他可用组织。</span>}
          </div>
        )}
      </div>

      <Modal
        open={confirmOut}
        onClose={() => !m.isPending && setConfirmOut(false)}
        title="移出组织"
        footer={
          <>
            <Button disabled={m.isPending} onClick={() => setConfirmOut(false)}>再想想</Button>
            <Button
              kind="danger"
              disabled={m.isPending}
              onClick={() => m.mutate({ department: "", label: `${name} 已移出「${target.org.org_name}」` })}
            >
              {m.isPending ? "正在移出…" : "确认移出"}
            </Button>
          </>
        }
      >
        <p style={{ margin: 0 }}>「{name}」将不再属于「{target.org.org_name}」，账号保留，可再分配到其他组织。</p>
      </Modal>
    </Drawer>
  );
}

function ManagerSelect({ value, onChange, managers }: { value: string; onChange: (v: string) => void; managers: User[] }) {
  const active = managers.filter((u) => u.status === "normal" || String(u.id) === value);
  return (
    <Select value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">暂不设置</option>
      {active.map((u) => (
        <option key={u.id} value={u.id}>
          {u.real_name}{u.department ? ` · ${u.department}` : ""}{u.user_type === "admin" ? "（管理员）" : ""}{u.status === "disabled" ? "（已停用）" : ""}
        </option>
      ))}
    </Select>
  );
}

const sortErr = (v: string) => (v.trim() === "" ? undefined : /^\d{1,6}$/.test(v.trim()) ? undefined : "请填写 0 到 999999 之间的整数");
const nameErr = (v: string) => (!v.trim() ? "请填写组织名称" : v.trim().length > 128 ? "名称不超过 128 个字" : undefined);

/* ---------------- 新建 ---------------- */

function CreateDrawer({ parent, rows, managers, onClose, onDone }: {
  parent: number | null;
  rows: Row[];
  managers: User[];
  onClose: () => void;
  onDone: (o: Org) => void;
}) {
  const qc = useQueryClient();
  const [f, setF] = useState({ org_name: "", parent_id: parent == null ? "" : String(parent), manager_id: "", sort_order: "0" });
  const [tried, setTried] = useState(false);
  const set = (patch: Partial<typeof f>) => setF((x) => ({ ...x, ...patch }));

  const parentRow = rows.find((r) => String(r.id) === f.parent_id);
  const level = parentRow ? parentRow.org_level + 1 : 1;
  const errs = { org_name: nameErr(f.org_name), sort_order: sortErr(f.sort_order) };
  const show = (k: keyof typeof errs) => (tried || f[k] !== "" ? errs[k] : undefined);

  const m = useMutation({
    mutationFn: async () =>
      (await request<Org>("createOrganization", {
        data: {
          org_name: f.org_name.trim(),
          org_level: level,
          parent_id: parentRow?.id,
          manager_id: f.manager_id ? Number(f.manager_id) : undefined,
          sort_order: f.sort_order.trim() ? Number(f.sort_order) : 0,
        },
      })).data,
    onSuccess: (o) => {
      toast(`已新建「${o.org_name}」`);
      qc.invalidateQueries({ queryKey: ["admin", "orgs"] });
      qc.invalidateQueries({ queryKey: ["org", "tree"] });
      qc.invalidateQueries({ queryKey: ["admin", "users"] });
      onDone(o);
      onClose();
    },
    onError: (e) => toast(errMsg(e), "err"),
  });
  const submit = () => {
    setTried(true);
    if (!errs.org_name && !errs.sort_order) m.mutate();
  };

  return (
    <Drawer
      open
      onClose={onClose}
      title="新建组织"
      sub={<span>将创建为{LEVEL[level]}组织{parentRow ? `，隶属「${parentRow.org_name}」` : ""}</span>}
      footer={
        <>
          <Button onClick={onClose}>取消</Button>
          <Button kind="primary" type="submit" form="org-create" disabled={m.isPending}>{m.isPending ? "正在创建…" : "创建"}</Button>
        </>
      }
    >
      <form id="org-create" className={a.form} noValidate onSubmit={(e) => (e.preventDefault(), submit())}>
        <FormGrid>
          <Field label="组织名称 *" span={2} hint={show("org_name") ? undefined : "创建后可在右侧直接添加成员"}>
            <input className={inputCls} maxLength={128} value={f.org_name} aria-invalid={!!show("org_name")} onChange={(e) => set({ org_name: e.target.value })} />
            <Err m={show("org_name")} />
          </Field>
          <Field label="上级组织" hint="层级随上级自动确定，最多三级">
            <Select value={f.parent_id} onChange={(e) => set({ parent_id: e.target.value })}>
              <option value="">无（一级组织）</option>
              {rows.filter((r) => r.org_level < 3 && r.status !== 0).map((r) => (
                <option key={r.id} value={r.id}>{"　".repeat(r.depth)}{r.org_name}</option>
              ))}
            </Select>
          </Field>
          <Field label="层级">
            <input className={inputCls} value={`${LEVEL[level]}组织`} readOnly disabled />
          </Field>
          <Field label="负责人">
            <ManagerSelect value={f.manager_id} onChange={(v) => set({ manager_id: v })} managers={managers} />
          </Field>
          <Field label="排序值" hint={show("sort_order") ? undefined : "同级内从小到大排列"}>
            <input className={inputCls} inputMode="numeric" value={f.sort_order} aria-invalid={!!show("sort_order")} onChange={(e) => set({ sort_order: e.target.value })} />
            <Err m={show("sort_order")} />
          </Field>
        </FormGrid>
      </form>
    </Drawer>
  );
}

/* ---------------- 编辑 ---------------- */

function EditDrawer({ org, rows, managers, onClose }: { org: Org; rows: Row[]; managers: User[]; onClose: () => void }) {
  const qc = useQueryClient();
  const init = {
    org_name: org.org_name,
    manager_id: org.manager_id == null ? "" : String(org.manager_id),
    sort_order: String(org.sort_order ?? 0),
    status: String(org.status ?? 1),
  };
  const [f, setF] = useState(init);
  const set = (patch: Partial<typeof f>) => setF((x) => ({ ...x, ...patch }));
  const errs = { org_name: nameErr(f.org_name), sort_order: f.sort_order.trim() === "" ? "请填写排序值" : sortErr(f.sort_order) };
  const activeKids = rows.filter((r) => r.parent_id === org.id && r.status !== 0);

  const diff: Record<string, unknown> = {};
  if (f.org_name.trim() !== init.org_name) diff.org_name = f.org_name.trim();
  if (f.manager_id !== init.manager_id) diff.manager_id = f.manager_id ? Number(f.manager_id) : null;
  if (f.sort_order.trim() !== init.sort_order) diff.sort_order = Number(f.sort_order);
  if (f.status !== init.status) diff.status = Number(f.status);

  const m = useMutation({
    mutationFn: async () => (await request<Org>("updateOrganization", { path: { org_id: org.id }, data: diff })).data,
    onSuccess: () => {
      toast("已保存");
      qc.invalidateQueries({ queryKey: ["admin", "orgs"] });
      qc.invalidateQueries({ queryKey: ["org", "tree"] });
      qc.invalidateQueries({ queryKey: ["admin", "users"] });
      onClose();
    },
    onError: (e) => toast(errMsg(e), "err"),
  });
  const submit = () => {
    if (errs.org_name || errs.sort_order) return toast("请先修正标红的内容", "err");
    if (Object.keys(diff).length === 0) return toast("没有需要保存的修改");
    m.mutate();
  };

  return (
    <Drawer
      open
      onClose={onClose}
      title={`编辑「${org.org_name}」`}
      sub={<span>{LEVEL[org.org_level]}组织{rows.find((r) => r.id === org.parent_id) ? ` · 隶属「${rows.find((r) => r.id === org.parent_id)!.org_name}」` : ""}</span>}
      footer={
        <>
          <Button onClick={onClose}>取消</Button>
          <Button kind="primary" type="submit" form="org-edit" disabled={m.isPending}>{m.isPending ? "正在保存…" : "保存修改"}</Button>
        </>
      }
    >
      <form id="org-edit" className={a.form} noValidate onSubmit={(e) => (e.preventDefault(), submit())}>
        <FormGrid>
          <Field label="组织名称 *" span={2} hint={errs.org_name ? undefined : f.org_name.trim() !== init.org_name ? "改名后，成员会自动跟随到新名称" : undefined}>
            <input className={inputCls} maxLength={128} value={f.org_name} aria-invalid={!!errs.org_name} onChange={(e) => set({ org_name: e.target.value })} />
            <Err m={errs.org_name} />
          </Field>
          <Field label="负责人">
            <ManagerSelect value={f.manager_id} onChange={(v) => set({ manager_id: v })} managers={managers} />
          </Field>
          <Field label="排序值" hint={errs.sort_order ? undefined : "同级内从小到大排列"}>
            <input className={inputCls} inputMode="numeric" value={f.sort_order} aria-invalid={!!errs.sort_order} onChange={(e) => set({ sort_order: e.target.value })} />
            <Err m={errs.sort_order} />
          </Field>
          <Field
            label="状态"
            span={2}
            hint={f.status === "0" && init.status === "1" && activeKids.length ? `下面还有 ${activeKids.length} 个启用中的下级组织，停用不会影响它们` : "停用后不能在其下新建组织"}
          >
            <Select value={f.status} onChange={(e) => set({ status: e.target.value })}>
              <option value="1">启用</option>
              <option value="0">停用</option>
            </Select>
          </Field>
        </FormGrid>
      </form>
    </Drawer>
  );
}
