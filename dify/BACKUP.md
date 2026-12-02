# Dify 数据备份与恢复

本实例部署在 `C:\dify\docker`，版本为 `1.19.0`。Dify 的数据分散在 PostgreSQL、
Weaviate、对象存储、插件目录和 Git 中的应用 DSL，任何一层缺失都无法完整恢复。
因此按“备份集”管理：同一时间戳的数据库、文件、向量和配置必须成套保存、成套恢复。

## 与已退役表的关系

`knowledge_base`、`intent_config`、`overseas_life_knowledge`、`onboarding_guide`、
`report_schedule` 是业务 MySQL 中未被功能流程使用的表，已于 2026-12-01 重命名为
`_retired_*`，没有执行 `DROP`。Dify 的知识、应用和工作流数据从未写入这些表，
退役不影响 Dify 的备份范围。`intent_config` 的 24 条历史数据已单独导出为 SQL
存档，观察期结束后再决定是否物理删除。

## 数据分层

| 层 | 内容 | 位置 | 是否必须有 |
| --- | --- | --- | --- |
| 应用定义 | 三个应用 DSL、工作流、工具定义 | `dify/apps/`、`dify/workflows/`、`dify/tools.json` | 是，进 Git |
| 知识原件 | 原始文档、来源路径、SHA-256 | `dify/knowledge/` 与工作区外的业务文档目录 | 是 |
| 元数据 | 应用、工作流、数据集、文档、用户、凭据引用 | `docker-db_postgres-1` 的 `dify` 库 | 是 |
| 文件存储 | 上传文件、知识库原始文件、导出文件 | `C:\dify\docker\volumes\app\storage` | 是 |
| 向量索引 | 文档分段与 embedding | `C:\dify\docker\volumes\weaviate` | 建议备份，丢失后可从原件重建 |
| 插件 | 已安装插件、插件包、插件配置 | `C:\dify\docker\volumes\plugin_daemon` | 是，缺了要重装并重新配置 |
| 实例配置 | `.env`、`SECRET_KEY`、模型密钥、覆盖配置 | `C:\dify\docker\.env`、`docker-compose.override.yaml` | 是，单独按密钥管理 |
| 缓存与队列 | Redis、临时任务 | `docker-redis-1` | 否，可丢弃 |

`SECRET_KEY` 必须和 PostgreSQL 备份配套保存。更换 `SECRET_KEY` 后，数据库中的
模型凭据可能无法解密；PostgreSQL、插件目录和 `SECRET_KEY` 属于同一个备份集，
不能跨集混用。

## 目标与边界

- RPO：元数据不超过 24 小时；向量和文件不超过 7 天；升级前为 0。
- RTO：单机快速恢复不超过 2 小时；整机重建不超过 1 个工作日。
- 备份介质必须与 `C:\dify` 不同盘，每月至少一份异地副本。
- 本方案只覆盖 Dify。业务 MySQL（线索、用户、聊天记录、审计）需要单独的
  `mysqldump`，两者要一起排期、一起验收。

## 备份策略

| 频率 | 类型 | 内容 | 保留 |
| --- | --- | --- | --- |
| 每日 | 在线快速备份 | PostgreSQL dump、应用 DSL/知识原件快照 | 7 天 |
| 每周 | 完整冷备份 | PostgreSQL dump + app storage + plugin_daemon + Weaviate + compose 文件 | 4 周 |
| 升级前 | 完整冷备份 | 同完整冷备份，另存升级前版本号 | 至少 3 个月 |
| 每月 | 异地副本 | 将最近的完整备份复制到另一台机器、NAS 或对象存储 | 3 份 |
| 持续 | Git | 应用 DSL、工作流、工具定义、知识来源清单 | 永久 |

快速备份不停机，适合恢复元数据；Weaviate、storage 或 plugin_daemon 损坏时，
必须依赖完整冷备份，或从知识原件重新导入并重建索引。

## 备份目录

备份根目录放在 Docker 数据目录之外，例如 `D:\dify-backups` 或 NAS 挂载点：

```powershell
$DifyDir = 'C:\dify\docker'
$BackupRoot = 'D:\dify-backups'
$Stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$Target = Join-Path $BackupRoot "dify-$Stamp"
New-Item -ItemType Directory -Force -Path $Target | Out-Null
```

