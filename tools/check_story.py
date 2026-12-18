"""Offline audit of two pinned zh-CN editions. Keep output outside the source tree."""

import hashlib
import io
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path
from urllib.parse import unquote

ROOT = "readable/story_reader_linked/zh-CN/"
OLD = "f6e18439f0aae81d74c3d9a8a9a80b7bcae53c08"


def check(value, where):
    if not value:
        raise ValueError(where)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def units(text):
    headings = list(re.finditer(r"^## (\d+) · (.+)$", text, re.MULTILINE))
    ids = [m[1] for m in headings]
    toc = re.findall(r"\(#episode-(\d+)\)", text)
    check(ids == toc and len(ids) == len(set(ids)), "TOC mismatch")
    anchors = re.findall(r'<a id="episode-([^"]+)"></a>', text)
    linked = []
    result = {}
    groups = list(re.finditer(r'(?:^<a id="episode-\d+"></a>\n)+(?=## \d+ · )', text, re.MULTILINE))
    for i, (group, m) in enumerate(zip(groups, headings, strict=True)):
        keys = re.findall(r"episode-(\d+)", group[0])
        check(group.end() == m.start() and keys[-1] == m[1], m[1])
        linked.extend(keys)
        body = text[m.end() : groups[i + 1].start() if i + 1 < len(groups) else len(text)]
        body = body.split("<!-- reading-navigation:start")[0].strip()
        check(body, m[1])
        blocks = re.findall(
            "<!-- reader-body:start -->(.*?)<!-- reader-body:end -->", body, re.DOTALL
        )
        check(
            len(blocks)
            == body.count("<!-- reader-body:start -->")
            == body.count("<!-- reader-body:end -->")
            <= 1,
            m[1],
        )
        primary = blocks[0].strip() if blocks else body
        check(primary, m[1])
        status = "reader" if blocks else "legacy"
        if primary == "> 来源未提供独立剧情正文。":
            status = "missing"
        elif primary.startswith("> 本节为分组标题"):
            status = "group"
        elif not re.sub(r"^> .*|^---", "", primary, flags=re.MULTILINE).strip():
            status = "metadata"
        elif not re.sub(r"COMBAT ONLY|COMBAT:|[\s*]", "", primary):
            status = "combat"
        result[m[1]] = {
            "title": m[2],
            "aliases": keys[:-1],
            "position": i,
            "section": digest(body.encode()),
            "status": status,
        }
    check(anchors == linked, "unbound anchor")
    return result


