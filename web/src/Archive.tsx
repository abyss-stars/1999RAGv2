import { useEffect, useState } from "react";
import type { components } from "./api/generated/schema";
import "./archive.css";

type Health = components["schemas"]["Health"];
type Sample = components["schemas"]["Sample"];

export default function Archive() {
  const [text, setText] = useState("");
  const [query, setQuery] = useState("");
  const [health, setHealth] = useState<Health>();
  const [rows, setRows] = useState<Sample[]>([]);
  const [state, setState] = useState<"loading"|"ready"|"error">("loading");
  const [attempt, retry] = useState(0);
  useEffect(() => {
    const ctl = new AbortController();
    async function read<T>(path: string): Promise<T> {
      const r = await fetch(path, {signal: ctl.signal});
      if (!r.ok) throw Error();
      return r.json();
    }
    setState("loading");
    Promise.all([read<Health>("/api/health"), read<Sample[]>("/api/samples?q="+encodeURIComponent(query))])
      .then(([info, items]) => {
        if (ctl.signal.aborted) return;
        setHealth(info); setRows(items); setState("ready");
      }).catch(() => { if (!ctl.signal.aborted) setState("error"); });
    return () => ctl.abort();
  }, [query, attempt]);
  return <main>
    <header><b>◈　1999RAG <small>V2</small></b><span>本机档案　/　M0</span></header>
    <section>
      <div className="seal" aria-hidden="true">✴</div>
      <small>ARCHIVE　 /　 001</small>
      <h1>灯塔值夜簿</h1>
      <p>离线检索演示 · 以下为虚构样例，未接入游戏原文。</p>
      <form onSubmit={e=>{e.preventDefault(); setQuery(text.trim()); retry(attempt+1)}}>
        <input value={text} onChange={e=>setText(e.target.value)} placeholder="搜索台词，例如「灯」" maxLength={256} aria-label="搜索台词"/>
        <button>检索</button>
      </form>
    </section>
    <div role="status">{state==="loading"?"正在读取…":state==="error"?"读取失败，请检查服务后重新检索":<>
      <nav><span>{query?"匹配 "+rows.length+" 条":"全部 "+health?.sample_count+" 条"}</span>
      {query && <button onClick={()=>{setText("");setQuery("")}}>查看全部</button>}</nav>
      {!rows.length && <p>没有找到包含“{query}”的台词。</p>}
      {rows.map(r=><article key={r.id}><small>0{r.id}</small><strong>{r.speaker}</strong>
        <div>{query ? r.body.split(query).map((part,i)=><span key={i}>{i>0 && <mark>{query}</mark>}{part}</span>) : r.body}</div></article>)}
    </>}</div>
  </main>
}