每次备份只使用一个新目录，目录名就是备份标签。恢复时按标签整套取用，不要从
不同目录拼凑文件。使用 Windows PowerShell 5.1（`powershell.exe`）；本机
PowerShell 7（`pwsh`）存在 CET 兼容问题，暂不使用。

## 每日快速备份

### 1. PostgreSQL

```powershell
Push-Location $DifyDir
try {
    docker compose exec -T db_postgres sh -lc `
        'PGPASSWORD="$POSTGRES_PASSWORD" pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc -f /tmp/dify.dump'
    if ($LASTEXITCODE -ne 0) { throw 'pg_dump failed' }
    docker cp docker-db_postgres-1:/tmp/dify.dump "$Target\dify.dump"
    if ($LASTEXITCODE -ne 0) { throw 'docker cp failed' }
    docker compose exec -T db_postgres rm -f /tmp/dify.dump
} finally {
    Pop-Location
}
```

### 2. 应用定义与知识原件

```powershell
Copy-Item -Recurse -Force `
    'C:\agent_project\lighthouse-edu-workspace\lighthouse-edu\dify' `
    "$Target\repo-dify"
```

### 3. 校验

先用只读容器验证 dump 可解析，再生成校验清单：

```powershell
docker run --rm -v "${Target}:/backup:ro" postgres:15-alpine `
    pg_restore --list /backup/dify.dump
if ($LASTEXITCODE -ne 0) { throw 'dump verification failed' }

Get-ChildItem -Recurse -File $Target |
    Get-FileHash -Algorithm SHA256 |
    Select-Object Path, Hash |
    ConvertTo-Json -Depth 3 |
    Set-Content -Encoding utf8 "$Target\sha256.json"
```

`pg_restore --list` 能列出归档内容才算有效备份；只检查文件存在不算。

## 每周完整冷备份

完整备份必须在停机状态下取数，保证 PostgreSQL、文件、插件和向量是同一时刻的
状态。先完成“备份目录”的初始化，再执行：

```powershell
Push-Location $DifyDir
$stopped = $true
try {
    docker compose stop
    if ($LASTEXITCODE -ne 0) { throw 'Dify stop failed' }

    docker compose up -d db_postgres
    docker compose exec -T db_postgres sh -lc `
        'PGPASSWORD="$POSTGRES_PASSWORD" pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc -f /tmp/dify.dump'
    if ($LASTEXITCODE -ne 0) { throw 'pg_dump failed' }
    docker cp docker-db_postgres-1:/tmp/dify.dump "$Target\dify.dump"
    if ($LASTEXITCODE -ne 0) { throw 'docker cp failed' }

    robocopy "$DifyDir\volumes\app\storage" "$Target\storage" /MIR /R:2 /W:2
    if ($LASTEXITCODE -ge 8) { throw 'storage copy failed' }

    robocopy "$DifyDir\volumes\plugin_daemon" "$Target\plugin_daemon" /MIR /R:2 /W:2
    if ($LASTEXITCODE -ge 8) { throw 'plugin_daemon copy failed' }

    robocopy "$DifyDir\volumes\weaviate" "$Target\weaviate" /MIR /R:2 /W:2
    if ($LASTEXITCODE -ge 8) { throw 'weaviate copy failed' }

    Copy-Item -Force "$DifyDir\docker-compose.yaml" "$Target\docker-compose.yaml"
    Copy-Item -Force "$DifyDir\docker-compose.override.yaml" "$Target\docker-compose.override.yaml" -ErrorAction SilentlyContinue
} finally {
    if ($stopped) { docker compose start }
    Pop-Location
}
```

完成后同样执行“每日快速备份”的第 3 步校验。

## 密钥处理

`.env` 含 `SECRET_KEY` 和模型密钥，不能进 Git，也不应明文放在普通备份目录。
每次完整备份时：

1. 把 `.env` 存入密码管理器的安全笔记，标题使用备份标签，例如
   `dify-20261201-153000-secrets`。
2. 在 BitLocker 加密的移动盘或密钥库中保留一份副本，与备份集同标签。
3. 只把标签写进备份目录的 `README.txt`，不写密钥内容。

恢复时先取回同一标签的 `.env`，再恢复数据库和插件目录。

## 恢复流程

1. 在目标机准备 `C:\dify\docker`，放入同一备份集的 `docker-compose.yaml`、
   `docker-compose.override.yaml` 和密码库中的 `.env`。
2. 准备空的 `volumes/app/storage`、`volumes/plugin_daemon`、`volumes/weaviate`。
3. 只启动 PostgreSQL：

```powershell
Push-Location $DifyDir
docker compose up -d db_postgres
docker cp "$Target\dify.dump" docker-db_postgres-1:/tmp/dify.dump
docker compose exec -T db_postgres sh -lc `
    'PGPASSWORD="$POSTGRES_PASSWORD" pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists /tmp/dify.dump'
Pop-Location
```

