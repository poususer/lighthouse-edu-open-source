import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, type ChangeEvent } from "react";
import { request } from "../../shared/api-client";
import { MATERIAL_STATUS } from "../../shared/labels";
import type { S } from "../../shared/types";
import { Button, Chip, errMsg, PageHead, toast } from "../../shared/ui/kit";
import { BoardState, Skeleton } from "../../shared/ui/state";
import css from "./materials.module.css";
import pg from "./pages.module.css";

type Material = S["StudentMaterial"];

async function downloadFile(material: Material) {
  const res = await request<Blob>("downloadMaterialFile", {
    path: { material_id: material.id },
    responseType: "blob",
  });
  const url = URL.createObjectURL(res.data);
  const a = document.createElement("a");
  a.href = url;
  a.download = material.file_name || material.name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

/** 学生端：顾问列出的材料清单，逐项上传并查看审核结果。 */
export function Component() {
  const q = useQuery({
    queryKey: ["student", "materials"],
    queryFn: async () => (await request<S["StudentMaterialList"]>("listMyMaterials")).data,
  });

  const items = q.data?.items ?? [];
  const todo = items.filter((m) => m.status === "pending" || m.status === "returned").length;

  return (
    <div className={pg.page}>
      <PageHead
        title="申请材料"
        sub={q.data
          ? (todo
            ? <>还有 <b className={pg.em}>{todo}</b> 项待上传或需补交，请按要求提交。</>
            : "材料都已提交，等待顾问审核。")
          : "顾问为你列出的材料清单，逐项上传即可。"}
      />

      {q.isPending && <Skeleton h={160} />}
      {q.isError && <BoardState code="加载失败" title={errMsg(q.error, "材料暂时取不到")} hint="请稍后刷新重试。" />}
      {q.data && items.length === 0 && (
        <BoardState code="暂无" title="还没有材料项" hint="顾问列好清单后会出现在这里。" />
      )}

      {items.length > 0 && (
        <ul className={css.list}>
          {items.map((m) => (
            <li key={m.id} className={css.item} data-status={m.status}>
              <div className={css.head}>
                <b>{m.name}</b>
                <Chip tone={MATERIAL_STATUS[m.status].tone}>{MATERIAL_STATUS[m.status].zh}</Chip>
              </div>
              {m.description && <p className={css.desc}>{m.description}</p>}
              {m.file_name && <small className={css.file}>已上传：{m.file_name}</small>}
              {m.review_comment && <p className={css.comment}>顾问备注：{m.review_comment}</p>}
              <div className={css.actions}>
                {(m.status === "pending" || m.status === "returned") && <UploadBox material={m} />}
                {m.file_name && <DownloadButton material={m} />}
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function UploadBox({ material }: { material: Material }) {
  const qc = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const m = useMutation({
    mutationFn: async (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return (await request<Material>("uploadMaterialFile", {
        path: { material_id: material.id }, data: form,
      })).data;
    },
    onSuccess: () => {
      toast("材料已上传");
      qc.invalidateQueries({ queryKey: ["student", "materials"] });
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  const pick = (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0] ?? null;
    e.target.value = "";
    if (file) m.mutate(file);
  };

  return (
    <>
      <input ref={input} type="file" hidden accept=".pdf,.docx,.xlsx,.jpg,.png" onChange={pick} />
      <Button
        size="sm"
        kind={material.status === "returned" ? "accent" : "primary"}
        disabled={m.isPending}
        onClick={() => input.current?.click()}
      >
        {m.isPending ? "上传中…" : material.status === "returned" ? "重新上传" : "上传"}
      </Button>
    </>
  );
}

function DownloadButton({ material }: { material: Material }) {
  const m = useMutation({
    mutationFn: () => downloadFile(material),
    onError: (e) => toast(errMsg(e, "下载失败，请稍后再试"), "err"),
  });
  return (
    <Button size="sm" onClick={() => m.mutate()} disabled={m.isPending}>
      {m.isPending ? "下载中…" : "下载"}
    </Button>
  );
}
