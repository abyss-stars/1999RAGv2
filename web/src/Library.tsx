import { useEffect, useId, useMemo, useRef, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import type { components } from "./api/generated/schema";
import "./Library.css";

type Schema = components["schemas"];
type Catalog = Schema["Catalog"];
type DocumentInfo = Schema["DocumentInfo"];
type Rec = Schema["Record"];

type Coverage = Schema["Coverage"];

type Person = Schema["Candidate"];

type ExploreMode = "all" | "any" | "fuzzy" | "speaker" | "chapter" | "unit" | "mention";

type ExploreHit = Schema["Finding"];
type ExploreResponse = Schema["Findings"];

interface ExploreQuery {
  mode: ExploreMode;
  q: string;
  person: Person | null;
  other: Person | null;
  document: string;
  categories: string[];
}

interface ReaderFocus {
  nonce: number;
  record: Rec;
  start: number;
  end: number;
}

interface ExploreSeed {
  nonce: number;
  mode: ExploreMode;
  person: Person;
  auto?: boolean;
}

interface Span {
  start: number;
  end: number;
}

type LibraryTab = "explore" | "read" | "people" | "coverage";

const PAGE_SIZE = 25;
const TWO_PERSON_MODES: ExploreMode[] = ["chapter", "unit", "mention"];
const KEYWORD_MODES: ExploreMode[] = ["all", "any", "fuzzy"];

const labels: Record<string, string> = {
  dialogue: "对话",
  narration: "旁白",
  choice: "选项",
  title_card: "标题卡",
  description: "说明",
  profile_field: "档案字段",
  subtitle: "副标题",
  profile: "档案",
  activity: "活动剧情", anecdote: "轶事", other: "其他剧情",
  trail: "小径", trails: "独立小径", trail_title: "小径标题",
  caption: "题注", unit_title: "单元标题", heading: "分节",
  story: "人物故事", voice: "语音", metadata: "仅有副标题",
  reader: "阅读版正文", legacy: "旧格式正文", variant: "客户端异文",
  variants: "异文区块", combat: "战斗标记", group: "分组标题",
  demo: "合成档案",
  mainline: "主线",
  side: "支线",
  event: "活动",
  character: "角色",
  bond: "轶事",
  item: "单品",
  system: "系统",
  inferred: "版本未确认",
  unconfirmed: "未确认",
  confirmed: "已确认",
  complete: "完整",
  partial: "部分",
  missing: "缺失",
  pending: "待补",
  empty: "空",
  error: "异常",
  failed: "失败",
  ok: "正常",
  available: "可用",
  ready: "就绪",
  category: "分类不符",
  kind: "条目类型不符",
  version: "版本不符",
};

const modes: { value: ExploreMode; label: string; hint: string }[] = [
  {
    value: "all",
    label: "全部关键词",
    hint: "正文需同时包含所有关键词，可再限定人物、章节与分类。",
  },
  {
    value: "any",
    label: "任一关键词",
    hint: "正文包含任意一个关键词即可命中，适合扩大范围。",
  },
  {
    value: "fuzzy",
    label: "模糊匹配",
    hint: "一至二字按规范化字面匹配，三至五字允许一次编辑，更长词允许两次。",
  },
  {
    value: "speaker",
    label: "人物发言",
    hint: "查找某位人物的发言，可再用关键词缩小范围。",
  },
  {
    value: "chapter",
    label: "双人同章",
    hint: "仅表示同章出现，可能先后出场。关键词限定人物甲的发言。",
  },
  {
    value: "unit",
    label: "双人同单元",
    hint: "同单元也可能分属互斥分支，不能据此推断互动。关键词限定人物甲的发言。",
  },
  {
    value: "mention",
    label: "人物提及",
    hint: "按甲的发言查找乙的署名或有依据的别名。字面提及需结合上下文核实。",
  },
];

function versionLabel(doc: DocumentInfo) {
  if (doc.version === "unknown") return "版本待核实";
  return (doc.confirmed ? "v" : "推定 v") + doc.version;
}

function labelOf(key: string) {
  return labels[key] ?? key;
}

async function request<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch("/api/" + path, { signal });
  if (!response.ok) {
    let detail = "";
    try {
      const body: unknown = await response.json();
      if (body && typeof body === "object" && "detail" in body) {
        const value = (body as { detail: unknown }).detail;
        if (typeof value === "string") detail = value;
        else if (Array.isArray(value)) {
          detail = value
            .map((item) =>
              item && typeof item === "object" && "msg" in item
                ? String((item as { msg: unknown }).msg)
                : "",
            )
            .filter(Boolean)
            .join("；");
        }
      }
    } catch {
      // Ignore non-JSON error bodies.
    }
    if (response.status === 409)
      throw new Error("资料已更新，请刷新页面后重试。");
    if (response.status === 404) throw new Error("未找到请求的资料。");
    throw new Error(
      detail ||
        (response.status === 422
          ? "检索条件无效，请检查输入。"
          : "读取失败，请确认本机服务已启动。"),
    );
  }
  return response.json() as Promise<T>;
}

function locationOf(record: Rec) {
  const entry = record.entry;
  return [
    record.title,
    entry.unit ? "单元 " + entry.unit : "",
    entry.section && entry.section !== record.title ? entry.section : "",
    entry.branch ? "分支 " + entry.branch : "",
    "L" + entry.line,
  ]
    .filter(Boolean)
    .join(" · ");
}

function withQuery(
  path: string,
  params: Record<string, string | number | undefined>,
) {
  const search = new URLSearchParams();
  for (const [key, raw] of Object.entries(params)) {
    if (raw === undefined) continue;
    const value = String(raw);
    if (!value) continue;
    if (key === "offset" && value === "0") continue;
    search.set(key, value);
  }
  const suffix = search.toString();
  return suffix ? path + "?" + suffix : path;
}

function Marked({
  body,
  start,
  end,
  className = "lib-mark",
}: {
  body: string;
  start: number;
  end: number;
  className?: string;
}) {
  const chars = Array.from(body);
  const from = Number.isFinite(start)
    ? Math.max(0, Math.min(chars.length, start))
    : 0;
  const to = Number.isFinite(end)
    ? Math.max(from, Math.min(chars.length, end))
    : from;
  if (to <= from) return <>{body}</>;
  return (
    <>
      {chars.slice(0, from).join("")}
      <mark className={className}>{chars.slice(from, to).join("")}</mark>
      {chars.slice(to).join("")}
    </>
  );
}

function findAllSpans(body: string, query: string): Span[] {
  if (!query) return [];
  const queryLength = Array.from(query).length;
  if (!queryLength) return [];
  const offsets = new Map<number, number>();
  let utf16 = 0;
  let codePoint = 0;
  for (const char of body) {
    offsets.set(utf16, codePoint);
    utf16 += char.length;
    codePoint += 1;
  }
  offsets.set(body.length, codePoint);
  const spans: Span[] = [];
  let from = 0;
  while (from <= body.length) {
    const index = body.indexOf(query, from);
    if (index < 0) break;
    const start = offsets.get(index) ?? 0;
    spans.push({ start, end: start + queryLength });
    from = index + query.length;
  }
  return spans;
}

