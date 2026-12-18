"""Check the offline lock before publishing a full release."""

import argparse
import json
from pathlib import Path

from rag1999.application.identity import align
from rag1999.bootstrap import library
from rag1999.domain.people import replay
from rag1999.games.reverse1999.edition import COMMIT, Edition
from rag1999.games.reverse1999.supplements import Structured, Wiki, collect


def build(base, output=None, publish=False):
    source = Edition(base)
    root = base / "supplements"
    docs = collect([source, Wiki(root / "wiki"), Structured(root / "export")])
    path = base / "people.json"
    decisions = json.loads(path.read_bytes()) if path.exists() else []
    report = {
        "source": COMMIT,
        "chapters": source.report,
        "statuses": source.statuses,
        "decisions": replay(docs, decisions),
        "supplements": [d.key for d in docs if d.key not in source.report],
    }
    if output:
        output.mkdir(exist_ok=True, parents=True)
        (output / "report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8"
        )
        with (output / "rows.jsonl").open("w", encoding="utf8") as f:
            for d in docs:
                for e in d.entries:
                    print(
                        json.dumps([d.key, e.unit, e.line, e.speaker, e.body], ensure_ascii=False),
                        file=f,
                    )
    print(len(docs), sum(len(d.entries) for d in docs), source.statuses)
    if publish:
        print(library().publish(docs, COMMIT, align, report=report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("base", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    build(args.base, args.output, args.publish)
