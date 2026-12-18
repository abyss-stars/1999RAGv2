# 本地开发

使用 Python 3.12、uv、Node 24 与 npm。在仓库根目录运行 `./tools/check.ps1` 完成离线契约与构建检查，依赖安装需要网络。也可分步执行以下命令，测试默认只用合成数据。

```powershell
uv sync --locked
uv run --locked pytest -q
uv run --locked ruff check .
npm --prefix web ci
uv run --locked python tools/openapi.py
npm --prefix web run generate
npm --prefix web run build
git diff --exit-code -- web/openapi.json web/src/api/generated/schema.ts
```

FastAPI 模型定义 HTTP 契约。接口变更时提交两份生成结果，并检查现有调用方。最后一条命令用于干净检出时检测契约漂移。

应用包位于 src/rag1999。domain 存放业务类型，ports 定义存储接口，application 编排用例，adapters 实现外部访问，bootstrap 组装依赖，entrypoints 提供 API 和后台进程入口。数据库升级经独立 migrate 服务运行。

使用独立检出目录、未占用端口和专有项目名进行集成验收。所有 rag.ps1 命令都传相同的 `-Project rag1999v2-test-local`。不要针对日常使用的数据库执行测试写入。

### M1 复核

在独立检出目录设置 `$env:RAG_HTTP_PORT=18791`，使用上述测试项目名运行 init 和 start。以下数据库测试必须仅针对独立测试卷。浏览器脚本需要 Edge 和 Python Playwright，未指定语料时仅验证合成档案。

```powershell
Get-Content -Encoding utf8 -Raw tests/integration/archive_transactions.py | docker compose -p rag1999v2-test-local exec -T app python -
uv run --with playwright python tests/e2e/verify_archive.py --port 18791
```

如需真实样本测试，按 README 导入指定目录并传相同测试项目名。重跑浏览器脚本时加 `--source <mainline目录>`，将独立扫描原文件并比较 API 游标分页及完整导出。不同源文件用行号、单元和分支定位，真实语料、浏览器下载与日志不提交。

## M2 离线验收

按 README 准备本地来源目录。导入器默认只做验证，显式传入 `--publish` 才切换活动版本。下面的对照命令在已启动的 V2 测试项目执行，输出目录必须放在代码仓库之外。请保留本地输入文件的私密性。

```powershell
$project = "rag1999v2-test-local"
$source = "D:\corpus-v2"
$out = "D:\corpus-v2-checks"
docker compose -p $project run --rm --no-deps -v "${source}:/input:ro" -v "${out}:/out" app python -m rag1999.entrypoints.build /input --output /out
docker compose -p $project run --rm --no-deps -v "${PWD}/tools:/app/tools:ro" -v "${out}:/out" app python tools/compare_storage.py /out/rows.jsonl
.\rag.ps1 publish -Project $project -Source $source
uv run --with playwright python tests/e2e/verify_library.py "原文字面词" "已收录署名" --port 18791
```

存储对照使用临时 PostgreSQL schema 和临时 SQLite 文件，程序结束时清理。冷查询指新连接首次查询，恢复指重连并核对行数。查询对照使用相同扁平投影，不等同于服务端完整请求的耗时。
