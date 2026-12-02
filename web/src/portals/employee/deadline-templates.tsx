import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { request } from "../../shared/api-client";
import { useMe } from "../../shared/auth";
import { dayjs } from "../../shared/format";
import { DEADLINE_TYPE } from "../../shared/labels";
import type { Page, S } from "../../shared/types";
import {
  Button, Card, Chip, ConfirmDialog, DataTable, Drawer, Field, FilePicker, errMsg, inputCls, Modal, PageHead, Select, toast,
} from "../../shared/ui/kit";
import p from "../../shared/ui/page.module.css";
import css from "./material-templates.module.css";

type Template = S["DeadlineTemplate"];
type TemplateItem = S["DeadlineTemplateItem"];
type ItemInput = S["DeadlineTemplateItemInput"];
type ApplyResult = S["DeadlineTemplateApplyResult"];
type RosterItem = S["StudentRosterItem"];
type Profile = S["StudentProfile"];
type DeadlineType = TemplateItem["deadline_type"];

const FILE_LIMIT = 10 * 1024 * 1024;
const FILE_ACCEPT = ".pdf,.docx,.xlsx";

let seq = 0;
const nextKey = () => String(++seq);

type DraftItem = {
  key: string;
  title: string;
  deadline_type: DeadlineType;
  description: string;
  offset_days: string;
  reminder_enabled: boolean;
  reminder_days: string;
};

function toDraft(item: TemplateItem | ItemInput): DraftItem {
  return {
    key: nextKey(),
    title: item.title,
    deadline_type: item.deadline_type ?? "other",
    description: item.description ?? "",
    offset_days: String(item.offset_days ?? 0),
    reminder_enabled: item.reminder_enabled ?? true,
    reminder_days: (item.reminder_days ?? [7, 3, 1]).join(","),
  };
}

function emptyDraft(): DraftItem {
  return toDraft({
    title: "",
    deadline_type: "other",
    offset_days: 0,
    reminder_enabled: true,
    reminder_days: [7, 3, 1],
  });
}

function offsetLabel(days: number) {
  if (days === 0) return "基准日当天";
  return days > 0 ? `基准日后 ${days} 天` : `基准日前 ${Math.abs(days)} 天`;
}

