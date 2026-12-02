import * as Dialog from "@radix-ui/react-dialog";
import * as SelectPrimitive from "@radix-ui/react-select";
import {
  Children,
  Fragment,
  isValidElement,
  useEffect,
  useRef,
  useState,
  type ButtonHTMLAttributes,
  type CSSProperties,
  type InputHTMLAttributes,
  type ReactNode,
} from "react";
import { BoardState, Skeleton } from "./state";
import css from "./kit.module.css";

/* ---------------- 错误信息 ---------------- */

/** 从 axios 错误里取后端 Error.message。 */
export function errMsg(e: unknown, fallback = "操作失败，请稍后再试") {
  const r = (e as { response?: { status?: number; data?: { message?: string } } } | null)?.response;
  if (r?.status === 403) return r.data?.message || "没有权限执行这个操作";
  return r?.data?.message || fallback;
}

export function errCode(e: unknown) {
  return (e as { response?: { data?: { code?: string } } } | null)?.response?.data?.code;
}

/* ---------------- 轻提示 ---------------- */

type ToastItem = { id: number; text: string; tone: "ok" | "err" };
let push: ((t: ToastItem) => void) | null = null;
let seq = 0;

export function toast(text: string, tone: "ok" | "err" = "ok") {
  push?.({ id: ++seq, text, tone });
}

export function Toaster() {
  const [items, setItems] = useState<ToastItem[]>([]);
  useEffect(() => {
    push = (t) => {
      setItems((xs) => [...xs, t]);
      setTimeout(() => setItems((xs) => xs.filter((x) => x.id !== t.id)), 2800);
    };
    return () => {
      push = null;
    };
  }, []);
  return (
    <div className={css.toaster} role="status" aria-live="polite">
      {items.map((t) => (
        <div key={t.id} className={css.toast} data-tone={t.tone}>{t.text}</div>
      ))}
    </div>
  );
}

/* ---------------- 页面结构 ---------------- */

export function PageHead({ title, sub, actions }: { title: string; sub?: ReactNode; actions?: ReactNode }) {
  return (
    <header className={css.head}>
      <div>
        <h1>{title}</h1>
        {sub && <p>{sub}</p>}
      </div>
      {actions && <div className={css.actions}>{actions}</div>}
    </header>
  );
}

export function Card({ title, extra, children, className }: { title?: ReactNode; extra?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`${css.card} ${className ?? ""}`}>
      {(title || extra) && (
        <header className={css.cardHead}>
          {title && <h2>{title}</h2>}
          {extra}
        </header>
      )}
      {children}
    </section>
  );
}

export function Toolbar({ children }: { children: ReactNode }) {
  return <div className={css.toolbar}>{children}</div>;
}

/** 分段筛选（状态 Tab）。 */
export function Segmented<T extends string>({ value, options, onChange }: {
  value: T;
  options: { value: T; label: string; count?: number }[];
  onChange: (v: T) => void;
}) {
  return (
    <div className={css.seg} role="tablist">
      {options.map((o) => (
        <button key={o.value} role="tab" aria-selected={o.value === value} onClick={() => onChange(o.value)}>
          {o.label}
          {o.count != null && <span>{o.count}</span>}
        </button>
      ))}
    </div>
  );
}

export function Search({ value, onChange, placeholder = "搜索" }: { value: string; onChange: (v: string) => void; placeholder?: string }) {
  const [v, setV] = useState(value);
  useEffect(() => setV(value), [value]);
  useEffect(() => {
    const t = setTimeout(() => v !== value && onChange(v), 350);
    return () => clearTimeout(t);
  }, [v, value, onChange]);
  return <input className={css.search} type="search" value={v} placeholder={placeholder} onChange={(e) => setV(e.target.value)} />;
}

/* ---------------- 按钮与状态标签 ---------------- */

type BtnProps = ButtonHTMLAttributes<HTMLButtonElement> & { kind?: "primary" | "accent" | "ghost" | "danger" | "link"; size?: "sm" | "md" };
export function Button({ kind = "ghost", size = "md", className, ...rest }: BtnProps) {
  return <button className={`${css.btn} ${className ?? ""}`} data-kind={kind} data-size={size} {...rest} />;
}

type CheckboxProps = Omit<InputHTMLAttributes<HTMLInputElement>, "type">;
export function Checkbox({ className, ...rest }: CheckboxProps) {
  return <input type="checkbox" className={`${css.checkbox} ${className ?? ""}`} {...rest} />;
}