function ReaderText({
  body,
  query,
  target,
  isTarget,
}: {
  body: string;
  query: string;
  target?: Span;
  isTarget: boolean;
}) {
  if (query) {
    const spans = findAllSpans(body, query);
    if (spans.length) {
      const chars = Array.from(body);
      const nodes: ReactNode[] = [];
      let cursor = 0;
      spans.forEach((span, index) => {
        if (span.start > cursor)
          nodes.push(chars.slice(cursor, span.start).join(""));
        nodes.push(
          <mark className="lib-search-mark" key={index}>
            {chars.slice(span.start, span.end).join("")}
          </mark>,
        );
        cursor = span.end;
      });
      if (cursor < chars.length) nodes.push(chars.slice(cursor).join(""));
      return <>{nodes}</>;
    }
  }
  if (isTarget && target) {
    const chars = Array.from(body);
    const start = Math.max(0, Math.min(chars.length, target.start));
    const end = Math.max(start, Math.min(chars.length, target.end));
    if (end > start) {
      return (
        <>
          {chars.slice(0, start).join("")}
          <mark className="lib-target-mark">
            {chars.slice(start, end).join("")}
          </mark>
          {chars.slice(end).join("")}
        </>
      );
    }
  }
  return <>{body}</>;
}

function PersonPicker({
  label,
  value,
  onChange,
  placeholder = "输入姓名或别名",
}: {
  label: string;
  value: Person | null;
  onChange: (person: Person | null) => void;
  placeholder?: string;
}) {
  const id = useId();
  const [text, setText] = useState("");
  const [people, setPeople] = useState<Person[]>([]);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [touched, setTouched] = useState(false);
  const abortRef = useRef<AbortController | null>(null);
  const timerRef = useRef<number | null>(null);
  const wrapRef = useRef<HTMLDivElement>(null);

  async function lookup(name: string) {
    abortRef.current?.abort();
    const ctl = new AbortController();
    abortRef.current = ctl;
    setBusy(true);
    setError("");
    try {
      const path = withQuery("people", { name: name.trim() || undefined });
      const data = await request<Person[]>(path, ctl.signal);
      if (!ctl.signal.aborted) {
        setPeople(data);
        setOpen(true);
      }
    } catch (err) {
      if (!ctl.signal.aborted) {
        setError((err as Error).message);
        setPeople([]);
        setOpen(true);
      }
    } finally {
      if (!ctl.signal.aborted) setBusy(false);
    }
  }

  function schedule(name: string) {
    if (timerRef.current !== null) window.clearTimeout(timerRef.current);
    abortRef.current?.abort();
    timerRef.current = window.setTimeout(() => {
      timerRef.current = null;
      void lookup(name);
    }, 180);
  }

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: MouseEvent) => {
      if (!wrapRef.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onPointerDown);
    return () => document.removeEventListener("mousedown", onPointerDown);
  }, [open]);

  useEffect(
    () => () => {
      abortRef.current?.abort();
      if (timerRef.current !== null) window.clearTimeout(timerRef.current);
    },
    [],
  );

  if (value) {
    return (
      <div className="lib-picker" ref={wrapRef}>
        <div className="lib-picker-selected">
          <div>
            <strong>{value.name}</strong>
            <small>
              {value.id} · {value.count} 条
            </small>
          </div>
          <button
            type="button"
            className="lib-icon-btn"
            aria-label={`清除${label}`}
            onClick={() => {
              abortRef.current?.abort();
              onChange(null);
              setText("");
              setPeople([]);
              setTouched(false);
              setOpen(false);
            }}
          >
            ×
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="lib-picker" ref={wrapRef}>
      <input
        id={id}
        className="lib-input"
        value={text}
        placeholder={placeholder}
        autoComplete="off"
        role="combobox"
        aria-expanded={open}
        aria-controls={`${id}-listbox`}
        aria-autocomplete="list"
        onFocus={() => {
          setOpen(true);
          if (text.trim()) schedule(text);
          else if (!people.length) void lookup("");
        }}
        onChange={(event) => {
          const next = event.target.value;
          setText(next);
          setTouched(true);
          setOpen(true);
          schedule(next);
        }}
        onKeyDown={(event) => {
          if (event.key === "Escape") setOpen(false);
        }}
      />
      {open && (
        <div className="lib-picker-menu" id={`${id}-listbox`} role="listbox">
          {busy ? (
            <div className="lib-picker-empty">
              <span className="lib-spinner" /> 正在查找人物…
            </div>
          ) : error ? (
            <div className="lib-picker-empty">{error}</div>
          ) : people.length === 0 ? (
            <div className="lib-picker-empty">
              {touched ? "未找到匹配的人物" : "输入姓名或别名开始查找"}
            </div>
          ) : (
            people.map((person) => (
              <button
                type="button"
                role="option"
                aria-selected={false}
                className="lib-picker-item"
                key={person.id}
                onClick={() => {
                  onChange(person);
                  setOpen(false);
                  setText("");
                  setTouched(false);
                }}
              >
                <strong>{person.name}</strong>
                <span>
                  {person.aliases.length
                    ? "别名：" + person.aliases.join("、") + " · "
                    : ""}
                  {person.count} 条 · {person.id}
                </span>
              </button>
            ))
          )}
        </div>
      )}
    </div>
  );
}

function HitCard({
  hit,
  onOpen,
}: {
  hit: ExploreHit;
  onOpen: (record: Rec, start: number, end: number) => void;
}) {
  const record = hit.record;
  const entry = record.entry;
  const related = hit.related;
  return (
    <article className="lib-hit">
      <div className="lib-hit-head">
        <span className="lib-badge">
          {entry.speaker || labelOf(entry.kind)}
        </span>
        {entry.speaker && (
          <span className="lib-badge muted">{labelOf(entry.kind)}</span>
        )}
        <span className="lib-hit-loc">{locationOf(record)}</span>
      </div>
      <p className="lib-hit-text">
        <Marked body={entry.body} start={hit.start} end={hit.end} />
      </p>
      {related && (
        <div className="lib-related">
          <span className="lib-related-label">
            共现原文 · {related.title} · L{related.entry.line}（不代表直接互动）
          </span>
          <p className="lib-related-text">
            {related.entry.speaker ? (
              <b>{related.entry.speaker}：</b>
            ) : null}
            {related.entry.body}
          </p>
          <div className="lib-related-actions">
            <span className="lib-related-loc">{locationOf(related)}</span>
            <button
              type="button"
              className="lib-link-btn"
              onClick={() => onOpen(related, 0, 0)}
            >
              定位相关原文
            </button>
          </div>
        </div>
      )}
      <div className="lib-hit-actions">
        <button
          type="button"
          className="lib-link-btn"
          onClick={() => onOpen(record, hit.start, hit.end)}
        >
          跳转原文 →
        </button>
      </div>
    </article>
  );
}

