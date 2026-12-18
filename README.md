# 1999RAG V2

面向《重返未来：1999》剧情考据的本地检索工具，正在开发中。

**当前阶段 M2** 支持离线剧情资料库、章内阅读、关键词与模糊检索、人物发言、共现和有向提及。原文查证保留精确高亮、上下文及完整 CSV 和 Markdown 导出。默认仅含合成样本，真实语料另行准备。首次构建需要网络，运行无需模型密钥。

## Windows 快速开始

安装并启动 Docker Desktop，使用 Linux 容器。将仓库解压到独立目录，在该目录打开 PowerShell。无需单独安装 Python、Node 或 PostgreSQL。

```powershell
.\rag.ps1 init
.\rag.ps1 start
```

打开 [资料库](http://127.0.0.1:8790/)，或进入[原文查证](http://127.0.0.1:8790/#archive)。全新演示库搜索“灯”应有两条结果。[健康接口](http://127.0.0.1:8790/api/health)返回离线状态和演示样例数，当前语料以[覆盖接口](http://127.0.0.1:8790/api/coverage)为准。

首次初始化生成本地 .env、构建应用并初始化数据库。重复运行不会重置已有密码和数据。更新代码后重新运行 init 和 start。

```powershell
.\rag.ps1 status
.\rag.ps1 stop
```

stop 保留数据库卷，再次运行 start 即可继续使用。不要将 .env 提交到 Git，也不要在保留旧数据库卷时随意删除或重建 .env。

## 发布简中全量资料库

另需 Git 和 Python 3.12。在项目外准备独立目录，首次克隆后可离线执行其余步骤。

```powershell
$source = "D:\corpus-v2"
git clone --bare https://github.com/VioletWilde/Reverse1999-Story-Compendium.git "$source\story.git"
python tools/check_story.py $source fc630e6dd5421247a86d72eb2d68dd456ed7fea0 --lock
.\rag.ps1 publish -Source $source
```

检查工具只读 Git，在独立目录生成简中副本、双版本清单和增量差异。`--lock` 同时准备版本依据及建库锁。应用校验指定提交、清单、逐文件摘要和单元顺序后事务发布，重复导入相同资料沿用已有发布。刷新浏览器查看当前库。请将语料、清单和人工记录留在本地。

- 关键词按空格分词，在同一条记录内取交集或并集。模糊匹配对一至二字回退到规范化字面匹配。组合检索默认排除客户端异文，原文查证可选择条目类型。首次访问和首次关键词查询会构建内存缓存。
- 人物默认依据署名，匿名及常见泛称按文档隔离。共现包含先后出场和不同分支。有向提及是发言中的姓名或已确认别名字面命中，仍需结合上下文辨认。
- 可在独立目录内添加 `people.json`。每条数组记录含 `document, line, digest, speaker, identity, alias, reason`，分别表示文档键、依据行号、文档 SHA-256、原署名、人物 ID、可留空的别名和依据。用人物接口返回的 ID 关联已有署名，或为同名人物指定独立 ID。修正作用于该文档的该署名，别名须出现在证据行。重新发布时不覆盖原文件，摘要变化或身份冲突转为待复核。

### 可选补充资料

每份资料用一个 UTF-8 JSON 文件。下例放在独立目录的 `supplements/wiki/` 下。仅有明确来源的游戏内转录可作证据，评论不参与检索。

```json
{"origin":"in_game","id":"sample","title":"示例","category":"profile","reference":"本地样本第 1 页","blocks":[{"kind":"transcript","text":"示例内容"},{"kind":"comment","text":"编辑说明"}]}
```

结构化导出放在 `supplements/export/`，将 `blocks` 改为 `entries`，每项使用 `{"kind":"in_game","text":"示例内容","speaker":"示例署名"}`。署名可省略。类别支持 `profile/story/item/voice`，未知总量不计算覆盖率。来源声明需要维护者核实。添加后重新执行 publish。

## M1 两章回归

下方 import 会切换活动资料库，建议在独立测试项目运行。恢复全量库请再次执行 publish。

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