const EMPTY_OPTION = "__lighthouse_empty_option__";
type OptionProps = { value?: string | number; disabled?: boolean; children?: ReactNode };
type SelectOption = { value: string; label: ReactNode; disabled?: boolean };

function collectOptions(children: ReactNode, options: SelectOption[]) {
  Children.forEach(children, (child) => {
    if (!isValidElement<OptionProps>(child)) return;
    if (child.type === Fragment) {
      collectOptions(child.props.children, options);
      return;
    }
    if (child.type !== "option") return;
    const value = String(child.props.value ?? (typeof child.props.children === "string" ? child.props.children : ""));
    options.push({ value, label: child.props.children, disabled: child.props.disabled });
  });
}

export function Select({ value, defaultValue, onChange, children, className, style, size = "md", ...rest }: {
  value?: string | number;
  defaultValue?: string | number;
  onChange?: (event: { target: { value: string } }) => void;
  children: ReactNode;
  className?: string;
  style?: CSSProperties;
  size?: "sm" | "md";
  disabled?: boolean;
  id?: string;
  name?: string;
  required?: boolean;
  "aria-label"?: string;
  "aria-invalid"?: boolean;
  "aria-describedby"?: string;
}) {
  const options: SelectOption[] = [];
  collectOptions(children, options);
  const toPrimitive = (v?: string | number) => {
    if (v === undefined) return undefined;
    const text = String(v);
    return text === "" ? EMPTY_OPTION : text;
  };
  const fromPrimitive = (v: string) => v === EMPTY_OPTION ? "" : v;

  return (
    <SelectPrimitive.Root
      value={toPrimitive(value)}
      defaultValue={toPrimitive(defaultValue)}
      onValueChange={(v) => onChange?.({ target: { value: fromPrimitive(v) } })}
      disabled={rest.disabled}
      name={rest.name}
      required={rest.required}
    >
      <SelectPrimitive.Trigger
        className={`${css.selectTrigger} ${className ?? ""}`}
        data-size={size}
        style={style}
        id={rest.id}
        aria-label={rest["aria-label"]}
        aria-invalid={rest["aria-invalid"]}
        aria-describedby={rest["aria-describedby"]}
      >
        <SelectPrimitive.Value placeholder="请选择" />
        <SelectPrimitive.Icon className={css.selectChevron} aria-hidden>⌄</SelectPrimitive.Icon>
      </SelectPrimitive.Trigger>
      <SelectPrimitive.Portal>
        <SelectPrimitive.Content className={css.selectContent} position="popper" sideOffset={6} collisionPadding={8}>
          <SelectPrimitive.Viewport className={css.selectViewport}>
            {options.map((o) => (
              <SelectPrimitive.Item key={o.value} value={toPrimitive(o.value)!} disabled={o.disabled} className={css.selectItem}>
                <SelectPrimitive.ItemText>{o.label}</SelectPrimitive.ItemText>
                <SelectPrimitive.ItemIndicator className={css.selectCheck}>✓</SelectPrimitive.ItemIndicator>
              </SelectPrimitive.Item>
            ))}
          </SelectPrimitive.Viewport>
        </SelectPrimitive.Content>
      </SelectPrimitive.Portal>
    </SelectPrimitive.Root>
  );
}

export function FilePicker({ file, onFile, accept, disabled, buttonText = "选择文件", emptyText = "未选择文件" }: {
  file: File | null;
  onFile: (file: File | null) => void;
  accept?: string;
  disabled?: boolean;
  buttonText?: string;
  emptyText?: string;
}) {
  const input = useRef<HTMLInputElement>(null);
  return (
    <span className={css.filePicker}>
      <input
        ref={input}
        className={css.filePickerInput}
        type="file"
        accept={accept}
        disabled={disabled}
        onChange={(e) => {
          const chosen = e.target.files?.[0] ?? null;
          e.target.value = "";
          onFile(chosen);
        }}
      />
      <Button
        type="button"
        kind="accent"
        disabled={disabled}
        onClick={(e) => {
          e.preventDefault();
          e.stopPropagation();
          input.current?.click();
        }}
      >
        {file ? "重新选择" : buttonText}
      </Button>
      <span className={css.filePickerName} data-empty={!file || undefined}>{file?.name ?? emptyText}</span>
    </span>
  );
}

