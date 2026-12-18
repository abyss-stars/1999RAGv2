# 1999RAG V2

面向《重返未来：1999》剧情考据的本地检索工具，正在开发中。

**当前阶段 M1** 支持按原文片段检索、查看同一段落或分支、精确高亮和导出完整结果。默认仅含三条合成档案。可选导入两章本地剧情，尚无全量语料同步或 AI 问答。首次构建需要网络，运行无需模型密钥。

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

## 导入剧情样本

准备 [Reverse1999-Story-Compendium 的指定快照](https://github.com/VioletWilde/Reverse1999-Story-Compendium/tree/f6e18439f0aae81d74c3d9a8a9a80b7bcae53c08)，在服务启动后执行下方命令，将示例路径换成该快照中的 mainline 目录。

```powershell
.\rag.ps1 import -Source "D:\corpus\readable\story_reader_linked\zh-CN\mainline"
```

导入器以只读方式挂载该目录，核对 101、313 两章的 SHA-256，校验通过后在一个事务中发布。其余章节暂不处理。摘要不符时请检查来源版本，不要覆盖已有数据。刷新页面可看到已收录标题。真实文本只留在本地数据库。

选择“主线”可以排除合成档案。输入原文后按 Enter 检索，Shift+Enter 可输入换行。逐条正文区分大小写和标点，统计重叠命中，不拼接不同台词。更改范围后需重新检索。主线 313 的版本 4.0 来自推断，在任何严格版本筛选下均排除。合成档案的 1.10 仅为演示值。

点击“查看证据”阅读前后文，点击“跳转原文”查看当前范围内的完整段落或选项分支。导出包含全部页。行号从 1 开始，命中偏移按 Unicode 码点从 0 开始，终点不含。CSV 为避免意外执行公式，对疑似公式字段添加单引号前缀。

## 常见问题

- **端口占用**　修改 .env 的 RAG_HTTP_PORT 后再次 start，按实际端口打开页面。
- **Docker 无法连接**　等 Docker Desktop 引擎启动完成，再运行 init。
- **脚本受限**　在信任并检查脚本后，可用 `powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\rag.ps1 init` 为当前进程指定策略。组织管理的设备请遵循本机策略。
- **启动失败**　运行 `docker compose logs --tail 50 migrate app worker`，分享诊断前检查敏感信息。migrate 正常完成后退出，worker 在本阶段仅检查数据库连接并待命。

开发与契约检查见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## M2-00 离线语料检查

在项目外的独立目录准备上游裸仓库 `story.git`，确保包含 M1 提交及待核验提交。运行 `uv run python tools/check_story.py <独立目录> <40位提交哈希>`。脚本只读 Git，导出简中阅读版到 `snapshots/<提交>`，核对既有副本，并在 `baselines/<提交>` 生成两版清单与 ID 差异。清单含来源信息，请勿提交。检查不会自动切换建库版本、写数据库或调用模型。当前应用仍仅支持 M1 导入。
