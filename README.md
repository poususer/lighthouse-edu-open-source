# Lighthouse Edu

面向留学服务机构的 AI 业务系统。系统包含官网访客、学生、员工与管理后台，覆盖客户研判、线索跟进、课程活动、学生服务、日报、材料、截止日期、反馈和智能报告。

FastAPI 负责身份、权限、业务规则与落库，React 负责业务界面，MySQL 保存业务数据。Dify 是可选的 AI 编排层，未配置时不影响普通业务功能。

## 快速启动

需要 Docker Engine 和 Docker Compose v2.24 或更高版本。

```bash
cp .env.example .env
docker compose up -d --build --wait
docker compose logs bootstrap-admin
```

Windows PowerShell 可运行：

```powershell
Copy-Item .env.example .env
.\scripts\up.ps1
```

首次启动会依次完成：

1. MySQL 创建基础表。
2. `migrate` 执行尚未应用的 SQL 迁移，并记录 SHA-256。
3. `bootstrap-admin` 创建初始管理员，已存在时不会覆盖密码。
4. API 和 Web 通过健康检查后启动。

`.env.example` 未设置管理员密码，因此首次启动会生成随机密码并打印到 `bootstrap-admin` 日志。取得密码后登录，并按页面提示修改密码。也可以启动前设置 `BOOTSTRAP_ADMIN_USERNAME`、`BOOTSTRAP_ADMIN_PASSWORD` 和 `BOOTSTRAP_ADMIN_NAME`。

默认地址：

| 入口 | 地址 |
| --- | --- |
| 官网 | http://localhost:13000/site |
| 业务前端 | http://localhost:13000/ |
| API 文档 | http://localhost:8000/docs |
| MySQL | `127.0.0.1:13306` |

所有端口默认只绑定本机。端口冲突时可在 `.env` 中设置 `MYSQL_BIND_PORT`、`API_BIND_PORT` 和 `WEB_BIND_PORT`。

## 可选业务数据

普通启动不写入课程、线索、学生、员工等业务样例，只保留角色、系统配置和初始管理员。需要一套可操作的虚构数据时，显式执行：

```bash
docker compose --profile tools run --rm seed
```

生成器使用固定随机种子并创建 24 名学生、8 名顾问、3 名班主任、1 名经理、课程、活动、线索、申请进度、日报、待办、反馈和心理记录等关联数据。生成器不会自动运行。

`SEED_DEFAULT_PASSWORD` 为空时会生成一次性随机密码并打印在命令输出中。生成账号包括 `manager01`、`teacher01`、`staff01`、`student01`，全部使用本次生成的初始密码，并在首次登录后要求改密。

已有业务数据时，生成器拒绝覆盖。只在确认要替换本地业务数据时使用：

```bash
docker compose --profile tools run --rm seed --reset --yes
```

该命令保留管理员、角色、研判规则和迁移记录，清空其他业务表后重新生成数据。

## 可选 Dify

Dify 未配置时，官网、学生端和员工端的普通业务页面仍可运行，AI 浮动入口不会显示。

配置步骤和应用 DSL 见 [docs/dify-integration.md](docs/dify-integration.md)。至少要填写：

```dotenv
DIFY_BASE_URL=
DIFY_APP_KEY_CUSTOMER=
DIFY_APP_KEY_STUDENT=
DIFY_APP_KEY_EMPLOYEE=
AI_SERVICE_TOKEN=
VITE_DIFY_BASE=
VITE_DIFY_APP_SITE=
VITE_DIFY_APP_STUDENT=
VITE_DIFY_APP_EMPLOYEE=
```

`VITE_DIFY_*` 在 Web 镜像构建时写入浏览器产物，修改后需重新构建 Web 容器。

## 开发

后端：

```bash
cd backend
python -m venv .venv
python -m pip install -e .
python -m pytest -q
```

前端：

```bash
cd web
npm ci
npm run dev
```

Windows 验收脚本：

```powershell
.\scripts\verify.ps1 -Module auth
.\scripts\verify.ps1 -Smoke
```

Linux 和 macOS 可直接使用 Compose：

```bash
docker compose run --rm --build --no-deps api python -m pytest -q
cd web && npm ci && npm run build
```

## 数据与配置

- `.env`、上传文件、数据库卷、日志和本地备份均被 Git 忽略。
- 仓库不包含完整生产数据或可直接恢复的业务数据快照。
- 可选种子由 [backend/app/seeding/generator.py](backend/app/seeding/generator.py) 生成，生成内容是虚构数据。
- 业务数据与代码可以分开分发。公开仓库提供生成器，内部环境可保留自己的数据备份。
- `JWT_SECRET`、Dify API Key 和 `AI_SERVICE_TOKEN` 不应提交到 Git。

升级前请阅读 [docs/troubleshooting.md](docs/troubleshooting.md)。更新代码后可执行：

```bash
docker compose up -d --build --wait
```

`migrate` 是幂等服务，API 只会在迁移和初始管理员步骤成功后启动。

## 目录

```text
backend/        FastAPI 服务、迁移入口和数据生成器
web/            React 前端
db/db_init.sql  MySQL 空库基础结构和角色
migrations/     版本化增量迁移
scripts/        Windows 启动与验收脚本
dify/           Dify 应用 DSL、知识库素材和集成说明
docs/           接口契约、集成与排障文档
```

## 安全

默认密码、随机初始化和本机绑定仅用于开发环境。公开部署前必须设置独立强密码、JWT 密钥、Dify 密钥、HTTPS 和网络访问控制。漏洞报告方式见 [SECURITY.md](SECURITY.md)。

## 参与贡献

提交前请阅读 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 许可证

本项目采用 [MIT License](LICENSE)。
