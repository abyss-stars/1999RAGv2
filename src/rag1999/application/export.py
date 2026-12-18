import csv
import json
from html import escape
from io import StringIO

from rag1999.application.retrieval import Result
from rag1999.domain.scope import Scope


def render(result: Result, q: str, scope: Scope, fmt: str) -> str:
    filters = json.dumps(vars(scope), ensure_ascii=False)
    out = StringIO()
    writer = csv.writer(out)
    if fmt == "csv":
        writer.writerow(
            [
                "release",
                "query",
                "scope",
                "total",
                "document",
                "title",
                "version",
                "confirmed",
                "basis",
                "unit",
                "section",
                "branch",
                "line",
                "atom",
                "revision",
                "start_cp",
                "end_cp",
                "kind",
                "speaker",
                "body",
            ]
        )
    else:
        out.write(f"# 原文查证 · {result.total} 次命中\n\n")
        out.write(f"快照 {result.release}\n\n<pre>{escape(q)}\n{escape(filters)}</pre>\n")
    for h in result.hits:
        r = h.record
        e = r.entry
        if fmt == "csv":
            values = [
                result.release,
                q,
                filters,
                result.total,
                r.document,
                r.title,
                r.version,
                r.confirmed,
                r.basis,
                e.unit,
                e.section,
                e.branch,
                e.line,
                r.atom,
                r.revision,
                h.start,
                h.end,
                e.kind,
                e.speaker,
                e.body,
            ]
            writer.writerow(
                [
                    "'" + v
                    if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@"))
                    else v
                    for v in values
                ]
            )
        else:
            location = f"{r.document} {r.title} · {r.version} ({r.basis}) · {e.unit} {e.section} / {e.branch} · L{e.line}"
            out.write(f"\n## {escape(location)}\n\n{r.atom} / {r.revision} [{h.start},{h.end})\n\n")
            out.write(f"<pre>{escape(e.speaker or e.kind)}\n{escape(e.body)}</pre>\n")
    return out.getvalue()
