import { useEffect, useRef, useState } from "react";
import type { components } from "./api/generated/schema";
import "./archive.css";

type Schema = components["schemas"];
type Hit = Schema["Hit"];
const labels: Record<string, string> = {
  dialogue: "对话",
  narration: "旁白",
  choice: "选项",
  title_card: "标题卡",
  description: "说明",
  profile_field: "档案字段",
  subtitle: "副标题",
  profile: "档案",
  activity: "活动剧情", anecdote: "轶事", character: "角色剧情",
  other: "其他剧情", trails: "独立小径", trail: "小径", trail_title: "小径标题",
  story: "人物故事", item: "单品", voice: "语音", caption: "题注",
  variant: "客户端异文", combat: "战斗", group: "分组", missing: "无独立正文",
  metadata: "仅有副标题", unit_title: "单元标题", heading: "分节",
  mainline: "主线",
  inferred: "版本未确认",
  category: "分类不符",
  kind: "条目类型不符",
  version: "版本不符",
};

async function read<T>(path: string, signal: AbortSignal): Promise<T> {
  const response = await fetch("/api/" + path, { signal });
  if (!response.ok)
    throw Error(
      response.status === 409
        ? "资料已更新，请重新检索。"
        : "读取失败，请检查检索条件或本机服务。",
    );
  return response.json();
}

function Highlight({ hit }: { hit: Hit }) {
  const chars = Array.from(hit.record.entry.body);
  return (
    <>
      {chars.slice(0, hit.start)}
      <mark>{chars.slice(hit.start, hit.end)}</mark>
      {chars.slice(hit.end)}
    </>
  );
}

function locationOf({
  document,
  title,
  entry,
  version,
  confirmed,
}: Schema["Record"]) {
  return [
    document === "demo" ? "合成档案" : document,
    title,
    entry.unit,
    entry.section === title ? "" : entry.section,
    entry.branch && "分支 " + entry.branch,
    "L" + entry.line,
    version === "unknown" ? "版本待核实" : (confirmed ? "" : "推定 ") + "v" + version,
  ]
    .filter(Boolean)
    .join(" · ");
}

function Evidence({
  hit,
  scope,
  close,
}: {
  hit: Hit;
  scope: string;
  close: () => void;
}) {
  const [context, setContext] = useState<Schema["Context"]>();
  const [full, setFull] = useState(false);
  const [error, setError] = useState("");
  const panel = useRef<HTMLDialogElement>(null);
  const target = useRef<HTMLDivElement>(null);
  useEffect(() => {
    panel.current?.showModal();
  }, []);
  useEffect(() => {
    const ctl = new AbortController();
    const params = new URLSearchParams(scope);
    params.set("revision", hit.record.revision);
    params.set("start", String(hit.start));
    params.set("end", String(hit.end));
    params.set("full", String(full));
    read<Schema["Context"]>(
      "evidence/" + hit.record.atom + "?" + params,
      ctl.signal,
    )
      .then(setContext)
      .catch((e) => {
        if (!ctl.signal.aborted) setError(e.message);
      });
    return () => ctl.abort();
  }, [hit, scope, full]);
  useEffect(() => {
    target.current?.scrollIntoView({ block: "center" });
  }, [context]);
  return (
    <dialog
      ref={panel}
      className={full ? "reader" : ""}
      onCancel={close}
      aria-label={full ? "原文阅读" : "证据预览"}
    >
      <header>
        <strong>{full ? "原文阅读" : "证据预览"}</strong>
        {context?.target && (
          <button className="toggle" onClick={() => setFull(!full)}>
            {full ? "返回前后文" : "跳转原文"}
          </button>
        )}
        <button onClick={close}>关闭 ×</button>
      </header>
      <p>{locationOf(hit.record)}</p>
      {error ||
        (!context ? (
          "读取中…"
        ) : context.status === "revised" ? (
          "原文已修订，请重新检索。"
        ) : !context.target ? (
          "该引用已失效或不在检索范围内。"
        ) : (
          <>
            <small>
              {full
                ? "当前范围内的完整段落或分支"
                : "同一段落或分支，前后各最多三条"}
            </small>
            {context.rows.map((row) => {
              const selected = row.atom === hit.record.atom;
              return (
                <div
                  className={selected ? "line focus" : "line"}
                  ref={selected ? target : null}
                  key={row.atom}
                >
                  <small>
                    L{row.entry.line}　
                    {row.entry.speaker || labels[row.entry.kind]}
                  </small>
                  <div>
                    {selected ? (
                      <Highlight hit={context.target!} />
                    ) : (
                      row.entry.body
                    )}
                  </div>
                </div>
              );
            })}
          </>
        ))}
    </dialog>
  );
}