export type Tone = "neutral" | "navy" | "orange" | "red" | "green" | "muted";
export function Chip({ tone = "neutral", children }: { tone?: Tone; children: ReactNode }) {
  return <span className={css.chip} data-tone={tone}>{children}</span>;
}

/* ---------------- 表格 ---------------- */

/**
 * 后端列表接口已支持 sort 参数（见 docs/04-api-contract.yaml 各列表接口）。
 * 表头点击后按「字段升序 → 字段降序 → 取消」循环，由后端排序。
 */
export const SERVER_SORT = true;

export type Column<T> = {
  key: string;
  title: ReactNode;
  render: (row: T) => ReactNode;
  width?: string;
  align?: "left" | "right" | "center";
  hideBelow?: "sm" | "md";
  /** 后端可排序的字段名（白名单内）。 */
  sortKey?: string;
};

const PAGE_SIZES = [10, 20, 50, 100];

/** 分页与排序状态。每页条数按表记在本地，下次打开沿用。 */
export function usePaging(table: string, defaultSize = 20) {
  const storeKey = `lh.ps.${table}`;
  const [page, setPage] = useState(1);
  const [pageSize, setSize] = useState(() => {
    const v = Number(localStorage.getItem(storeKey));
    return PAGE_SIZES.includes(v) ? v : defaultSize;
  });
  const [sort, setSortState] = useState<string | undefined>(undefined);
  const setPageSize = (n: number) => {
    localStorage.setItem(storeKey, String(n));
    setSize(n);
    setPage(1);
  };
  const setSort = (v: string | undefined) => {
    setSortState(v);
    setPage(1);
  };
  /** 筛选条件变化时回到第一页。 */
  const reset = () => setPage(1);
  /** 传给接口的分页/排序参数。 */
  const params = { page, page_size: pageSize, ...(SERVER_SORT && sort ? { sort } : {}) };
  return { page, setPage, pageSize, setPageSize, sort, setSort, reset, params };
}
export type Paging = ReturnType<typeof usePaging>;