def audit(files, meta):
    index = files["README.md"].decode()
    chapters = {}
    episodes = {}
    seen = set()
    paths = {"README.md"}
    counts = {}
    for row in index.splitlines():
        if not row.startswith("- ["):
            continue
        match = re.fullmatch(r"- \[(\d+) · (.+)\]\((.+\.md)\) — (.+)", row)
        check(match, row)
        key, name, url, tail = match.groups()
        path = unquote(url)
        check(path not in paths and key not in chapters, path)
        paths.add(path)
        raw = files[path]
        t = raw.decode().replace("\r\n", "\n")
        check(t.splitlines()[0] == f"# {key} · {name}", path)
        items = units(t)
        trails = t.count("\n### 小径 · ")
        pair = [len(items), trails]
        check(pair == list(map(int, re.findall(r"\d+", tail))), path)
        check(
            pair
            == list(map(int, re.findall(r"^- (?:剧情单元|小径)：\x60(\d+)\x60", t, re.MULTILINE))),
            path,
        )
        for marker in ("reader-body", "client-body", "reading-navigation"):
            flags = re.findall("<!-- " + marker + ":(start|end) -->", t)
            check(flags == ["start", "end"] * (len(flags) // 2), path)
        for eid, item in items.items():
            for anchor in [eid, *item["aliases"]]:
                check(anchor not in seen, anchor)
                seen.add(anchor)
            episodes[eid] = dict(chapter=key, **item)
        cat = path.split("/")[0]
        totals = counts.setdefault(cat, [0, 0, 0])
        for i, v in enumerate([1, *pair]):
            totals[i] += v
        chapters[key] = {
            "path": path,
            "title": name,
            "sha256": digest(raw),
            "episodes": list(items),
            "trails": trails,
        }
    check(paths == files.keys(), paths ^ files.keys())
    expected = [len(chapters), len(episodes), sum(x["trails"] for x in chapters.values())]
    check(expected == [meta[k] for k in ("chapters", "episodes", "trails")], expected)
    header = index.split("\n## ")[0].replace(",", "")
    stated = re.findall(r"(\d+)(?: 章| 个剧情单元| 条小径)", header) or re.findall(
        r"：\x60(\d+)\x60", header
    )
    check(expected == list(map(int, stated)), stated)
    return {
        "counts": counts,
        "totals": expected,
        "anchors": len(seen),
        "chapters": chapters,
        "episodes": episodes,
    }


def compare(a, b):
    shared = a.keys() & b.keys()
    return {
        "added": sorted(b.keys() - a.keys()),
        "removed": sorted(a.keys() - b.keys()),
        "changes": {
            k: [f for f in a[k] if a[k][f] != b[k][f]] for k in sorted(shared) if a[k] != b[k]
        },
    }


def run(base, new, lock=False):
    def git(*args):
        return subprocess.check_output(["git", "-C", base / "story.git", *args])

    check(re.fullmatch("[0-9a-f]{40}", new), new)
    git("merge-base", "--is-ancestor", OLD, new)
    reports = []
    for sha in (OLD, new):
        with zipfile.ZipFile(io.BytesIO(git("archive", "--format=zip", sha, ROOT))) as archive:
            files = {
                x[len(ROOT) :]: archive.read(x) for x in archive.namelist() if not x.endswith("/")
            }
        validation = git("show", sha + ":readable/story_reader_linked/validation.json")
        v = json.loads(validation)
        meta = (
            v["editions"]["zh-CN"]
            if "editions" in v
            else next(x for x in v["locales"] if x["locale"] == "zh-CN")
        )
        r = audit(files, meta)
        r.update(
            commit=sha,
            format=v["format"],
            validation=digest(validation),
            index=digest(files["README.md"]),
            version=meta.get("version_baseline"),
        )
        root = base / "snapshots" / sha / ROOT
        for path, data in files.items():
            target = root / path
            check(target.resolve().is_relative_to(root.resolve()), path)
            if not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            check(target.read_bytes() == data, path)
        check(
            {x.relative_to(root).as_posix() for x in root.rglob("*") if x.is_file()}
            == files.keys(),
            root,
        )
        print(sha, r["counts"], r["totals"], r["anchors"])
        reports.append(r)
    out = base / "baselines" / new
    out.mkdir(parents=True, exist_ok=True)
    pair = dict(
        m1=OLD,
        m2=new,
        root=ROOT,
        **{k: compare(reports[0][k], reports[1][k]) for k in ("chapters", "episodes")},
    )
    for name, data in zip(["m1", "m2", "pair"], [*reports, pair], strict=True):
        (out / (name + ".json")).write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8"
        )
    if lock:
        metadata = git("show", OLD + ":exports/chapter_metadata.json")
        manifest = out / "m2.json"
        info = {
            "source": "https://github.com/VioletWilde/Reverse1999-Story-Compendium.git",
            "commit": new,
            "manifest": manifest.relative_to(base).as_posix(),
            "sha256": digest(manifest.read_bytes()),
        }
        for path, raw in (
            (base / "legacy-metadata.json", metadata),
            (base / "m2.lock.json", json.dumps(info, indent=2).encode()),
        ):
            if path.exists():
                check(
                    json.loads(raw) == json.loads(path.read_bytes()),
                    f"Existing baseline differs: {path}",
                )
            else:
                path.write_bytes(raw)


if __name__ == "__main__":
    run(Path(sys.argv[1]), sys.argv[2], sys.argv[3:] == ["--lock"])