export default function Archive() {
  const [catalog, setCatalog] = useState<Schema["Catalog"]>();
  const [q, setQ] = useState("灯");
  const [through, setThrough] = useState("");
  const [versions, setVersions] = useState<string[]>([]);
  const [category, setCategory] = useState("");
  const [kind, setKind] = useState("");
  const [result, setResult] = useState<Schema["Result"]>();
  const [scope, setScope] = useState("");
  const [selected, setSelected] = useState<Hit>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const running = useRef<AbortController | null>(null);
  async function search(params: string, more = false) {
    running.current?.abort();
    const ctl = (running.current = new AbortController());
    setBusy(true);
    setError("");
    if (!more) {
      setResult(undefined);
      setScope(params);
    }
    const request = new URLSearchParams(params);
    if (more && result?.cursor) request.set("cursor", result.cursor);
    try {
      const data = await read<Schema["Result"]>(
        "search?" + request,
        ctl.signal,
      );
      if (!ctl.signal.aborted)
        setResult(
          more && result
            ? { ...data, hits: [...result.hits, ...data.hits] }
            : data,
        );
    } catch (e) {
      if (!ctl.signal.aborted) setError((e as Error).message);
    } finally {
      if (!ctl.signal.aborted) setBusy(false);
    }
  }
  useEffect(() => {
    const ctl = new AbortController();
    read<Schema["Catalog"]>("catalog", ctl.signal)
      .then(setCatalog)
      .catch(() => {
        if (!ctl.signal.aborted) setError("目录读取失败，请刷新页面。");
      });
    void search("q=" + encodeURIComponent("灯"));
    return () => {
      ctl.abort();
      running.current?.abort();
    };
  }, []);
  const docs = catalog?.documents ?? [];
  const vs = [...new Set(docs.filter(d=>d.confirmed).map((d) => d.version))].sort((a, b) =>
    a.localeCompare(b, "en", { numeric: true }),
  );
  const submitted = new URLSearchParams(scope);
  const exportPath =
    "/api/export?" + scope + "&release=" + result?.release + "&fmt=";
  return (
    <main>
      <header>
        <b>
          ◈　1999RAG <small>V2</small>
        </b>
        <span>离线档案　/　M2</span>
      </header>
      <section>
        <div className="seal" aria-hidden="true">
          ✴
        </div>
        <small>STORY　 /　 ARCHIVE</small>
        <h1>原文查证</h1>
        <p>
          {docs.some((d) => d.key !== "demo")
            ? "已收录 " + docs.map((d) => d.title).join("、") + "（含合成档案）"
            : "合成档案 · 灯塔值夜簿。尚未导入游戏样本。"}
        </p>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const params = new URLSearchParams({ q });
            if (through) params.set("through", through);
            if (versions.length) params.set("versions", versions.join(","));
            if (category) params.set("categories", category);
            if (kind) params.set("kinds", kind);
            void search(params.toString());
          }}
        >
          <div className="bar">
            <textarea
              aria-label="搜索原文"
              rows={1}
              value={q}
              required
              maxLength={256}
              placeholder="输入原文片段"
              onChange={(e) => setQ(e.target.value)}
              onKeyDown={(e) => {
                if (
                  e.key === "Enter" &&
                  !e.shiftKey &&
                  !e.nativeEvent.isComposing
                ) {
                  e.preventDefault();
                  e.currentTarget.form?.requestSubmit();
                }
              }}
            />
            <button disabled={!q.trim()}>检索</button>
          </div>
          <div className="filters">
            <select
              aria-label="资料分类"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
            >
              <option value="">全部分类</option>
              {[...new Set(docs.map((d) => d.category))].map((c) => (
                <option value={c} key={c}>
                  {labels[c] || c}
                </option>
              ))}
            </select>
            <select
              aria-label="条目类型"
              value={kind}
              onChange={(e) => setKind(e.target.value)}
            >
              <option value="">全部类型</option>
              {catalog?.kinds.map((k) => (
                <option value={k} key={k}>
                  {labels[k] || k}
                </option>
              ))}
            </select>
            <select
              aria-label="截至版本"
              value={through}
              onChange={(e) => {
                setThrough(e.target.value);
                setVersions([]);
              }}
            >
              <option value="">不限截止版本</option>
              {vs.map((v) => (
                <option key={v} value={v}>
                  截至 {v}
                </option>
              ))}
            </select>
            <span>指定版本</span>
            {vs.map((v) => (
              <label key={v}>
                <input
                  type="checkbox"
                  checked={versions.includes(v)}
                  onChange={(e) => {
                    setThrough("");
                    setVersions(
                      e.target.checked
                        ? [...versions, v]
                        : versions.filter((x) => x !== v),
                    );
                  }}
                />
                {v}
              </label>
            ))}
          </div>
        </form>
      </section>
      <div role="status">{error || (busy ? "正在检索…" : "")}</div>
      {result && (
        <>
          <nav>
            <span>
              “{submitted.get("q")}” · {result.entries} 条原文 / {result.total}{" "}
              处命中
            </span>
            <span>
              <a href={exportPath + "csv"}>导出 CSV</a>　
              <a href={exportPath + "md"}>Markdown</a>
            </span>
          </nav>
          <p className="summary">
            {[...submitted]
              .filter(([k]) => k !== "q")
              .map(
                ([k, v]) =>
                  ({
                    through: "截至 ",
                    versions: "版本 ",
                    categories: "分类 ",
                    kinds: "类型 ",
                  })[k] + (labels[v] || v),
              )
              .join(" · ") || "全部资料"}
            {Object.entries(result.excluded).map(([k, n]) => (
              <span key={k}>
                　{labels[k]}：{n} 条
              </span>
            ))}
          </p>
          {!result.total && <p>当前范围内未找到匹配的原文。</p>}
          {result.hits.map((h) => (
            <article key={h.record.atom + ":" + h.start}>
              <small>
                {h.record.entry.speaker || labels[h.record.entry.kind]}
              </small>
              <div>
                <div className="text">
                  <Highlight hit={h} />
                </div>
                <p>{locationOf(h.record)}</p>
              </div>
              <button onClick={() => setSelected(h)}>查看证据</button>
            </article>
          ))}
          {result.cursor && (
            <button disabled={busy} onClick={() => search(scope, true)}>
              查看更多
            </button>
          )}
        </>
      )}
      {selected && (
        <Evidence
          hit={selected}
          scope={scope}
          close={() => setSelected(undefined)}
        />
      )}
    </main>
  );
}
