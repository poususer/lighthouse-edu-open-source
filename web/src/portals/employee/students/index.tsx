import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { request } from "../../../shared/api-client";
import { STUDENT_STATUS } from "../../../shared/labels";
import type { Page, S } from "../../../shared/types";
import { Chip, DataTable, PageHead, Pager, usePaging } from "../../../shared/ui/kit";
import p from "../../../shared/ui/page.module.css";
import css from "./students.module.css";

type Row = S["StudentRosterItem"];

/** 员工门户的学生花名册；可见范围由后端按角色过滤。 */
export function Component() {
  const nav = useNavigate();
  const pg = usePaging("employee.students");
  const q = useQuery({
    queryKey: ["students", "roster", pg.params],
    placeholderData: keepPreviousData,
    queryFn: async () =>
      (await request<Page<Row>>("listStudents", { params: pg.params })).data,
  });

  return (
    <div className={p.page}>
      <PageHead
        title="我的学生"
        sub="班主任看自己名下的学生，主管看本部门，管理员看全部。点开学生可查看学籍、成绩、请假、反馈和心理摘要。"
      />

      <DataTable
        rows={q.data?.items}
        loading={q.isPending}
        fetching={q.isFetching}
        error={q.error}
        rowKey={(r) => r.id}
        onRowClick={(r) => nav(`/employee/students/${r.id}`)}
        empty="当前范围内还没有学生"
        emptyHint="管理员在用户管理里新建学生账号并填写学籍后，学生才会出现在这里。"
        mobileCard={(r) => (
          <div className={css.item}>
            <div className={css.itemMain}>
              <b>{r.real_name || r.username || `学生 #${r.id}`}</b>
              <small>{r.student_no || "未填学号"} · {r.school || "未填院校"}</small>
              <small>{r.grade || "未填年级"} · 班主任 {r.class_teacher_name || "未分配"}</small>
            </div>
            <Chip tone={STUDENT_STATUS[r.status].tone}>{STUDENT_STATUS[r.status].zh}</Chip>
          </div>
        )}
        columns={[
          {
            key: "name",
            title: "学生",
            width: "minmax(0, 1.3fr)",
            render: (r) => (
              <span className={p.stack} style={{ gap: 0 }}>
                <span className={`${p.strong} ${p.clip}`}>{r.real_name || r.username || `学生 #${r.id}`}</span>
                <span className={`${p.small} ${p.clip}`}>{r.student_no || "未填学号"}</span>
              </span>
            ),
          },
          {
            key: "school",
            title: "院校 / 专业",
            width: "minmax(0, 1.4fr)",
            render: (r) => (
              <span className={p.stack} style={{ gap: 0 }}>
                <span className={`${p.clip}`}>{r.school || "—"}</span>
                <span className={`${p.small} ${p.clip}`}>{r.major || "—"}</span>
              </span>
            ),
          },
          { key: "grade", title: "年级", width: "6rem", hideBelow: "sm", render: (r) => r.grade || "—" },
          { key: "teacher", title: "班主任", width: "7rem", hideBelow: "md", render: (r) => r.class_teacher_name || "—" },
          { key: "status", title: "学籍状态", width: "6rem", render: (r) => <Chip tone={STUDENT_STATUS[r.status].tone}>{STUDENT_STATUS[r.status].zh}</Chip> },
          { key: "enroll", title: "入学日期", width: "7rem", hideBelow: "md", render: (r) => r.enroll_date || "—" },
        ]}
      />
      {q.data && <Pager paging={pg} total={q.data.total} onRefresh={() => q.refetch()} refreshing={q.isFetching} />}
    </div>
  );
}
