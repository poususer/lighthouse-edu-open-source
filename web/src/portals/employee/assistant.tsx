import { useOutletContext } from "react-router-dom";
import { AssistantLayout } from "../../shared/assistant";
import css from "../../shared/assistant.module.css";
import type { Me } from "../../shared/auth";
import { Card } from "../../shared/ui/kit";

export function Component() {
  const me = useOutletContext<Me>();
  return (
    <AssistantLayout
      channel="employee"
      title="AI 助手"
      sub="查线索、记跟进、写日报、批请假，直接说就行。"
      side={
        <>
          <Card title="对话须知">
            <ul className={css.caps}>
              <li>说清对象、时间和要办的事，例如“查一下王同学本周的请假”</li>
              <li>补上学生姓名、线索名称或日期范围，更容易找到准确记录</li>
              <li>涉及新增、修改、删除或提交时，先核对 AI 的复述再确认</li>
              <li>不要发送密码、验证码、证件号等敏感信息</li>
              <li>重要数据以对应业务页面为准，不确定时请转人工核对</li>
            </ul>
          </Card>

          <Card title="AI 能做什么">
            <ul className={css.caps}>
              <li>查线索、记跟进、做客户研判</li>
              <li>写日报、生成经营与投诉报告</li>
              <li>批请假、处理反馈、看通知和待办</li>
              {me.role_code === "admin" && <li>管理员：用户、组织、课程、活动和审计查询</li>}
              <li>提交前会逐项确认，写操作有回执</li>
            </ul>
          </Card>
        </>
      }
    />
  );
}