export function Component() {
  const me = useMe().data;
  const qc = useQueryClient();
  const nav = useNavigate();
  const [searchParams] = useSearchParams();
  const [editor, setEditor] = useState<{ template: Template | null; seed: ItemInput[] } | null>(null);
  const [extracting, setExtracting] = useState(false);
  const [applying, setApplying] = useState<Template | null>(null);
  const [singleApplying, setSingleApplying] = useState<Template | null>(null);
  const [stopping, setStopping] = useState<Template | null>(null);
  const requestedStudentId = Number(searchParams.get("student_id"));
  const pickStudentId = Number.isSafeInteger(requestedStudentId) && requestedStudentId > 0
    ? requestedStudentId
    : null;

  const queryKey = ["deadline-templates"];
  const q = useQuery({
    queryKey,
    queryFn: async () =>
      (await request<S["DeadlineTemplateList"]>("listDeadlineTemplates")).data,
  });
  const pickStudent = useQuery({
    queryKey: ["student", pickStudentId],
    queryFn: async () => (
      await request<Profile>("getStudentProfile", { path: { student_id: pickStudentId! } })
    ).data,
    enabled: pickStudentId !== null,
  });
  const pickStudentName = pickStudent.data
    ? pickStudent.data.real_name || pickStudent.data.username || `学生 #${pickStudentId}`
    : `学生 #${pickStudentId ?? ""}`;

  const remove = useMutation({
    mutationFn: async (id: number) => {
      await request("deleteDeadlineTemplate", { path: { template_id: id } });
    },
    onSuccess: () => {
      toast("节点模板已停用");
      qc.invalidateQueries({ queryKey });
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  const canEdit = (t: Template) => me?.role_code === "admin" || me?.id === t.creator_id;
  const canApply = me?.role_code === "admin" || me?.role_code === "team_leader";
  const applyAction = (t: Template) => {
    if (!canApply) return null;
    if (pickStudentId) {
      return (
        <Button size="sm" kind="accent" onClick={() => setSingleApplying(t)}>
          套用到该学生
        </Button>
      );
    }
    return <Button size="sm" onClick={() => setApplying(t)}>套用</Button>;
  };

  return (
    <div className={p.page}>
      <PageHead
        title="节点模板"
        sub={pickStudentId
          ? `正在为 ${pickStudentName} 选择节点模板；套用后自动返回学业节点。`
          : "把入学、签证、选课等节点整理成模板，手工建或让 AI 从文档抽取，再套给一个或多个学生。"}
        actions={
          <div className={css.actions}>
            {pickStudentId && (
              <Button onClick={() => nav(`/employee/students/${pickStudentId}#deadlines`)}>
                返回学生节点
              </Button>
            )}
            <Button onClick={() => setEditor({ template: null, seed: [] })}>新建模板</Button>
            <Button kind={pickStudentId ? "ghost" : "accent"} onClick={() => setExtracting(true)}>
              文档抽取
            </Button>
          </div>
        }
      />

      <DataTable<Template>
        rows={q.data?.items}
        loading={q.isPending}
        fetching={q.isFetching}
        error={q.error}
        rowKey={(t) => t.id}
        empty="还没有节点模板"
        emptyHint="先手工新建一个，或上传学校日程文档让 AI 抽取节点。"
        mobileCard={(t) => (
          <div className={css.item}>
            <div className={css.main}>
              <div className={css.titleRow}>
                <b>{t.name}</b>
                <Chip>{t.items.length} 个节点</Chip>
              </div>
              {t.description && <small>{t.description}</small>}
              <small>{t.school || "通用"} {t.country ? `· ${t.country}` : ""}</small>
              <div className={css.actions}>
                {applyAction(t)}
                {canEdit(t) && <Button size="sm" onClick={() => setEditor({ template: t, seed: [] })}>编辑</Button>}
                {canEdit(t) && (
                  <Button size="sm" kind="danger" disabled={remove.isPending}
                    onClick={() => setStopping(t)}>
                    停用
                  </Button>
                )}
              </div>
            </div>
          </div>
        )}
        columns={[
          {
            key: "name",
            title: "模板",
            width: "minmax(0, 1.6fr)",
            render: (t) => (
              <span className={p.stack} style={{ gap: 0 }}>
                <span className={`${p.strong} ${p.clip}`}>{t.name}</span>
                <span className={`${p.small} ${p.clip}`}>{t.description || "—"}</span>
              </span>
            ),
          },
          {
            key: "scope",
            title: "适用院校 / 国家",
            width: "minmax(0, 1.1fr)",
            render: (t) => (
              <span className={p.stack} style={{ gap: 0 }}>
                <span className={p.clip}>{t.school || "通用"}</span>
                <span className={`${p.small} ${p.clip}`}>{t.country || "未指定"}</span>
              </span>
            ),
          },
          { key: "count", title: "节点", width: "5rem", render: (t) => `${t.items.length} 个` },
          {
            key: "creator",
            title: "创建人",
            width: "6rem",
            hideBelow: "md",
            render: (t) => `#${t.creator_id}`,
          },
          {
            key: "actions",
            title: "操作",
            width: pickStudentId ? "15rem" : "13rem",
            render: (t) => (
              <span className={css.actions}>
                {applyAction(t)}
                {canEdit(t) && <Button size="sm" onClick={() => setEditor({ template: t, seed: [] })}>编辑</Button>}
                {canEdit(t) && (
                  <Button size="sm" kind="danger" disabled={remove.isPending}
                    onClick={() => setStopping(t)}>
                    停用
                  </Button>
                )}
              </span>
            ),
          },
        ]}
      />

      <Card>
        <p className={css.note}>
          套用是复制快照：套用时选择一个基准日期，每个节点按“基准日 + 相对天数”生成学生个人节点。
          同一学生已有同名个人节点时自动跳过；之后修改模板不会影响已套用的节点。
        </p>
      </Card>

      {editor && (
        <TemplateEditor
          template={editor.template}
          seed={editor.seed}
          onClose={() => setEditor(null)}
          onSaved={() => {
            qc.invalidateQueries({ queryKey });
            setEditor(null);
          }}
        />
      )}
      {extracting && (
        <ExtractDrawer
          onClose={() => setExtracting(false)}
          onExtracted={(items) => {
            setExtracting(false);
            setEditor({ template: null, seed: items });
          }}
        />
      )}
      {applying && <ApplyDrawer template={applying} onClose={() => setApplying(null)} />}
      {singleApplying && pickStudentId && (
        <SingleApplyDialog
          template={singleApplying}
          studentId={pickStudentId}
          onClose={() => setSingleApplying(null)}
          onApplied={() => {
            qc.invalidateQueries({ queryKey: ["student", pickStudentId, "deadlines"] });
            nav(`/employee/students/${pickStudentId}#deadlines`);
          }}
        />
      )}
      {stopping && (
        <ConfirmDialog
          open
          title="停用节点模板"
          confirmText="确认停用"
          onClose={() => setStopping(null)}
          onConfirm={() => {
            remove.mutate(stopping.id);
            setStopping(null);
          }}
        >
          <div className={p.note}>
            <b>停用「{stopping.name}」？</b>
            <br />
            停用后不能再套用；已套用到学生身上的节点不受影响。
          </div>
        </ConfirmDialog>
      )}
    </div>
  );
}

function TemplateEditor({ template, seed, onClose, onSaved }: {
  template: Template | null;
  seed: ItemInput[];
  onClose: () => void;
  onSaved: () => void;
}) {
  const [name, setName] = useState(template?.name ?? "");
  const [description, setDescription] = useState(template?.description ?? "");
  const [school, setSchool] = useState(template?.school ?? "");
  const [country, setCountry] = useState(template?.country ?? "");
  const [items, setItems] = useState<DraftItem[]>(() =>
    template
      ? template.items.map(toDraft)
      : seed.length
        ? seed.map(toDraft)
        : [emptyDraft()],
  );
  const [tried, setTried] = useState(false);

  const nameError = !name.trim() ? "请填写模板名称" : null;
  const itemsError = items.length === 0
    ? "至少保留一个节点"
    : items.some((item) => !item.title.trim())
      ? "每个节点都要填写名称"
      : items.some((item) => !Number.isFinite(Number(item.offset_days)))
        ? "相对天数必须是整数"
        : null;

  const update = (key: string, patch: Partial<DraftItem>) => {
    setItems((rows) => rows.map((row) => (row.key === key ? { ...row, ...patch } : row)));
  };

  const move = (index: number, delta: number) => {
    setItems((rows) => {
      const target = index + delta;
      if (target < 0 || target >= rows.length) return rows;
      const copy = [...rows];
      [copy[index], copy[target]] = [copy[target], copy[index]];
      return copy;
    });
  };

  const parseDays = (value: string) => value
    .split(/[,，\s]+/)
    .map((item) => Number(item))
    .filter((item) => Number.isInteger(item) && item > 0 && item <= 365);

  const m = useMutation({
    mutationFn: async () => {
      const payload = {
        name: name.trim(),
        description: description.trim() || null,
        school: school.trim() || null,
        country: country.trim() || null,
        items: items.map((item) => ({
          title: item.title.trim(),
          deadline_type: item.deadline_type,
          description: item.description.trim() || null,
          offset_days: Number(item.offset_days),
          reminder_enabled: item.reminder_enabled,
          reminder_days: parseDays(item.reminder_days),
        })),
      };
      if (template) {
        return (await request<Template>("updateDeadlineTemplate", {
          path: { template_id: template.id },
          data: payload,
        })).data;
      }
      return (await request<Template>("createDeadlineTemplate", { data: payload })).data;
    },
    onSuccess: () => {
      toast(template ? "节点模板已更新" : "节点模板已保存");
      onSaved();
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  const submit = () => {
    setTried(true);
    if (!nameError && !itemsError) m.mutate();
  };

  return (
    <Drawer
      open
      wide
      onClose={() => !m.isPending && onClose()}
      title={template ? "编辑节点模板" : "新建节点模板"}
      sub="节点按相对天数保存；套用时选择基准日期，再生成学生个人节点。"
      footer={
        <>
          <Button onClick={onClose} disabled={m.isPending}>取消</Button>
          <Button kind="accent" disabled={m.isPending} onClick={submit}>
            {m.isPending ? "保存中…" : "保存模板"}
          </Button>
        </>
      }
    >
      <div className={css.form}>
        <Field label="模板名称">
          <input className={inputCls} maxLength={200} value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
        {tried && nameError && <small className={css.error}>{nameError}</small>}
        <Field label="说明" hint="可写适用对象或使用注意事项">
          <textarea className={inputCls} rows={2} maxLength={1000} value={description}
            onChange={(e) => setDescription(e.target.value)} />
        </Field>
        <div className={css.itemGrid}>
          <Field label="适用院校">
            <input className={inputCls} maxLength={128} value={school} onChange={(e) => setSchool(e.target.value)} />
          </Field>
          <Field label="适用国家">
            <input className={inputCls} maxLength={64} value={country} onChange={(e) => setCountry(e.target.value)} />
          </Field>
        </div>

        <div>
          <div className={css.itemHead}>
            <b>节点条目（{items.length}）</b>
            <Button size="sm" onClick={() => setItems((rows) => [...rows, emptyDraft()])}>添加节点</Button>
          </div>
          <div className={css.itemList}>
            {items.map((item, index) => (
              <div key={item.key} className={css.itemCard}>
                <div className={css.itemHead}>
                  <b>{index + 1}. {item.title || "未命名节点"}</b>
                  <Button size="sm" onClick={() => move(index, -1)} disabled={index === 0}>上移</Button>
                  <Button size="sm" onClick={() => move(index, 1)} disabled={index === items.length - 1}>下移</Button>
                  <Button size="sm" kind="danger" disabled={items.length === 1}
                    onClick={() => setItems((rows) => rows.filter((row) => row.key !== item.key))}>删除</Button>
                </div>
                <div className={css.itemGrid}>
                  <Field label="节点名称">
                    <input className={inputCls} maxLength={255} value={item.title}
                      onChange={(e) => update(item.key, { title: e.target.value })} />
                  </Field>
                  <Field label="类型">
                    <Select value={item.deadline_type}
                      onChange={(e) => update(item.key, { deadline_type: e.target.value as DeadlineType })}>
                      {(Object.keys(DEADLINE_TYPE) as DeadlineType[]).map((type) => (
                        <option key={type} value={type}>{DEADLINE_TYPE[type]}</option>
                      ))}
                    </Select>
                  </Field>
                </div>
                <div className={css.itemGrid}>
                  <Field label="相对基准日" hint="0 = 基准日；-30 = 基准日前 30 天">
                    <input className={inputCls} type="number" min={-3650} max={3650} step={1}
                      value={item.offset_days}
                      onChange={(e) => update(item.key, { offset_days: e.target.value })} />
                  </Field>
                  <Field label="提前提醒天数" hint="用逗号分隔，如 7,3,1">
                    <input className={inputCls} value={item.reminder_days}
                      onChange={(e) => update(item.key, { reminder_days: e.target.value })} />
                  </Field>
                </div>
                <Field label="说明">
                  <textarea className={inputCls} rows={2} maxLength={1000} value={item.description}
                    onChange={(e) => update(item.key, { description: e.target.value })} />
                </Field>
                <label className={css.check}>
                  <input type="checkbox" checked={item.reminder_enabled}
                    onChange={(e) => update(item.key, { reminder_enabled: e.target.checked })} />
                  到期前提醒学生
                </label>
              </div>
            ))}
          </div>
          {tried && itemsError && <small className={css.error}>{itemsError}</small>}
        </div>
      </div>
    </Drawer>
  );
}

function ExtractDrawer({ onClose, onExtracted }: {
  onClose: () => void;
  onExtracted: (items: ItemInput[]) => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);

  const m = useMutation({
    mutationFn: async () => {
      if (!file) throw new Error("请先选择文档");
      const form = new FormData();
      form.append("file", file);
      return (await request<S["DeadlineTemplateExtractResult"]>("extractDeadlineTemplate", {
        data: form,
      })).data;
    },
    onSuccess: (data) => {
      toast(`已抽取 ${data.items.length} 个节点，请检查后保存`);
      onExtracted(data.items);
    },
    onError: (e) => {
      const message = errMsg(e, "抽取失败，可改用新建模板手工填写");
      setError(message);
      toast(message, "err");
    },
  });

  const pick = (chosen: File | null) => {
    setError(null);
    if (!chosen) {
      setFile(null);
      return;
    }
    if (!/\.(pdf|docx|xlsx)$/i.test(chosen.name)) {
      setFile(null);
      setError("只支持 PDF / Word / Excel");
      return;
    }
    if (chosen.size > FILE_LIMIT) {
      setFile(null);
      setError("文件超过 10MB");
      return;
    }
    setFile(chosen);
  };

  return (
    <Modal
      open
      onClose={() => !m.isPending && onClose()}
      title="从文档抽取节点清单"
      footer={
        <>
          <Button onClick={onClose} disabled={m.isPending}>取消</Button>
          <Button kind="accent" disabled={!file || m.isPending} onClick={() => m.mutate()}>
            {m.isPending ? "抽取中…" : "开始抽取"}
          </Button>
        </>
      }
    >
      <div className={css.form}>
        <Field label="学校日程 / 入学节点文档" hint="支持 PDF / Word / Excel，单个文件不超过 10MB。">
          <FilePicker file={file} onFile={pick} accept={FILE_ACCEPT} />
        </Field>
        <p className={css.note}>
          抽取结果只用于预览，不会自动保存。AI 不可用或抽不出结果时，可以直接手工新建模板。
          <a className={p.link} href="/examples/deadline-template-sample.docx" download>
            下载示例文档
          </a>
        </p>
        {error && <small className={css.error}>{error}</small>}
      </div>
    </Modal>
  );
}

function SingleApplyDialog({ template, studentId, onClose, onApplied }: {
  template: Template;
  studentId: number;
  onClose: () => void;
  onApplied: () => void;
}) {
  const [baseDate, setBaseDate] = useState(dayjs().format("YYYY-MM-DD"));
  const m = useMutation({
    mutationFn: async () =>
      (await request<ApplyResult>("applyDeadlineTemplate", {
        path: { template_id: template.id },
        data: { student_ids: [studentId], base_date: baseDate },
      })).data,
    onSuccess: (data) => {
      const row = data.students.find((item) => item.student_id === studentId);
      if (row?.error) {
        toast(row.error, "err");
        return;
      }
      toast(`已套用节点模板：新增 ${data.inserted_total} 个，跳过 ${data.skipped_total} 个`);
      onApplied();
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  return (
    <Modal
      open
      onClose={() => !m.isPending && onClose()}
      title={`套用节点模板：${template.name}`}
      footer={
        <>
          <Button onClick={onClose} disabled={m.isPending}>取消</Button>
          <Button kind="accent" disabled={!baseDate || m.isPending} onClick={() => m.mutate()}>
            {m.isPending ? "套用中…" : "套用到该学生"}
          </Button>
        </>
      }
    >
      <div className={css.form}>
        <Field label="基准日期" hint="节点截止时间按基准日 23:59 加上相对天数生成。">
          <input className={inputCls} type="date" value={baseDate} onChange={(e) => setBaseDate(e.target.value)} />
        </Field>
        <div className={css.result}>
          {template.items.map((item) => (
            <div key={item.id} className={css.resultRow}>
              <span>{item.title}</span>
              <span>{offsetLabel(item.offset_days)}</span>
            </div>
          ))}
        </div>
      </div>
    </Modal>
  );
}

function ApplyDrawer({ template, onClose }: { template: Template; onClose: () => void }) {
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [teacher, setTeacher] = useState("");
  const [search, setSearch] = useState("");
  const [baseDate, setBaseDate] = useState(dayjs().format("YYYY-MM-DD"));
  const [result, setResult] = useState<ApplyResult | null>(null);

  const q = useQuery({
    queryKey: ["students", "deadline-template-picker"],
    queryFn: async () =>
      (await request<Page<RosterItem>>("listStudents", { params: { page: 1, page_size: 200 } })).data,
  });

  const students = q.data?.items ?? [];
  const nameOf = useMemo(() => {
    const map = new Map<number, string>();
    for (const student of students) {
      map.set(student.id, student.real_name || student.username || `学生 #${student.id}`);
    }
    return map;
  }, [students]);

  const teachers = useMemo(
    () => Array.from(new Set(
      students.map((s) => s.class_teacher_name).filter((name): name is string => !!name),
    )).sort(),
    [students],
  );

  const visible = students.filter((student) => {
    if (teacher && student.class_teacher_name !== teacher) return false;
    const text = search.trim().toLowerCase();
    if (!text) return true;
    return [student.real_name, student.username, student.student_no, student.class_teacher_name]
      .some((value) => (value || "").toLowerCase().includes(text));
  });

  const toggle = (id: number) => {
    setSelected((current) => {
      const copy = new Set(current);
      if (copy.has(id)) copy.delete(id);
      else copy.add(id);
      return copy;
    });
  };

  const toggleAllVisible = () => {
    setSelected((current) => {
      const copy = new Set(current);
      const allSelected = visible.length > 0 && visible.every((student) => copy.has(student.id));
      for (const student of visible) {
        if (allSelected) copy.delete(student.id);
        else copy.add(student.id);
      }
      return copy;
    });
  };

  const m = useMutation({
    mutationFn: async () =>
      (await request<ApplyResult>("applyDeadlineTemplate", {
        path: { template_id: template.id },
        data: { student_ids: Array.from(selected), base_date: baseDate },
      })).data,
    onSuccess: (data) => {
      setResult(data);
      if (data.students.some((row) => row.error)) toast("部分学生套用失败，请查看结果", "err");
      else toast(`已套用：新增 ${data.inserted_total} 个，跳过 ${data.skipped_total} 个`);
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  return (
    <Drawer
      open
      wide
      onClose={() => !m.isPending && onClose()}
      title={`套用节点模板：${template.name}`}
      sub={`${template.items.length} 个节点将按基准日期生成学生个人节点，同名节点跳过。`}
      footer={
        <>
          <Button onClick={onClose} disabled={m.isPending}>关闭</Button>
          <Button kind="accent" disabled={selected.size === 0 || !baseDate || m.isPending} onClick={() => m.mutate()}>
            {m.isPending ? "套用中…" : `套用给 ${selected.size} 名学生`}
          </Button>
        </>
      }
    >
      <div className={css.filterRow}>
        <Field label="基准日期">
          <input className={inputCls} type="date" value={baseDate} onChange={(e) => setBaseDate(e.target.value)} />
        </Field>
        <Field label="班主任筛选">
          <Select value={teacher} onChange={(e) => setTeacher(e.target.value)}>
            <option value="">全部班主任</option>
            {teachers.map((name) => <option key={name} value={name}>{name}</option>)}
          </Select>
        </Field>
        <Field label="搜索学生">
          <input className={inputCls} value={search} placeholder="姓名 / 学号" onChange={(e) => setSearch(e.target.value)} />
        </Field>
        <Button size="sm" onClick={toggleAllVisible} disabled={visible.length === 0}>
          全选当前
        </Button>
      </div>

      {q.isPending && <p className={css.note}>正在读取学生…</p>}
      {q.isError && <p className={css.error}>{errMsg(q.error, "学生列表暂时取不到")}</p>}
      {q.data && visible.length === 0 && <p className={css.note}>当前筛选条件下没有学生。</p>}
      {q.data && visible.length > 0 && (
        <div className={css.studentList}>
          {visible.map((student) => (
            <label key={student.id} className={css.student}>
              <input type="checkbox" checked={selected.has(student.id)}
                onChange={() => toggle(student.id)} />
              <span>
                {student.real_name || student.username || `学生 #${student.id}`}
                <small>
                  {student.student_no || "未填学号"} · 班主任 {student.class_teacher_name || "未分配"}
                </small>
              </span>
            </label>
          ))}
        </div>
      )}

      {result && (
        <div className={css.result}>
          <div className={css.totals}>
            新增 {result.inserted_total} 个，跳过 {result.skipped_total} 个（{result.students.length} 名学生）
          </div>
          {result.students.map((row) => (
            <div key={row.student_id} className={css.resultRow} data-error={row.error ? "" : undefined}>
              <span>{nameOf.get(row.student_id) ?? `学生 #${row.student_id}`}</span>
              <span>{row.error || `新增 ${row.inserted ?? 0} / 跳过 ${row.skipped ?? 0}`}</span>
            </div>
          ))}
        </div>
      )}
    </Drawer>
  );
}
