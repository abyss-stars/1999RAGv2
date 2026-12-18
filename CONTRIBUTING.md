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
