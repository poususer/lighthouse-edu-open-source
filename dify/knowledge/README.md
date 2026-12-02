# Dify 知识库（5 个数据集）

完整备份、冷备和恢复流程见 [`../BACKUP.md`](../BACKUP.md)。

历史业务素材原件不提交进仓库，下表记录来源路径与 SHA-256，便于核对是否换了文件；历史素材位于工作区外的
`C:\agent_project\before-vibe-coding\业务文档\`。本次自建的海外生活演示素材位于
`dify/knowledge/sources/overseas-life/`，随仓库提交。

## 数据集与本实例 ID

| 数据集 | 本实例数据集 ID | 文档数 | 索引结构 | 供哪些应用 |
| --- | --- | ---: | --- | --- |
| `edu-company-info-v2` 公司信息 | `1a276aef-5798-4939-a48f-89d0c568dcb7` | 2 | 父子分段，38 父块 / 57 子块 | site / student / employee |
| `edu-company-faq-v2` 常见问答 | `642e99b3-5a73-416a-8a18-7637e4feaa68` | 1 | 问答模式，36 个问答段 | site / student / employee |
| `edu-business-v2` 业务与项目 | `60d0f1cb-f2e1-4c35-9a5b-42527bfb1bb5` | 3 | 父子分段，21 父块 / 26 子块 | site / employee |
| `edu-policy-v2` 留学政策 | `82250fd6-beda-4241-8698-44b48a8ac5e8` | 4 | 父子分段，29 父块 / 101 子块 | site / student / employee |
| `edu-overseas-life-v2` 海外生活 | `c37467e5-7b72-4745-b6ea-b524e79cfdcc` | 4 | 父子分段，62 父块 / 62 子块 | student / employee |

数据集 ID 只属于当前 Dify 实例；换实例导入 DSL 后需重新绑定（见 `docs/dify-notes.md`）。
旧版四个数据集保留用于回滚：

| 数据集 | 旧数据集 ID |
| --- | --- |
| `edu-company-info` | `55efb992-052e-421f-aa94-9ddad8f87937` |
| `edu-business` | `34d2b4a9-49d2-4f6d-be46-928ac36db32e` |
| `edu-policy` | `b8d58867-7b88-44d6-b977-40b388ea0c80` |
| `edu-overseas-life` | `f7c195cf-0f29-4956-bc38-9d5640664fc7` |

## 素材与哈希

| 数据集 | 文件（相对 `业务文档/`） | SHA-256 |
| --- | --- | --- |
| 公司信息 | `公司信息/企业信息.docx` | `a1d94446cf8e4c54490353aa3245e8df586a5d0cc4e8980094af696beec820aa` |
| 公司信息 | `公司信息/公司新人指南.docx` | `aee39498888b09bf0fe9da024be918738c71cd19190c5336adebed71bb15444e` |
| 常见问答 | `公司信息/常见问答对.xlsx` | `36043617207c7d22a34a18918dd9bba37cfe6211ad84c94193774b617314693f` |
| 业务与项目 | `公司业务/新加坡国际本硕升学计划.docx` | `425eec0aa5136814c988280d55d84f4c2bbd0b77c9c3a5dd520bd62e0af5f17f` |
| 业务与项目 | `公司业务/中德精英人才共建计划.docx` | `e87a2d71638a8723e8972df7f7ef7a122400b99efea60b74f46a5c27424b3da6` |
| 业务与项目 | `用户研判规则/中德精英人才共建计划 —— 全专业方向名录.txt` | `5fd7f4c32800f6388b12674a388a81b49802051209342ec67be5dbe044e2a910` |
| 留学政策 | `留学政策/德国留学政策全解析：2026 年最新指南.md` | `2caaaf69fef73608307091b1d162931e5be85457d437d8d233d418ef5d3b7583` |
| 留学政策 | `留学政策/德国留学政策指南.docx` | `2d6098f2ef7c0e59ce1848ca439206c41faa53b53b346f717b6a1070f3926abf` |
| 留学政策 | `留学政策/新加坡留学政策指南.docx` | `4ee13a452867f34367fca8d52e4802bedea4d1eb56bb86b60fd09f20d00ca460` |
| 留学政策 | `留学政策/留学奖学金条件.md` | `3942c587b4a5607048892920fc77daf43a1697397426ad3f6e465abca7ff4e1e` |

`公司信息/问答对文本版.txt` 与 Excel 内容重复，本次没有重复导入。

### 海外生活演示素材

| 文件 | SHA-256 |
| --- | --- |
| `dify/knowledge/sources/overseas-life/medical.md` | `1ed8aa95f3a44ccbd9978eef862ad21ad7cfdf30f2e7d997c068a80f1dc47b1c` |
| `dify/knowledge/sources/overseas-life/transport.md` | `d5ca56ecf17aa2860c95289ee8f942e35ba091bd0b6790548121b85704ac50b1` |
| `dify/knowledge/sources/overseas-life/emergency.md` | `7fda65cf0099521f6efdd713035228caf8bc348490d1812560b143598bd4e02f` |
| `dify/knowledge/sources/overseas-life/daily-life.md` | `121ba76223ad55d44989c0029ce765eb414380d36fe4a08c00b3840459ee7c8d` |

上述内容用于演示检索与回答流程，紧急电话和当地制度仍需在使用前按最新官方资料复核。

## 分段、Embedding 与检索

- Embedding：通义 `text-embedding-v4`，provider `langgenius/tongyi/tongyi`。模型通过 Dify 已配置的 API 凭据调用。
- 父子分段：`parent_mode=paragraph`，父段分隔符 `\n\n`、最大 1500 tokens、重叠 150 tokens；子段分隔符 `\n\n`、最大 400 tokens、重叠 40 tokens。
- 文本预处理：开启去除多余空格，关闭去除 URL 和邮箱。
- 问答模式：`常见问答对.xlsx` 拆成 36 条独立问答段导入 `edu-company-faq-v2`。
- 混合检索：向量权重 0.7、关键词权重 0.3，启用 `qwen3-rerank`，TopK=8，分数阈值 0.3。
- 应用绑定：
  - 客户官网：公司与服务节点绑定 company-v2 + FAQ-v2；留学政策节点绑定 policy-v2 + business-v2。
  - 员工助手：绑定 company-v2 + FAQ-v2 + business-v2 + policy-v2 + overseas-v2。
  - 学生助手：绑定 company-v2 + FAQ-v2 + policy-v2 + overseas-v2。
- 引用：应用侧开启 `retriever_resource`，LLM 提示词要求“数字必须有出处”。
- 价格与学制不作为知识库权威来源；回答金额必须来自课程工具返回值。

## 验证结果

- 四类普通库的全部文档索引完成，错误数为 0。
- 海外生活库实际索引 4 个文档、62 个父块、62 个子块，索引错误数为 0。
- 海外生活四类检索冒烟均命中正确段落，最高相关分数分别为医疗 0.687、交通 0.953、证件丢失 0.900、租房 0.783。
- 客户官网、员工助手、学生助手均完成真实对话冒烟，分别返回 8、8、7 条检索资源；后端 `chat/init` 返回 200，`chat/log` 返回 204。
- 负向查询实测最高相关分数分别为：公司库 0.289、业务库 0.192、政策库 0.380、问答库 0.182。
- 阈值 0.3 用于保留公司简称等弱匹配的正确候选；政策库仍可能有少量负向结果越过阈值，需要依据后续使用日志继续评估。

## 已知缺口

1. `留学政策/德国留学政策全解析：2026 年最新指南.md` 的年份与任务书“2026 年最新指南”一致，但政策类信息仍需人工复核有效期。
2. 海外生活内容为演示型通用指南，覆盖新加坡、德国和欧洲常见场景，正式上线前应补充学校所在地的医院、交通运营方、保险和使领馆最新信息。
3. 旧版数据集保留用于回滚，确认新版稳定后可单独清理。