function useMediaQuery(query: string) {
  const [matches, setMatches] = useState(() => window.matchMedia(query).matches);
  useEffect(() => {
    const mq = window.matchMedia(query);
    const onChange = () => setMatches(mq.matches);
    onChange();
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, [query]);
  return matches;
}

export function DataTable<T>({ rows, columns, rowKey, onRowClick, loading, fetching, error, empty = "暂无数据", emptyHint, sort, onSort, mobileCard }: {
  rows?: T[];
  columns: Column<T>[];
  rowKey: (r: T) => string | number;
  onRowClick?: (r: T) => void;
  loading?: boolean;
  /** 翻页/刷新时旧数据仍在，顶部显示进度条。 */
  fetching?: boolean;
  error?: unknown;
  empty?: string;
  emptyHint?: string;
  sort?: string;
  onSort?: (v: string | undefined) => void;
  /** 窄屏（≤640px）下改为卡片列表，桌面表格保持不变。 */
  mobileCard?: (row: T) => ReactNode;
}) {
  const narrow = useMediaQuery("(max-width: 640px)");
  const compact = !!mobileCard && narrow;
  const tpl = (skip: ("sm" | "md")[]) =>
    columns.filter((c) => !c.hideBelow || !skip.includes(c.hideBelow)).map((c) => c.width ?? "minmax(0, 1fr)").join(" ");
  const vars = { "--cols": tpl([]), "--cols-md": tpl(["md"]), "--cols-sm": tpl(["md", "sm"]) } as CSSProperties;

  // 点击同一列：倒序 → 正序 → 取消
  const cycle = (k: string) => {
    if (!onSort) return;
    if (sort === `-${k}`) onSort(k);
    else if (sort === k) onSort(undefined);
    else onSort(`-${k}`);
  };
  const dir = (k: string) => (sort === `-${k}` ? "desc" : sort === k ? "asc" : undefined);

  return (
    <div className={css.table} role={compact ? "list" : "table"} style={vars} aria-busy={loading || fetching || undefined}>
      {fetching && !loading && <span className={css.progress} aria-hidden />}
      {!compact && (
        <div className={css.tr + " " + css.th} role="row">
          {columns.map((c) => {
            const sortable = SERVER_SORT && !!c.sortKey && !!onSort;
            const d = c.sortKey ? dir(c.sortKey) : undefined;
            return (
              <span
                key={c.key}
                role="columnheader"
                data-align={c.align}
                data-hide={c.hideBelow}
                aria-sort={d === "desc" ? "descending" : d === "asc" ? "ascending" : undefined}
              >
                {sortable ? (
                  <button className={css.sortBtn} data-dir={d} onClick={() => cycle(c.sortKey!)}>
                    {c.title}
                    <i aria-hidden>{d === "asc" ? "↑" : d === "desc" ? "↓" : "↕"}</i>
                  </button>
                ) : c.title}
              </span>
            );
          })}
        </div>
      )}
      {loading && [0, 1, 2, 3, 4].map((i) => <div key={i} className={css.tr}><Skeleton h={18} /></div>)}
      {!loading && !!error && <div className={css.pad}><BoardState code="加载失败" title={errMsg(error, "数据暂时取不到")} hint="请稍后刷新重试。" /></div>}
      {!loading && !error && rows?.length === 0 && <div className={css.pad}><BoardState code="暂无" title={empty} hint={emptyHint} /></div>}
      {!loading && !error && rows?.map((r, i) =>
        compact ? (
          <div
            key={rowKey(r)}
            role="listitem"
            className={css.mcard}
            data-click={onRowClick ? "" : undefined}
            data-dim={fetching || undefined}
            tabIndex={onRowClick ? 0 : undefined}
            onClick={onRowClick ? () => onRowClick(r) : undefined}
            onKeyDown={onRowClick ? (e) => e.key === "Enter" && onRowClick(r) : undefined}
          >
            {mobileCard(r)}
          </div>
        ) : (
          <div
            key={rowKey(r)}
            role="row"
            className={css.tr}
            data-alt={i % 2 ? "" : undefined}
            data-click={onRowClick ? "" : undefined}
            data-dim={fetching || undefined}
            tabIndex={onRowClick ? 0 : undefined}
            onClick={onRowClick ? () => onRowClick(r) : undefined}
            onKeyDown={onRowClick ? (e) => e.key === "Enter" && onRowClick(r) : undefined}
          >
            {columns.map((c) => (
              <span key={c.key} role="cell" data-align={c.align} data-hide={c.hideBelow}>{c.render(r)}</span>
            ))}
          </div>
        ),
      )}
    </div>
  );
}

/** 页码序列：1 … 4 5 6 … 20 */
function pageList(page: number, pages: number): (number | "…")[] {
  if (pages <= 7) return Array.from({ length: pages }, (_, i) => i + 1);
  const out: (number | "…")[] = [1];
  const from = Math.max(2, page - 1);
  const to = Math.min(pages - 1, page + 1);
  if (from > 2) out.push("…");
  for (let i = from; i <= to; i++) out.push(i);
  if (to < pages - 1) out.push("…");
  out.push(pages);
  return out;
}

export function Pager({ paging, total, onRefresh, refreshing }: {
  paging: Paging;
  total: number;
  onRefresh?: () => void;
  refreshing?: boolean;
}) {
  const { page, pageSize, setPage, setPageSize } = paging;
  const pages = Math.max(1, Math.ceil(total / pageSize));
  const [jump, setJump] = useState("");
  // 筛选或数据变少后当前页可能超出范围，退回最后一页。
  useEffect(() => {
    if (page > pages) setPage(pages);
  }, [page, pages, setPage]);
  if (!total) return null;
  const from = (page - 1) * pageSize + 1;
  const to = Math.min(total, page * pageSize);
  const go = (n: number) => setPage(Math.min(pages, Math.max(1, n)));

  return (
    <div className={css.pager}>
      <span className={css.pagerInfo}>
        第 {from}–{to} 条，共 {total} 条
        {onRefresh && (
          <button className={css.refresh} onClick={onRefresh} disabled={refreshing} aria-label="刷新" title="刷新">
            <span data-spin={refreshing || undefined}>↻</span>
          </button>
        )}
      </span>
      <span className={css.pagerCtrl}>
        <label className={css.pageSize}>
          每页
          <Select size="sm" style={{ width: "auto" }} value={String(pageSize)} onChange={(e) => setPageSize(Number(e.target.value))}>
            {PAGE_SIZES.map((n) => <option key={n} value={n}>{n}</option>)}
          </Select>
          条
        </label>
        {pages > 1 && (
          <>
            <button className={css.pageBtn} disabled={page <= 1} onClick={() => go(page - 1)} aria-label="上一页">‹</button>
            {pageList(page, pages).map((n, i) =>
              n === "…" ? (
                <span key={`e${i}`} className={css.ellipsis}>…</span>
              ) : (
                <button key={n} className={css.pageBtn} aria-current={n === page ? "page" : undefined} onClick={() => go(n)}>{n}</button>
              ),
            )}
            <button className={css.pageBtn} disabled={page >= pages} onClick={() => go(page + 1)} aria-label="下一页">›</button>
            {pages > 7 && (
              <form
                className={css.jump}
                onSubmit={(e) => {
                  e.preventDefault();
                  if (jump) go(Number(jump));
                  setJump("");
                }}
              >
                跳至
                <input type="number" min={1} max={pages} value={jump} onChange={(e) => setJump(e.target.value)} aria-label="跳转页码" />
                页
              </form>
            )}
          </>
        )}
      </span>
    </div>
  );
}

/* ---------------- 抽屉与弹窗 ---------------- */

export function Drawer({ open, onClose, title, sub, children, footer, wide, side }: {
  open: boolean;
  onClose: () => void;
  title: ReactNode;
  sub?: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
  wide?: boolean;
  side?: "left";
}) {
  return (
    <Dialog.Root open={open} onOpenChange={(o) => !o && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className={css.overlay} />
        <Dialog.Content className={css.drawer} data-wide={wide || undefined} data-side={side || undefined} aria-describedby={undefined}>
          <header className={css.drawerHead}>
            <div>
              <Dialog.Title className={css.drawerTitle}>{title}</Dialog.Title>
              {sub && <div className={css.drawerSub}>{sub}</div>}
            </div>
            <Dialog.Close className={css.x} aria-label="关闭">×</Dialog.Close>
          </header>
          <div className={css.drawerBody}>{children}</div>
          {footer && <footer className={css.drawerFoot}>{footer}</footer>}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

export function Modal({ open, onClose, title, children, footer }: {
  open: boolean;
  onClose: () => void;
  title: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
}) {
  return (
    <Dialog.Root open={open} onOpenChange={(o) => !o && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className={css.overlay} />
        <Dialog.Content className={css.modal} aria-describedby={undefined}>
          <header className={css.drawerHead}>
            <Dialog.Title className={css.drawerTitle}>{title}</Dialog.Title>
            <Dialog.Close className={css.x} aria-label="关闭">×</Dialog.Close>
          </header>
          <div className={css.drawerBody}>{children}</div>
          {footer && <footer className={css.drawerFoot}>{footer}</footer>}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

export function ConfirmDialog({ open, title, children, onClose, onConfirm, confirmText = "确认", confirmKind = "danger", pending = false }: {
  open: boolean;
  title: ReactNode;
  children: ReactNode;
  onClose: () => void;
  onConfirm: () => void;
  confirmText?: string;
  confirmKind?: "primary" | "danger";
  pending?: boolean;
}) {
  return (
    <Modal
      open={open}
      onClose={() => !pending && onClose()}
      title={title}
      footer={
        <>
          <Button onClick={onClose} disabled={pending}>取消</Button>
          <Button kind={confirmKind} onClick={onConfirm} disabled={pending}>
            {pending ? "处理中…" : confirmText}
          </Button>
        </>
      }
    >
      {children}
    </Modal>
  );
}

/* ---------------- 表单 ---------------- */

export function Field({ label, hint, children, span }: { label: string; hint?: string; children: ReactNode; span?: 2 }) {
  return (
    <label className={css.field} data-span={span}>
      <span className={css.fieldLabel}>{label}</span>
      {children}
      {hint && <small className={css.fieldHint}>{hint}</small>}
    </label>
  );
}

export function FormGrid({ children }: { children: ReactNode }) {
  return <div className={css.formGrid}>{children}</div>;
}

/** 详情里的「标签 - 值」列表。 */
export function Facts({ items }: { items: { k: string; v: ReactNode; span?: 2 }[] }) {
  return (
    <dl className={css.facts}>
      {items.map((i) => (
        <div key={i.k} data-span={i.span}>
          <dt>{i.k}</dt>
          <dd>{i.v ?? "—"}</dd>
        </div>
      ))}
    </dl>
  );
}

export const inputCls = css.input;
export const fileInputCls = css.fileInput;
