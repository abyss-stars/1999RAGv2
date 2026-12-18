# 1999RAG V2

面向《重返未来：1999》剧情考据的本地检索工具，正在开发中。

**当前阶段 M0** 提供本机 Web 页面、离线字面搜索和三条虚构的合成对话。尚未接入游戏原文、索引更新或 AI 问答。首次构建需要网络，运行样例不需要模型密钥。

## Windows 快速开始

安装并启动 Docker Desktop，使用 Linux 容器。将仓库解压到独立目录，在该目录打开 PowerShell。无需单独安装 Python、Node 或 PostgreSQL。

```powershell
.\rag.ps1 init
.\rag.ps1 start
```

打开 [本机页面](http://127.0.0.1:8790/)，搜索“灯”应有两条结果。也可以访问 [健康接口](http://127.0.0.1:8790/api/health)，查看离线状态和样例总数。

首次初始化生成本地 .env、构建应用并初始化数据库。重复运行不会重置已有密码和数据。更新代码后重新运行 init 和 start。

```powershell
.\rag.ps1 status
.\rag.ps1 stop
```

stop 保留数据库卷，再次运行 start 即可继续使用。不要将 .env 提交到 Git，也不要在保留旧数据库卷时随意删除或重建 .env。

## 常见问题

- **端口占用**　修改 .env 的 RAG_HTTP_PORT 后再次 start，按实际端口打开页面。
- **Docker 无法连接**　等 Docker Desktop 引擎启动完成，再运行 init。
- **脚本受限**　在信任并检查脚本后，可用 `powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\rag.ps1 init` 为当前进程指定策略。组织管理的设备请遵循本机策略。
- **启动失败**　运行 `docker compose logs --tail 50 migrate app worker`，分享诊断前检查敏感信息。migrate 正常完成后退出，worker 在本阶段仅检查数据库连接并待命。

开发与契约检查见 [CONTRIBUTING.md](CONTRIBUTING.md)。