`--clean --if-exists` 会删除目标库中同名对象，只能在确认目标为空库或可覆盖的
恢复库上执行。

4. 恢复文件、插件和向量。以下命令会覆盖目标目录，执行前先核对源和目标路径：

```powershell
robocopy "$Target\storage" "$DifyDir\volumes\app\storage" /MIR /R:2 /W:2
robocopy "$Target\plugin_daemon" "$DifyDir\volumes\plugin_daemon" /MIR /R:2 /W:2
robocopy "$Target\weaviate" "$DifyDir\volumes\weaviate" /MIR /R:2 /W:2
```

5. 启动完整栈：

```powershell
Push-Location $DifyDir
docker compose up -d
Pop-Location
```

6. 清理容器内的临时 dump：

```powershell
Push-Location $DifyDir
docker compose exec -T db_postgres rm -f /tmp/dify.dump
Pop-Location
```

## 恢复验收

- 登录 Dify 控制台，确认 `dify/apps` 中的 3 个应用全部可见。
- 按 `dify/knowledge/README.md` 核对 5 个在用数据集的文档数、分段数和索引
  状态；4 个旧版数据集用于回滚，确认是否仍需保留。
- 检查模型供应商凭据可读取，确认 `SECRET_KEY` 与备份集一致。
- 确认插件列表与备份时一致，模型和工具插件可正常调用。
- 分别对官网、员工、学生应用执行一次知识检索和对话冒烟。
- 从后端调用 `chat/init` 与 `chat/log`，确认应用 API Key 和数据集绑定未失效。
- 记录恢复耗时、失败步骤和备份标签；失败项修复前不得视为恢复完成。

## 验证与演练

- 每次备份：`pg_restore --list` 通过，`sha256.json` 生成，storage 文件数与上次
  差异在预期内。
- 每月：把最近一次完整备份恢复到临时目录或独立测试栈，至少验证登录、应用列表、
  数据集检索和一次对话；不能恢复的备份视为没有备份。
- 每季度：模拟整机重建，从空机器按本流程恢复到可用状态，记录实际 RTO。
- 升级 Dify 前：先做完整冷备份并完成一次 dump 校验，再执行升级。

## 保留与轮换

按备份标签的日期清理，先加 `-WhatIf` 预览，再执行删除：

```powershell
$BackupRoot = 'D:\dify-backups'
$cutoff = (Get-Date).AddDays(-7)
Get-ChildItem $BackupRoot -Directory |
    Where-Object { $_.Name -match '^dify-\d{8}-\d{6}$' -and $_.LastWriteTime -lt $cutoff } |
    Remove-Item -Recurse -Force -WhatIf
```

每周备份保留 4 周，每月副本保留 3 份，升级前备份保留到下一次大版本升级完成。
删除前确认最近一次恢复演练已通过；异地副本不参与本机轮换脚本。

## 日常管理规则

- Dify 运行时是唯一运行副本，Git 中的 `dify/apps/` 和 `dify/workflows/` 是版本化真源。
- 每次修改应用或工作流后，立即重新导出 DSL 并提交到 Git。
- 知识库只通过 Dify 导入，不手工改 PostgreSQL 或 Weaviate。
- 知识原件按 `dify/knowledge/README.md` 记录来源路径和 SHA-256。
- 备份失败、校验失败或连续两次备份大小异常时，当天排查，不做“下次再说”。
- 退役表的 SQL 存档至少保留 90 天；观察期结束、确认无查询需求后再物理删除
  `_retired_*` 表。
