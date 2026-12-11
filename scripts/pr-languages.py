#!/usr/bin/env python3
"""Языки по вкладу в смерженные PR: строки additions+deletions в файлах PR.

Использование:
    python3 scripts/pr-languages.py [--user mxshooter] [--json] [--top 0]

Требует авторизованный gh CLI (gh auth status).
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
from collections import defaultdict

EXT = {
    ".go": "Go", ".py": "Python", ".ts": "TypeScript", ".tsx": "TypeScript",
    ".js": "JavaScript", ".jsx": "JavaScript", ".mjs": "JavaScript",
    ".rs": "Rust", ".c": "C", ".h": "C", ".cc": "C++", ".cpp": "C++",
    ".cxx": "C++", ".hpp": "C++", ".hh": "C++", ".kt": "Kotlin",
    ".kts": "Kotlin", ".java": "Java", ".swift": "Swift", ".m": "Objective-C",
    ".mm": "Objective-C", ".sh": "Shell", ".bash": "Shell", ".zsh": "Shell",
    ".yml": "YAML", ".yaml": "YAML", ".json": "JSON", ".md": "Markdown",
    ".html": "HTML", ".css": "CSS", ".scss": "SCSS", ".groovy": "Groovy",
    ".rb": "Ruby", ".php": "PHP", ".cs": "C#", ".lua": "Lua", ".sql": "SQL",
    ".pl": "Perl", ".pm": "Perl", ".ps1": "PowerShell", ".ex": "Elixir",
    ".exs": "Elixir", ".erl": "Erlang", ".scala": "Scala", ".dart": "Dart",
    ".zig": "Zig", ".nim": "Nim", ".vue": "Vue", ".svelte": "Svelte",
    ".uc": "UnrealScript", ".txt": "Text", ".toml": "TOML",
    ".ini": "INI", ".cfg": "INI", ".cmake": "CMake", ".nix": "Nix",
    ".dockerfile": "Dockerfile", ".proto": "Protocol Buffers",
    ".gradle": "Gradle", ".xml": "XML", ".s": "Assembly", ".asm": "Assembly",
}

NAMES = {
    "Dockerfile": "Dockerfile", "Makefile": "Makefile",
    "CMakeLists.txt": "CMake", "Rakefile": "Ruby", "Gemfile": "Ruby",
}

SKIP = (
    "package-lock.json", "yarn.lock", "poetry.lock", "Cargo.lock",
    "go.sum", "Pipfile.lock", "composer.lock",
)

GENERATED_PATHS = ("vendor/", "node_modules/", "dist/", "build/", "*.min.js")


def gh(path, *args):
    cmd = ["gh", "api", path, *args]
    out = subprocess.run(cmd, capture_output=True, text=True)
    if out.returncode != 0:
        raise RuntimeError(f"gh api {path} failed: {out.stderr.strip()}")
    return out.stdout


def gh_paginate(path, key=None):
    data = json.loads(gh(path, "--paginate"))
    if key is None:
        return data
    items = []
    for page in data if isinstance(data, list) else [data]:
        items.extend(page.get(key, []) if isinstance(page, dict) else [])
    return items


def language_of(filename):
    base = os.path.basename(filename)
    if base in NAMES:
        return NAMES[base]
    _, ext = os.path.splitext(base)
    return EXT.get(ext.lower())


def search_merged(user):
    page, out = 1, []
    while True:
        raw = gh(
            "-X", "GET", "search/issues",
            "-f", f"q=author:{user} is:pr is:merged",
            "-f", "sort=updated", "-f", "order=desc",
            "-f", "per_page=100", "-f", f"page={page}",
        )
        data = json.loads(raw)
        out.extend(data["items"])
        if len(data["items"]) < 100:
            break
        page += 1
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", default=os.environ.get("GITHUB_USER") or "mxshooter")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--markdown", action="store_true", help="таблица для README")
    ap.add_argument("--collapse", action="store_true",
                    help="обернуть таблицу в <details> (свёрнутый блок для README)")
    ap.add_argument("--top", type=int, default=0, help="0 = все языки")
    ap.add_argument("--details", action="store_true", help="печать разбивки по репо")
    ap.add_argument("--exclude-own", action="store_true",
                    help="не учитывать PR в собственные репозитории (свои форки)")
    args = ap.parse_args()

    if not shutil.which("gh"):
        sys.exit("нужен gh CLI: https://cli.github.com")

    prs = search_merged(args.user)
    lines = defaultdict(int)
    per_repo = defaultdict(lambda: defaultdict(int))
    files_seen = 0
    used_prs = 0

    skipped_own = 0
    for pr in prs:
        repo = pr["repository_url"].split("/repos/")[-1]
        if args.exclude_own and repo.split("/")[0].lower() == args.user.lower():
            skipped_own += 1
            continue
        number = pr["number"]
        try:
            pages = json.loads(gh(
                f"repos/{repo}/pulls/{number}/files?per_page=100",
                "--paginate", "--slurp",
            ))
        except RuntimeError:
            continue
        files = []
        for page in pages if isinstance(pages, list) else [pages]:
            files.extend(page if isinstance(page, list) else [page])
        used_prs += 1
        for f in files:
            name = f.get("filename", "")
            if any(s in name for s in SKIP) or any(p.strip("*") in name for p in GENERATED_PATHS):
                continue
            lang = language_of(name)
            if not lang:
                continue
            weight = (f.get("additions") or 0) + (f.get("deletions") or 0)
            if not weight:
                continue
            lines[lang] += weight
            per_repo[repo][lang] += weight
            files_seen += 1

    total = sum(lines.values())
    ranked = sorted(lines.items(), key=lambda kv: kv[1], reverse=True)
    if args.top:
        ranked = ranked[: args.top]

    if args.markdown or args.collapse:
        table = ["| Language | Share | Lines |", "|:--|--:|--:|"]
        for lang, n in ranked:
            share = n / total * 100 if total else 0
            table.append(f"| {lang} | {share:.1f}% | {n} |")

        repos = len(per_repo)
        pr_word = "PR" if used_prs == 1 else "PRs"
        repo_word = "repo" if repos == 1 else "repos"
        summary = f"{used_prs} {pr_word} in {repos} {repo_word} · {total} lines changed"

        if args.collapse:
            print("<details>")
            print(f"<summary><b>Languages by contribution</b> — {summary}</summary>")
            print()
            print("\n".join(table))
            print()
            print("</details>")
        else:
            print("\n".join(table))
            print()
            print(f"_{summary}_")
        return

    if args.json:
        print(json.dumps({
            "user": args.user,
            "merged_prs": used_prs,
            "files": files_seen,
            "changed_lines": total,
            "languages": [{"language": l, "lines": n, "share": round(n / total * 100, 1) if total else 0}
                          for l, n in ranked],
        }, ensure_ascii=False, indent=2))
        return

    scope = "чужие репозитории" if args.exclude_own else "все репозитории"
    print(f"{args.user}: {len(prs)} смерженных PR ({scope}), "
          f"{files_seen} файлов, {total} строк\n")
    if args.exclude_own and skipped_own:
        print(f"пропущено PR в свои репозитории: {skipped_own}\n")
    width = max((len(l) for l, _ in ranked), default=0)
    for lang, n in ranked:
        share = n / total * 100 if total else 0
        bar = "█" * max(1, round(share / 3))
        print(f"{lang:<{width}}  {share:5.1f}%  {n:>7}  {bar}")

    if args.details:
        print("\nпо репозиториям:")
        for repo, langs in sorted(per_repo.items(), key=lambda kv: -sum(kv[1].values())):
            top = ", ".join(f"{l} {v}" for l, v in sorted(langs.items(), key=lambda kv: -kv[1])[:3])
            print(f"  {repo}: {sum(langs.values())} строк ({top})")


if __name__ == "__main__":
    main()