function ExplorePanel({
  catalog,
  coverage,
  seed,
  onOpen,
}: {
  catalog?: Catalog;
  coverage?: Coverage;
  seed?: ExploreSeed;
  onOpen: (record: Rec, start: number, end: number) => void;
}) {
  const [mode, setMode] = useState<ExploreMode>("all");
  const [q, setQ] = useState("");
  const [person, setPerson] = useState<Person | null>(null);
  const [other, setOther] = useState<Person | null>(null);
  const [document, setDocument] = useState("");
  const [categories, setCategories] = useState<string[]>([]);
  const [result, setResult] = useState<ExploreResponse>();
  const [submitted, setSubmitted] = useState<ExploreQuery | null>(null);
  const [offset, setOffset] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const abortRef = useRef<AbortController | null>(null);
  const resultsRef = useRef<HTMLDivElement>(null);

  const isTwoPerson = TWO_PERSON_MODES.includes(mode);
  const needsKeywords = KEYWORD_MODES.includes(mode);
  const currentMode = modes.find((item) => item.value === mode) ?? modes[0];
  const allCategories = useMemo(
    () => [
      ...new Set((catalog?.documents ?? []).map((item) => item.category)),
    ],
    [catalog],
  );

  function buildParams(query: ExploreQuery, nextOffset: number) {
    const params = new URLSearchParams();
    params.set("mode", query.mode);
    if (query.q.trim()) params.set("q", query.q.trim());
    if (query.person) params.set("person", query.person.id);
    if (TWO_PERSON_MODES.includes(query.mode) && query.other)
      params.set("other", query.other.id);
    if (query.document) params.set("document", query.document);
    if (query.categories.length)
      params.set("categories", query.categories.join(","));
    if (nextOffset > 0) params.set("offset", String(nextOffset));
    return params;
  }

  async function runSearch(
    query: ExploreQuery,
    nextOffset: number,
    scrollToResults = false,
  ) {
    abortRef.current?.abort();
    const ctl = new AbortController();
    abortRef.current = ctl;
    setBusy(true);
    setError("");
    if (nextOffset === 0) {
      setResult(undefined);
      setSubmitted(query);
    }
    try {
      const params = buildParams(query, nextOffset);
      if (catalog?.release) params.set("release", catalog.release);
      const data = await request<ExploreResponse>(
        "explore?" + params.toString(),
        ctl.signal,
      );
      if (ctl.signal.aborted) return;
      setResult(data);
      setOffset(nextOffset);
      if (scrollToResults) {
        window.requestAnimationFrame(() =>
          resultsRef.current?.scrollIntoView({
            behavior: "smooth",
            block: "start",
          }),
        );
      }
    } catch (err) {
      if (!ctl.signal.aborted) setError((err as Error).message);
    } finally {
      if (!ctl.signal.aborted) setBusy(false);
    }
  }

  useEffect(
    () => () => {
      abortRef.current?.abort();
    },
    [],
  );

  useEffect(() => {
    if (!seed) return;
    abortRef.current?.abort();
    setBusy(false);
    setError("");
    setMode(seed.mode);
    setQ("");
    setPerson(seed.person);
    setOther(null);
    setDocument("");
    setCategories([]);
    setResult(undefined);
    setOffset(0);
    const query: ExploreQuery = {
      mode: seed.mode,
      q: "",
      person: seed.person,
      other: null,
      document: "",
      categories: [],
    };
    if (seed.auto) {
      setSubmitted(query);
      void runSearch(query, 0);
    } else {
      setSubmitted(null);
    }
    // seed.nonce is the intentional trigger for a new preset.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [seed?.nonce]);

  function changeMode(next: ExploreMode) {
    setMode(next);
    setError("");
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const query: ExploreQuery = {
      mode,
      q,
      person,
      other: isTwoPerson ? other : null,
      document,
      categories,
    };
    if (keyWordMode(query.mode) && !query.q.trim()) {
      setError("请输入至少一个关键词。");
      return;
    }
    if (query.mode === "speaker" && !query.person) {
      setError("人物发言模式需要先选择一位人物。");
      return;
    }
    if (TWO_PERSON_MODES.includes(query.mode)) {
      if (!query.person || !query.other) {
        setError("该模式需要选择两位人物。");
        return;
      }
      if (query.person.id === query.other.id) {
        setError("请选择两位不同的人物。");
        return;
      }
    }
    void runSearch(query, 0);
  }

  function reset() {
    abortRef.current?.abort();
    setBusy(false);
    setMode("all");
    setQ("");
    setPerson(null);
    setOther(null);
    setDocument("");
    setCategories([]);
    setResult(undefined);
    setSubmitted(null);
    setOffset(0);
    setError("");
  }

  function pageTo(nextOffset: number) {
    if (!submitted || busy) return;
    void runSearch(submitted, Math.max(0, nextOffset), true);
  }

  const activeFilters: string[] = [];
  if (submitted) {
    if (submitted.q.trim()) activeFilters.push("关键词：" + submitted.q.trim());
    if (submitted.person)
      activeFilters.push(
        (submitted.mode === "speaker" ? "人物：" : "限定人物：") +
          submitted.person.name,
      );
    if (submitted.other) activeFilters.push("另一人物：" + submitted.other.name);
    const doc = catalog?.documents.find(
      (item) => item.key === submitted.document,
    );
    if (doc) activeFilters.push("章节：" + doc.title);
    if (submitted.categories.length)
      activeFilters.push(
        "分类：" +
          submitted.categories.map((item) => labelOf(item)).join("、"),
      );
  }
  const startIndex = result?.hits.length ? offset + 1 : 0;
  const endIndex = result ? offset + result.hits.length : 0;

  return (
    <div className="lib-explore">
      <form className="lib-form lib-search-card" onSubmit={submit}>
        <div>
          <span className="lib-field-label">检索方式</span>
          <div className="lib-mode-grid" role="group" aria-label="检索方式">
            {modes.map((item) => (
              <button
                type="button"
                key={item.value}
                className="lib-mode"
                aria-pressed={mode === item.value}
                onClick={() => changeMode(item.value)}
              >
                {item.label}
              </button>
            ))}
          </div>
          <p className="lib-mode-hint">{currentMode.hint}</p>
        </div>

        <div className="lib-field">
          <label className="lib-field-label" htmlFor="explore-keywords">
            {needsKeywords ? "关键词（空格分隔）" : "关键词（可选，空格分隔）"}
          </label>
          <input
            id="explore-keywords"
            className="lib-input"
            value={q}
            maxLength={256}
            placeholder={
              mode === "speaker"
                ? "可留空，查找该人物的全部发言"
                : mode === "fuzzy"
                  ? "输入记不清的原文词句"
                  : "例如：暴雨 灯塔"
            }
            onChange={(event) => setQ(event.target.value)}
          />
          <small className="lib-help">
            {needsKeywords
              ? "多个关键词用空格分开，区分大小写与标点。"
              : "留空时按人物关系查找；填写后可进一步缩小结果。"}
          </small>
        </div>

        {isTwoPerson ? (
          <div className="lib-field-row">
            <div className="lib-field">
              <span className="lib-field-label">人物甲（必选）</span>
              <PersonPicker
                label="人物甲"
                value={person}
                onChange={setPerson}
                placeholder="搜索人物甲姓名或别名"
              />
            </div>
            <div className="lib-field">
              <span className="lib-field-label">人物乙（必选）</span>
              <PersonPicker
                label="人物乙"
                value={other}
                onChange={setOther}
                placeholder="搜索人物乙姓名或别名"
              />
            </div>
          </div>
        ) : (
          <div className="lib-field">
            <span className="lib-field-label">
              {mode === "speaker" ? "发言人物（必选）" : "限定人物（可选）"}
            </span>
            <PersonPicker
              label={mode === "speaker" ? "发言人物" : "限定人物"}
              value={person}
              onChange={setPerson}
              placeholder={
                mode === "speaker"
                  ? "搜索发言人物姓名或别名"
                  : "可选：只看某位人物的发言"
              }
            />
          </div>
        )}

        <div className="lib-field-row">
          <div className="lib-field">
            <label className="lib-field-label" htmlFor="explore-document">
              限定章节（可选）
            </label>
            <select
              id="explore-document"
              className="lib-select"
              value={document}
              onChange={(event) => setDocument(event.target.value)}
            >
              <option value="">全部章节</option>
              {(catalog?.documents ?? []).map((item) => (
                <option key={item.key} value={item.key}>
                  {item.title} · {labelOf(item.category)}
                </option>
              ))}
            </select>
          </div>
          <div className="lib-field">
            <span className="lib-field-label">
              限定分类（可选，可多选）
            </span>
            {allCategories.length ? (
              <div
                className="lib-chipset"
                role="group"
                aria-label="限定分类"
              >
                {allCategories.map((category) => (
                  <label className="lib-chip-check" key={category}>
                    <input
                      type="checkbox"
                      checked={categories.includes(category)}
                      onChange={(event) =>
                        setCategories(
                          event.target.checked
                            ? [...categories, category]
                            : categories.filter((item) => item !== category),
                        )
                      }
                    />
                    <span>{labelOf(category)}</span>
                  </label>
                ))}
              </div>
            ) : (
              <small className="lib-help">目录载入后可筛选分类。</small>
            )}
          </div>
        </div>

        {coverage && coverage.missing.length > 0 && (
          <p className="lib-help lib-missing-inline">
            当前缺失类别：
            {coverage.missing.map((item) => labelOf(item)).join("、")}
            ，检索不会返回这些类别。
          </p>
        )}

        <div className="lib-form-actions">
          <button
            type="submit"
            className="lib-btn lib-btn-primary"
            disabled={busy}
          >
            {busy ? "检索中…" : "开始检索"}
          </button>
          <button
            type="button"
            className="lib-btn lib-btn-ghost"
            onClick={reset}
            disabled={busy}
          >
            清空条件
          </button>
          {!submitted && (
            <span className="lib-help">
              支持按人物、章节、分类组合筛选，每页显示 25 条。
            </span>
          )}
        </div>
      </form>

      {error && (
        <div className="lib-alert error" role="alert">
          {error}
        </div>
      )}

      {result && submitted && (
        <div className="lib-results" ref={resultsRef}>
          <div className="lib-results-head">
            <div>
              <h2 className="lib-results-title">检索结果</h2>
              <p className="lib-results-count">
                “{modes.find(item => item.value === result.mode)?.label}” · 共 {result.total} 处命中
                {result.hits.length > 0 &&
                  ` · 当前第 ${startIndex}–${endIndex} 条`}
              </p>
            </div>
            {result.total > PAGE_SIZE && (
              <span className="lib-badge muted">每页 {PAGE_SIZE} 条</span>
            )}
          </div>
          {activeFilters.length > 0 && (
            <div className="lib-active-filters">
              {activeFilters.map((item) => (
                <span className="lib-filter-tag" key={item}>
                  {item}
                </span>
              ))}
            </div>
          )}
          {result.hits.length === 0 ? (
            <div className="lib-empty">
              <strong>没有找到匹配的原文</strong>
              <p>试试更换关键词、切换检索方式，或放宽章节与分类范围。</p>
            </div>
          ) : (
            <div className="lib-hit-list">
              {result.hits.map((hit, index) => (
                <HitCard
                  key={
                    hit.record.atom +
                    ":" +
                    hit.start +
                    ":" +
                    index
                  }
                  hit={hit}
                  onOpen={onOpen}
                />
              ))}
            </div>
          )}
          {result.total > PAGE_SIZE && (
            <div className="lib-pagination">
              <button
                type="button"
                className="lib-btn lib-btn-ghost"
                disabled={busy || offset === 0}
                onClick={() => pageTo(offset - PAGE_SIZE)}
              >
                上一页
              </button>
              <span className="lib-page-status" role="status">
                第 {Math.floor(offset / PAGE_SIZE) + 1} /{" "}
                {Math.ceil(result.total / PAGE_SIZE)} 页 · 显示{" "}
                {startIndex}–{endIndex} 条
              </span>
              <button
                type="button"
                className="lib-btn lib-btn-ghost"
                disabled={busy || offset + PAGE_SIZE >= result.total}
                onClick={() => pageTo(offset + PAGE_SIZE)}
              >
                下一页
              </button>
            </div>
          )}
        </div>
      )}

      {!result && !error && !busy && (
        <div className="lib-empty lib-explore-empty">
          <strong>从一句话、一个人物或一段关系开始</strong>
          <p>
            输入关键词查找原文，或切换到“人物发言”“双人同章”等模式，
            组合章节与分类筛选；命中结果会高亮关键字，并可一键跳转到原文位置。
          </p>
        </div>
      )}
    </div>
  );
}

function keyWordMode(mode: ExploreMode) {
  return KEYWORD_MODES.includes(mode);
}

function ReaderPanel({
  catalog,
  selectedKey,
  onSelect,
  focus,
  onClearFocus,
}: {
  catalog?: Catalog;
  selectedKey: string;
  onSelect: (key: string) => void;
  focus?: ReaderFocus;
  onClearFocus: () => void;
}) {
  const [records, setRecords] = useState<Rec[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);
  const [unit, setUnit] = useState("");
  const [chapterQuery, setChapterQuery] = useState("");
  const [activeMatch, setActiveMatch] = useState(0);
  const bodyRef = useRef<HTMLDivElement>(null);
  const targetRef = useRef<HTMLDivElement>(null);
  const scrolledNonceRef = useRef<number>(-1);
  const focusResetRef = useRef<number>(-1);

  const groups = useMemo(() => {
    const map = new Map<string, DocumentInfo[]>();
    for (const doc of catalog?.documents ?? []) {
      const list = map.get(doc.category) ?? [];
      list.push(doc);
      map.set(doc.category, list);
    }
    return [...map.entries()];
  }, [catalog]);

  const selectedDoc = catalog?.documents.find((item) => item.key === selectedKey);

  useEffect(() => {
    setUnit("");
    setChapterQuery("");
    setActiveMatch(0);
    setRecords([]);
    setError("");
    scrolledNonceRef.current = -1;
    focusResetRef.current = -1;
    if (!selectedKey) {
      setBusy(false);
      return;
    }
    const ctl = new AbortController();
    setBusy(true);
    request<Rec[]>(withQuery("read/" + encodeURIComponent(selectedKey), {release: catalog?.release}), ctl.signal)
      .then((data) => {
        if (!ctl.signal.aborted) setRecords(data);
      })
      .catch((err) => {
        if (!ctl.signal.aborted) setError((err as Error).message);
      })
      .finally(() => {
        if (!ctl.signal.aborted) setBusy(false);
      });
    return () => ctl.abort();
  }, [selectedKey, reload, catalog?.release]);

  const units = useMemo(
    () => [
      ...new Set(
        records.map((record) => record.entry.unit).filter(Boolean),
      ),
    ],
    [records],
  );
  const visible = useMemo(
    () =>
      unit
        ? records.filter((record) => record.entry.unit === unit)
        : records,
    [records, unit],
  );
  const matchCount = useMemo(
    () =>
      chapterQuery
        ? visible.reduce(
            (total, record) =>
              total + findAllSpans(record.entry.body, chapterQuery).length,
            0,
          )
        : 0,
    [visible, chapterQuery],
  );

  const focusMatchesDoc =
    Boolean(focus) && focus?.record.document === selectedKey;

  useEffect(() => {
    if (!focus || focus.record.document !== selectedKey || !records.length)
      return;
    if (focusResetRef.current === focus.nonce) return;
    focusResetRef.current = focus.nonce;
    if (unit) setUnit("");
    if (chapterQuery) setChapterQuery("");
    if (activeMatch !== 0) setActiveMatch(0);
  }, [focus, selectedKey, records.length, unit, chapterQuery, activeMatch]);

  useEffect(() => {
    if (!focus || focus.record.document !== selectedKey) return;
    if (!records.length || unit || chapterQuery) return;
    if (!records.some((record) => record.atom === focus.record.atom)) return;
    if (scrolledNonceRef.current === focus.nonce) return;
    const timer = window.setTimeout(() => {
      if (!targetRef.current) return;
      scrolledNonceRef.current = focus.nonce;
      targetRef.current.scrollIntoView({
        behavior: "smooth",
        block: "center",
      });
    }, 100);
    return () => window.clearTimeout(timer);
  }, [focus, selectedKey, records, unit, chapterQuery]);

  useEffect(() => {
    if (activeMatch >= matchCount && activeMatch !== 0) setActiveMatch(0);
  }, [matchCount, activeMatch]);

  useEffect(() => {
    const container = bodyRef.current;
    if (!container) return;
    const marks = Array.from(
      container.querySelectorAll<HTMLElement>("mark.lib-search-mark"),
    );
    marks.forEach((mark, index) =>
      mark.classList.toggle("lib-search-current", index === activeMatch),
    );
    if (chapterQuery && marks.length) {
      const current = marks[Math.min(activeMatch, marks.length - 1)];
      current?.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }, [activeMatch, chapterQuery, unit, records]);

  function stepMatch(delta: number) {
    if (!matchCount) return;
    setActiveMatch((current) => (current + delta + matchCount) % matchCount);
  }

  const missingTarget =
    Boolean(focus) &&
    focus?.record.document === selectedKey &&
    !busy &&
    !error &&
    records.length > 0 &&
    !records.some((record) => record.atom === focus.record.atom);

  let lastUnit = "";
  let lastSection = "";

  return (
    <div className="lib-read-layout">
      <aside className="lib-doc-panel" aria-label="文档目录">
        <h2>文档目录</h2>
        {groups.length === 0 ? (
          <p className="lib-muted">暂无已收录文档。</p>
        ) : (
          <div className="lib-doc-groups">
            {groups.map(([category, docs]) => (
              <div className="lib-doc-group" key={category}>
                <h3>
                  <span>{labelOf(category)}</span>
                  <span>{docs.length}</span>
                </h3>
                {docs.map((doc) => (
                  <button
                    type="button"
                    key={doc.key}
                    className="lib-doc-btn"
                    aria-current={
                      doc.key === selectedKey ? "true" : undefined
                    }
                    onClick={() => onSelect(doc.key)}
                  >
                    <span>{doc.title}</span>
                    <small>
                      {versionLabel(doc)} · {doc.key}
                    </small>
                  </button>
                ))}
              </div>
            ))}
          </div>
        )}
      </aside>

      <section className="lib-reader" aria-label="原文阅读">
        {!selectedKey ? (
          <div className="lib-empty lib-reader-state">
            <strong>暂无可读文档</strong>
            <p>导入剧情资料后，可在这里连续阅读并搜索章节原文。</p>
          </div>
        ) : (
          <>
            <div className="lib-reader-head">
              <div className="lib-reader-title-row">
                <div>
                  <div className="lib-reader-meta">
                    {selectedDoc && (
                      <>
                        <span className="lib-badge">
                          {labelOf(selectedDoc.category)}
                        </span>
                        <span>
                          {versionLabel(selectedDoc)}
                        </span>
                      </>
                    )}
                    {selectedKey && !selectedDoc && (
                      <span className="lib-badge muted">章节 {selectedKey}</span>
                    )}
                  </div>
                  <h2>
                    {selectedDoc?.title || selectedKey || "原文阅读"}
                  </h2>
                  <p className="lib-reader-stats">
                    {busy
                      ? "正在读取章节…"
                      : `${records.length} 条记录 · ${units.length} 个单元`}
                  </p>
                </div>
                {selectedDoc?.basis && (
                  <details className="lib-doc-basis">
                    <summary>收录依据</summary>
                    <p>{selectedDoc.basis}</p>
                  </details>
                )}
              </div>

              <div className="lib-reader-tools">
                <label className="lib-field lib-unit-select">
                  <span className="lib-field-label">筛选单元</span>
                  <select
                    className="lib-select"
                    aria-label="筛选单元"
                    value={unit}
                    onChange={(event) => {
                      setUnit(event.target.value);
                      setActiveMatch(0);
                    }}
                  >
                    <option value="">全部单元</option>
                    {units.map((item) => (
                      <option key={item} value={item}>
                        单元 {item}
                      </option>
                    ))}
                  </select>
                </label>
                <div className="lib-chapter-search-wrap">
                  <span className="lib-field-label">章内搜索</span>
                  <div className="lib-chapter-search">
                    <input
                      className="lib-input"
                      aria-label="章内搜索"
                      value={chapterQuery}
                      placeholder="输入原文片段，区分标点…"
                      onChange={(event) => {
                        setChapterQuery(event.target.value);
                        setActiveMatch(0);
                      }}
                      onKeyDown={(event) => {
                        if (event.key === "Enter") {
                          event.preventDefault();
                          stepMatch(1);
                        }
                      }}
                    />
                    <button
                      type="button"
                      className="lib-link-btn lib-match-btn"
                      disabled={!matchCount}
                      onClick={() => stepMatch(-1)}
                      aria-label="上一处匹配"
                    >
                      上一处
                    </button>
                    <button
                      type="button"
                      className="lib-link-btn lib-match-btn"
                      disabled={!matchCount}
                      onClick={() => stepMatch(1)}
                      aria-label="下一处匹配"
                    >
                      下一处
                    </button>
                    <span className="lib-search-status" role="status">
                      {chapterQuery
                        ? matchCount
                          ? `${activeMatch + 1} / ${matchCount} 处`
                          : "无匹配"
                        : ""}
                    </span>
                  </div>
                </div>
              </div>

              {focusMatchesDoc && (
                <div className="lib-target-banner">
                  <span>
                    已定位原文：L{focus?.record.entry.line} ·{" "}
                    {focus?.record.entry.speaker ||
                      labelOf(focus?.record.entry.kind || "")}
                  </span>
                  <button
                    type="button"
                    className="lib-link-btn"
                    onClick={onClearFocus}
                  >
                    取消定位
                  </button>
                </div>
              )}
            </div>

            {error ? (
              <div className="lib-reader-state">
                <div className="lib-alert error" role="alert">
                  {error}
                  <button
                    type="button"
                    className="lib-link-btn"
                    onClick={() => setReload((value) => value + 1)}
                  >
                    重新载入
                  </button>
                </div>
              </div>
            ) : busy ? (
              <div className="lib-reader-state">
                <span className="lib-spinner" /> 正在载入原文…
              </div>
            ) : records.length === 0 ? (
              <div className="lib-reader-state lib-empty">
                <strong>本章暂无记录</strong>
                <p>当前资料可能不包含此章节的正文。</p>
              </div>
            ) : (
              <div className="lib-reader-body" ref={bodyRef}>
                {missingTarget && (
                  <div className="lib-alert warn">
                    未在当前章节中找到目标记录，可能资料已更新，已显示整章内容。
                  </div>
                )}
                {visible.length === 0 ? (
                  <div className="lib-empty">该单元暂无记录。</div>
                ) : (
                  visible.map((record) => {
                    const entry = record.entry;
                    const showUnit = entry.unit !== lastUnit;
                    const showSection = entry.section !== lastSection;
                    lastUnit = entry.unit;
                    lastSection = entry.section;
                    const isTarget =
                      Boolean(focus) &&
                      focus?.record.document === selectedKey &&
                      focus?.record.atom === record.atom;
                    return (
                      <div className="lib-line-block" key={record.atom}>
                        {showUnit && (
                          <h3 className="lib-unit-heading">
                            <span>单元</span>
                            {entry.unit || "—"}
                          </h3>
                        )}
                        {showSection &&
                          entry.section &&
                          entry.section !== record.title && (
                            <h4 className="lib-section-heading">
                              {entry.section}
                            </h4>
                          )}
                        <div
                          className={
                            isTarget
                              ? "lib-line lib-line-target"
                              : "lib-line"
                          }
                          ref={isTarget ? targetRef : undefined}
                        >
                          <div className="lib-line-meta">
                            <span className="lib-line-speaker">
                              {entry.speaker || labelOf(entry.kind)}
                            </span>
                            {entry.speaker && (
                              <span className="lib-line-kind">
                                {labelOf(entry.kind)}
                              </span>
                            )}
                            {entry.branch && (
                              <span className="lib-line-kind">
                                分支 {entry.branch}
                              </span>
                            )}
                            <span className="lib-line-no">
                              L{entry.line}
                            </span>
                          </div>
                          <div className="lib-line-body">
                            <ReaderText
                              body={entry.body}
                              query={chapterQuery}
                              isTarget={isTarget}
                              target={
                                isTarget && focus
                                  ? { start: focus.start, end: focus.end }
                                  : undefined
                              }
                            />
                          </div>
                        </div>
                      </div>
                    );
                  })
                )}
              </div>
            )}
          </>
        )}
      </section>
    </div>
  );
}

function PeoplePanel({
  onSpeak,
  onPair,
}: {
  onSpeak: (person: Person) => void;
  onPair: (person: Person) => void;
}) {
  const [input, setInput] = useState("");
  const [submitted, setSubmitted] = useState("");
  const [people, setPeople] = useState<Person[]>([]);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const abortRef = useRef<AbortController | null>(null);

  async function load(name: string) {
    abortRef.current?.abort();
    const ctl = new AbortController();
    abortRef.current = ctl;
    setBusy(true);
    setError("");
    try {
      const path = withQuery("people", { name: name.trim() || undefined });
      const data = await request<Person[]>(path, ctl.signal);
      if (!ctl.signal.aborted) setPeople(data);
    } catch (err) {
      if (!ctl.signal.aborted) {
        setError((err as Error).message);
        setPeople([]);
      }
    } finally {
      if (!ctl.signal.aborted) setBusy(false);
    }
  }

  useEffect(() => {
    void load("");
    return () => abortRef.current?.abort();
  }, []);

  return (
    <div className="lib-people">
      <div className="lib-section-head">
        <h2>人物索引</h2>
        <p>
          输入姓名或别名片段进行模糊查找，最多显示 100 位人物；可继续查看其发言或发起双人查找。
        </p>
      </div>
      <form
        className="lib-form lib-search-row"
        onSubmit={(event) => {
          event.preventDefault();
          const name = input.trim();
          setSubmitted(name);
          void load(name);
        }}
      >
        <input
          className="lib-input"
          aria-label="人物姓名或别名"
          value={input}
          maxLength={100}
          placeholder="输入模糊姓名或别名，例如：维尔汀"
          onChange={(event) => setInput(event.target.value)}
        />
        <button
          type="submit"
          className="lib-btn lib-btn-primary"
          disabled={busy}
        >
          {busy ? "查找中…" : "搜索人物"}
        </button>
      </form>
      <div className="lib-results-head">
        <p className="lib-results-count" role="status">
          {submitted ? `“${submitted}”的匹配结果` : "全部人物"} · 共{" "}
          {people.length} 位
          {people.length >= 100 ? "（已显示前 100 位，可输入更精确的姓名）" : ""}
        </p>
      </div>
      {error && (
        <div className="lib-alert error" role="alert">
          {error}
          <button
            type="button"
            className="lib-link-btn"
            onClick={() => void load(submitted)}
          >
            重试
          </button>
        </div>
      )}
      {busy ? (
        <div className="lib-empty">
          <span className="lib-spinner" /> 正在查找人物…
        </div>
      ) : people.length === 0 && !error ? (
        <div className="lib-empty">
          <strong>没有找到匹配的人物</strong>
          <p>换一个姓名片段或别名再试试。</p>
        </div>
      ) : (
        <div className="lib-people-grid">
          {people.map((person) => (
            <article className="lib-person-card" key={person.id}>
              <div className="lib-person-head">
                <h3>{person.name}</h3>
                <span className="lib-person-count">{person.count} 条</span>
              </div>
              <p>
                <strong>别名：</strong>
                {person.aliases.length ? person.aliases.join("、") : "暂无"}
              </p>
              <p className="lib-person-basis">
                <strong>依据：</strong>
                {person.basis || "未注明"} · ID {person.id}
              </p>
              <div className="lib-person-actions">
                <button
                  type="button"
                  className="lib-link-btn"
                  onClick={() => onSpeak(person)}
                >
                  查看发言
                </button>
                <button
                  type="button"
                  className="lib-link-btn"
                  onClick={() => onPair(person)}
                >
                  双人同章
                </button>
              </div>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}

function statusTone(key: string) {
  const lower = key.toLowerCase();
  if (
    lower.includes("missing") ||
    lower.includes("error") ||
    lower.includes("fail")
  )
    return "danger";
  if (
    lower.includes("partial") ||
    lower.includes("pending") ||
    lower.includes("infer") ||
    lower.includes("unknown") ||
    lower.includes("unconfirm")
  )
    return "warn";
  if (
    lower.includes("complete") ||
    lower.includes("ok") ||
    lower.includes("confirm") ||
    lower.includes("ready") ||
    lower.includes("available")
  )
    return "ok";
  return "";
}

function CoveragePanel({
  catalog,
  coverage,
  loading,
  error,
  onRetry,
  onRead,
}: {
  catalog?: Catalog;
  coverage?: Coverage;
  loading: boolean;
  error: string;
  onRetry: () => void;
  onRead: (key: string) => void;
}) {
  if (loading) {
    return (
      <div className="lib-empty">
        <span className="lib-spinner" /> 正在读取收录覆盖…
      </div>
    );
  }
  if (error) {
    return (
      <div className="lib-alert error" role="alert">
        {error}
        <button type="button" className="lib-link-btn" onClick={onRetry}>
          重试
        </button>
      </div>
    );
  }
  if (!coverage) {
    return (
      <div className="lib-empty">
        <strong>暂无覆盖信息</strong>
        <p>覆盖数据尚未返回。</p>
      </div>
    );
  }
  const countRows = Object.entries(coverage.counts);
  const statusRows = Object.entries(coverage.statuses);
  const maxCount = Math.max(1, ...countRows.map(([, value]) => value));
  const totalCount = countRows.reduce((sum, [, value]) => sum + value, 0);
  const docs = catalog?.documents ?? [];
  const docForCount = (key: string) =>
    docs.find((doc) => doc.key === key);

  return (
    <div className="lib-coverage">
      <div className="lib-section-head">
        <h2>收录覆盖</h2>
        <p>补充资料预期总量未知。待复核的人物修正共 {coverage.review} 条。</p>
      </div>

      <div
        className={
          coverage.missing.length
            ? "lib-alert warn"
            : "lib-alert lib-alert-ok"
        }
        role="status"
      >
        <div>
          <strong>
            {coverage.missing.length ? "缺失类别提示" : "已接入各类别，补充资料总量未知"}
          </strong>
          {coverage.missing.length ? (
            <>
              <p className="lib-alert-text">
                以下类别尚未出现在当前快照中，相关检索不会返回这些内容：
              </p>
              <div className="lib-missing-list">
                {coverage.missing.map((item) => (
                  <span className="lib-missing-chip" key={item}>
                    {labelOf(item)}
                    {labelOf(item) !== item && (
                      <small>{item}</small>
                    )}
                  </span>
                ))}
              </div>
            </>
          ) : (
            <p className="lib-alert-text">
              当前快照未报告缺失类别；仍可对照下方统计确认收录范围。
            </p>
          )}
        </div>
      </div>

      <div className="lib-cov-grid">
        <div className="lib-cov-card">
          <strong>{docs.length || "—"}</strong>
          <span>已收录文档</span>
        </div>
        <div className="lib-cov-card">
          <strong>{totalCount}</strong>
          <span>分类计数合计</span>
        </div>
        <div className="lib-cov-card">
          <strong>{coverage.missing.length}</strong>
          <span>缺失类别</span>
        </div>
        <div className="lib-cov-card lib-cov-source">
          <strong>{coverage.source || "—"}</strong>
          <span>数据来源</span>
        </div>
      </div>

      <div className="lib-cov-panel">
        <h3>分类计数</h3>
        {countRows.length === 0 ? (
          <p className="lib-muted">暂无分类计数。</p>
        ) : (
          <div className="lib-cov-bars">
            {countRows.map(([key, value]) => {
              const doc = docForCount(key);
              const label = doc ? doc.title : labelOf(key);
              const sub = doc
                ? `${labelOf(doc.category)} · v${doc.version}`
                : labelOf(key) !== key
                  ? key
                  : "";
              return (
                <div className="lib-cov-row" key={key}>
                  <span className="lib-cov-label">
                    {label}
                    {sub && <small>{sub}</small>}
                  </span>
                  <span
                    className="lib-cov-track"
                    aria-hidden="true"
                  >
                    <span
                      className="lib-cov-fill"
                      style={{
                        width: `${Math.max(
                          2,
                          Math.round((value / maxCount) * 100),
                        )}%`,
                      }}
                    />
                  </span>
                  <span className="lib-cov-num">{value}</span>
                </div>
              );
            })}
          </div>
        )}
      </div>

      <div className="lib-cov-panel">
        <h3>收录状态</h3>
        {statusRows.length === 0 ? (
          <p className="lib-muted">暂无状态数据。</p>
        ) : (
          <div className="lib-status-grid">
            {statusRows.map(([key, value]) => (
              <span
                className={`lib-status-pill ${statusTone(key)}`}
                key={key}
              >
                {labelOf(key)}
                <strong>{value}</strong>
              </span>
            ))}
          </div>
        )}
      </div>

      <div className="lib-cov-panel">
        <h3>已收录文档</h3>
        {docs.length === 0 ? (
          <p className="lib-muted">目录中暂无文档。</p>
        ) : (
          <div className="lib-cov-docs">
            {docs.map((doc) => (
              <div className="lib-cov-doc" key={doc.key}>
                <div className="lib-cov-doc-title">
                  <strong>{doc.title}</strong>
                  <span>
                    {labelOf(doc.category)} · {versionLabel(doc)}
                    {!doc.confirmed && " · 推定"} · {doc.key}
                  </span>
                </div>
                <span
                  className={
                    doc.confirmed
                      ? "lib-badge"
                      : "lib-badge muted"
                  }
                >
                  {doc.confirmed ? "版本已确认" : "版本推定"}
                </span>
                <button
                  type="button"
                  className="lib-link-btn"
                  onClick={() => onRead(doc.key)}
                >
                  阅读
                </button>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

export default function Library() {
  const [tab, setTab] = useState<LibraryTab>("explore");
  const [catalog, setCatalog] = useState<Catalog>();
  const [catalogError, setCatalogError] = useState("");
  const [catalogNonce, setCatalogNonce] = useState(0);
  const [coverage, setCoverage] = useState<Coverage>();
  const [coverageError, setCoverageError] = useState("");
  const [coverageLoading, setCoverageLoading] = useState(true);
  const [coverageNonce, setCoverageNonce] = useState(0);
  const [selectedDoc, setSelectedDoc] = useState("");
  const [focus, setFocus] = useState<ReaderFocus>();
  const [seed, setSeed] = useState<ExploreSeed>();
  const sequenceRef = useRef(0);

  useEffect(() => {
    const ctl = new AbortController();
    setCatalogError("");
    request<Catalog>("catalog", ctl.signal)
      .then((data) => {
        if (!ctl.signal.aborted) setCatalog(data);
      })
      .catch((err) => {
        if (!ctl.signal.aborted) setCatalogError((err as Error).message);
      });
    return () => ctl.abort();
  }, [catalogNonce]);

  useEffect(() => {
    const ctl = new AbortController();
    setCoverageLoading(true);
    setCoverageError("");
    request<Coverage>("coverage", ctl.signal)
      .then((data) => {
        if (!ctl.signal.aborted) setCoverage(data);
      })
      .catch((err) => {
        if (!ctl.signal.aborted) setCoverageError((err as Error).message);
      })
      .finally(() => {
        if (!ctl.signal.aborted) setCoverageLoading(false);
      });
    return () => ctl.abort();
  }, [coverageNonce]);

  useEffect(() => {
    if (!catalog?.documents.length) return;
    setSelectedDoc((current) => {
      if (current && catalog.documents.some((doc) => doc.key === current))
        return current;
      return catalog.documents[0].key;
    });
  }, [catalog]);

  const docs = catalog?.documents ?? [];
  const totalCount = coverage
    ? Object.entries(coverage.statuses).reduce((sum, [k,v]) => k==="variants"?sum:sum+v, 0)
    : undefined;

  function openRecord(record: Rec, start: number, end: number) {
    sequenceRef.current += 1;
    setSelectedDoc(record.document);
    setFocus({
      nonce: sequenceRef.current,
      record,
      start,
      end,
    });
    setTab("read");
  }

  function selectDoc(key: string) {
    setSelectedDoc(key);
    setFocus(undefined);
  }

  function readDoc(key: string) {
    setSelectedDoc(key);
    setFocus(undefined);
    setTab("read");
  }

  function usePerson(person: Person, mode: "speaker" | "chapter") {
    sequenceRef.current += 1;
    setSeed({
      nonce: sequenceRef.current,
      mode,
      person,
      auto: mode === "speaker",
    });
    setTab("explore");
  }

  const tabs: { id: LibraryTab; label: string; badge?: number; warn?: boolean }[] = [
    { id: "explore", label: "组合检索" },
    { id: "read", label: "文档阅读", badge: docs.length || undefined },
    {
      id: "people",
      label: "人物索引",
    },
    {
      id: "coverage",
      label: "收录覆盖",
      badge: coverage?.missing.length || undefined,
      warn: Boolean(coverage?.missing.length),
    },
  ];

  return (
    <main className="library">
      <div className="lib-hero">
        <div className="lib-hero-copy">
          <small className="lib-eyebrow">1999RAG V2 · 离线剧情资料库</small>
          <h1>剧情资料库</h1>
          <p className="lib-lede">
            离线翻阅已收录剧情，按人物、关键词、章节与分类组合检索；每条命中都会高亮关键词，并能直接跳回原文位置。
          </p>
        </div>
        <div className="lib-hero-stats" aria-label="资料概况">
          <div className="lib-stat">
            <strong>{catalog ? docs.length : "—"}</strong>
            <span>已收录文档</span>
          </div>
          <div className="lib-stat">
            <strong>{totalCount === undefined ? "—" : totalCount}</strong>
            <span>剧情单元</span>
          </div>
          <div className="lib-stat">
            <strong>
              {coverage ? coverage.missing.length : "—"}
            </strong>
            <span>缺失类别</span>
          </div>
        </div>
      </div>

      {catalogError && (
        <div className="lib-alert error" role="alert">
          目录读取失败：{catalogError}
          <button
            type="button"
            className="lib-link-btn"
            onClick={() => setCatalogNonce((value) => value + 1)}
          >
            重新读取
          </button>
        </div>
      )}

      {tab !== "coverage" &&
        coverage &&
        coverage.missing.length > 0 && (
          <div className="lib-alert warn" role="status">
            <div>
              <strong>缺失类别提示</strong>
              <p className="lib-alert-text">
                当前快照尚未包含：
                {coverage.missing.map((item) => labelOf(item)).join("、")}
                。相关检索不会返回这些类别。
              </p>
            </div>
            <button
              type="button"
              className="lib-link-btn"
              onClick={() => setTab("coverage")}
            >
              查看覆盖
            </button>
          </div>
        )}

      <nav className="lib-tabs" role="tablist" aria-label="资料库分区">
        {tabs.map((item) => (
          <button
            type="button"
            role="tab"
            key={item.id}
            id={`lib-tab-${item.id}`}
            className="lib-tab"
            aria-selected={tab === item.id}
            aria-controls={`lib-panel-${item.id}`}
            tabIndex={tab === item.id ? 0 : -1}
            onClick={() => setTab(item.id)}
            onKeyDown={(event) => {
              if (event.key !== "ArrowRight" && event.key !== "ArrowLeft")
                return;
              event.preventDefault();
              const index = tabs.findIndex((t) => t.id === tab);
              const delta = event.key === "ArrowRight" ? 1 : -1;
              const next =
                tabs[(index + delta + tabs.length) % tabs.length];
              setTab(next.id);
              document
                .getElementById(`lib-tab-${next.id}`)
                ?.focus();
            }}
          >
            {item.label}
            {item.badge !== undefined && (
              <span
                className={
                  item.warn
                    ? "lib-tab-badge warn"
                    : "lib-tab-badge"
                }
              >
                {item.badge}
              </span>
            )}
          </button>
        ))}
      </nav>

      <div className="lib-content">
        <section
          className="lib-panel"
          id="lib-panel-explore"
          role="tabpanel"
          aria-labelledby="lib-tab-explore"
          hidden={tab !== "explore"}
        >
          <ExplorePanel
            catalog={catalog}
            coverage={coverage}
            seed={seed}
            onOpen={openRecord}
          />
        </section>

        <section
          className="lib-panel"
          id="lib-panel-read"
          role="tabpanel"
          aria-labelledby="lib-tab-read"
          hidden={tab !== "read"}
        >
          <ReaderPanel
            catalog={catalog}
            selectedKey={selectedDoc}
            onSelect={selectDoc}
            focus={focus}
            onClearFocus={() => setFocus(undefined)}
          />
        </section>

        <section
          className="lib-panel"
          id="lib-panel-people"
          role="tabpanel"
          aria-labelledby="lib-tab-people"
          hidden={tab !== "people"}
        >
          <PeoplePanel
            onSpeak={(person) => usePerson(person, "speaker")}
            onPair={(person) => usePerson(person, "chapter")}
          />
        </section>

        <section
          className="lib-panel"
          id="lib-panel-coverage"
          role="tabpanel"
          aria-labelledby="lib-tab-coverage"
          hidden={tab !== "coverage"}
        >
          <CoveragePanel
            catalog={catalog}
            coverage={coverage}
            loading={coverageLoading}
            error={coverageError}
            onRetry={() => setCoverageNonce((value) => value + 1)}
            onRead={readDoc}
          />
        </section>
      </div>
    </main>
  );
}
