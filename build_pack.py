# -*- coding: utf-8 -*-
"""
Fetch LeetCode problems from a URL list via the public GraphQL API, then export
PDF and MOBI. PDFs use the same HTML/CSS as EPUB/MOBI, printed with Playwright
(headless Chromium).

Typical flow: ``python init_pack.py "My pack"`` -> edit ``URLs.txt`` ->
``python build_pack.py study-packs/my-pack``.

Writes ``{slug}.pdf``, ``{slug}.mobi``, and ``{slug}_preview.html`` into that folder.

Setup (once):

    python -m pip install -r requirements.txt
    python -m playwright install chromium

Optional MOBI: Calibre must provide ``ebook-convert`` on ``PATH`` (see README — MOBI setup).

Example:

    python build_pack.py study-packs/array-practice
    python build_pack.py study-packs/array-practice --with-code-snippets
    python build_pack.py study-packs/array-practice --with-code-snippets --code-lang cpp

After changing CSS or logic, rerun with the same folder path.

See ``question_links.txt`` for URL line syntax you can paste into ``URLs.txt``.
"""

from __future__ import annotations

import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import argparse
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Iterable

import requests
from bs4 import BeautifulSoup, Tag
from ebooklib import epub


GRAPHQL_URL = "https://leetcode.com/graphql"
SITE_ORIGIN = "https://leetcode.com"


def _resolve_base_dir(path: Path) -> Path:
    path = path.expanduser()
    return path.resolve() if path.is_absolute() else (Path.cwd() / path).resolve()


def sanitize_pack_slug(raw: str) -> str:
    """Filesystem-safe folder name (lowercase, hyphens)."""
    raw = raw.strip().lower()
    raw = re.sub(r"[^a-z0-9]+", "-", raw)
    raw = raw.strip("-")
    return raw if raw else "pack"


def resolve_pack_directory(
    pack_dir: Path | None,
    packs_root: Path,
    pack: str | None,
    links_path: Path,
) -> Path:
    """Directory for this bundle: explicit ``pack_dir`` or ``packs_root/<slug>/``."""
    if pack_dir is not None:
        d = _resolve_base_dir(pack_dir)
        d.mkdir(parents=True, exist_ok=True)
        return d
    root = _resolve_base_dir(packs_root)
    slug_source = (pack or "").strip() or links_path.stem
    slug = sanitize_pack_slug(slug_source)
    d = root / slug
    d.mkdir(parents=True, exist_ok=True)
    return d


def copy_links_into_pack(links_src: Path, pack_dir: Path) -> tuple[Path, bool]:
    """Copy the URL list beside artifacts unless it already lives in ``pack_dir``."""
    links_resolved = links_src.expanduser().resolve()
    pack_resolved = pack_dir.resolve()
    if links_resolved.parent == pack_resolved:
        return links_resolved, False
    dest = pack_resolved / links_src.name
    shutil.copy2(links_resolved, dest)
    return dest, True


def resolve_artifact_path(path: Path, pack_dir: Path) -> Path:
    """Bare filenames go under ``pack_dir``; absolute paths or paths with parents stay as given."""
    path = path.expanduser()
    if path.is_absolute():
        return path.resolve()
    if path.parent != Path("."):
        return (Path.cwd() / path).resolve()
    return (pack_dir / path.name).resolve()


def discover_links_file(pack_dir: Path) -> Path:
    preferred = pack_dir / "URLs.txt"
    if preferred.is_file():
        return preferred
    alt = pack_dir / "urls.txt"
    if alt.is_file():
        return alt
    matches = sorted(pack_dir.glob("*_URLS.txt"))
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        print(
            "Multiple *_URLS.txt files in pack; use URLs.txt or leave only one legacy file.",
            file=sys.stderr,
        )
        raise SystemExit(1)
    print(
        f"No URL list found in {pack_dir}. Expected URLs.txt (run init_pack.py).",
        file=sys.stderr,
    )
    raise SystemExit(1)


def default_book_title(pack_dir: Path) -> str:
    name = pack_dir.name.replace("-", " ").replace("_", " ").strip()
    if not name:
        return "LeetCode Problems"
    return name.title()


GRAPHQL_QUERY = """
query questionData($titleSlug: String!) {
  question(titleSlug: $titleSlug) {
    questionFrontendId
    title
    titleSlug
    difficulty
    content
    topicTags {
      name
    }
    codeSnippets {
      lang
      langSlug
      code
    }
  }
}
"""

# Shared by EPUB/MOBI and --html preview (edit here to change ebook appearance).
PROBLEM_STATEMENT_CSS = """
body {
  margin: 0;
  padding: 0.85rem 1.15rem 1.65rem;
  font-family: Georgia, 'Palatino Linotype', Palatino, serif;
  font-size: 0.97em;
  line-height: 1.36;
  color: #18181b;
  hyphens: auto;
  -webkit-hyphens: auto;
}
.problem-heading {
  margin: 0 0 0.72rem;
  padding-bottom: 0.48rem;
  border-bottom: 1px solid #e4e4e7;
}
.problem-heading-top {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  gap: 0.35rem 1rem;
}
h1.problem-title {
  font-family: system-ui, -apple-system, 'Segoe UI', sans-serif;
  font-size: 1.18rem;
  font-weight: 600;
  letter-spacing: -0.02em;
  line-height: 1.22;
  margin: 0;
  padding: 0;
  border: none;
  color: #1e293b;
  flex: 1 1 auto;
  min-width: min(100%, 10rem);
}
.problem-meta-column {
  flex: 0 1 auto;
  margin-inline-start: auto;
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  text-align: right;
  gap: 0.22rem;
  max-width: min(100%, 22rem);
}
.problem-source-line {
  margin: 0;
  width: 100%;
}
.problem-source-url {
  font-family: system-ui, -apple-system, 'Segoe UI', sans-serif;
  font-size: 0.72rem;
  font-weight: 450;
  color: #64748b;
  text-decoration: none;
  word-break: break-all;
}
.problem-source-url:hover {
  color: #2563eb;
  text-decoration: underline;
}
.meta {
  font-family: system-ui, -apple-system, 'Segoe UI', sans-serif;
  font-size: 0.74rem;
  color: #64748b;
  margin: 0;
  line-height: 1.32;
}
.meta-sep { color: #cbd5e1; }
.topics { font-weight: 450; color: #475569; }
.difficulty {
  display: inline-block;
  font-weight: 650;
  letter-spacing: 0.06em;
  font-size: 0.62rem;
  text-transform: uppercase;
  padding: 0.12rem 0.38rem;
  border-radius: 4px;
}
.difficulty-easy { background: #ecfdf5; color: #047857; }
.difficulty-medium { background: #fffbeb; color: #b45309; }
.difficulty-hard { background: #fef2f2; color: #b91c1c; }
.difficulty-unknown { background: #f4f4f5; color: #52525b; }
.statement { margin-top: 0.08rem; }
.statement p { margin: 0.28em 0; }
.statement p:first-child { margin-top: 0; }
.statement p:last-child { margin-bottom: 0; }
.statement ul, .statement ol {
  margin: 0.22em 0;
  padding-left: 1.25em;
}
.statement li { margin: 0.06em 0; }
.statement strong, .statement b { font-weight: 650; color: #0f172a; }
.statement code {
  font-family: ui-monospace, Consolas, monospace;
  font-size: 0.8em;
  background: #f4f4f5;
  padding: 0.1em 0.32em;
  border-radius: 3px;
}
.statement pre {
  white-space: pre-wrap;
  font-family: ui-monospace, Consolas, monospace;
  font-size: 0.76em;
  line-height: 1.28;
  background: #fafafa;
  border: 1px solid #e4e4e7;
  border-radius: 4px;
  padding: 0.36rem 0.48rem;
  margin: 0.32em 0;
}
.statement img {
  display: block;
  max-width: min(100%, 420px);
  max-height: 260px;
  width: auto;
  height: auto;
  object-fit: contain;
  margin: 0.32em 0;
}
.statement figure {
  margin: 0.32em 0;
  max-width: min(100%, 420px);
  text-align: left;
}
.statement figure img {
  margin: 0;
  max-width: 100%;
}
.statement > div {
  margin: 0.24em 0;
}
.code-templates {
  margin-top: 1rem;
  padding-top: 0.65rem;
  border-top: 1px solid #e8e8ef;
}
.snippet-context {
  font-family: system-ui, -apple-system, 'Segoe UI', sans-serif;
  font-size: 0.76rem;
  color: #64748b;
  margin: 0 0 0.75rem;
}
.templates-heading {
  font-family: system-ui, -apple-system, 'Segoe UI', sans-serif;
  font-size: 0.92rem;
  font-weight: 600;
  margin: 0 0 0.55rem;
  color: #1e293b;
}
.snippet-lang {
  font-family: system-ui, -apple-system, 'Segoe UI', sans-serif;
  font-size: 0.78rem;
  font-weight: 600;
  color: #475569;
  margin: 0.65rem 0 0.28rem;
}
.snippet-lang:first-of-type {
  margin-top: 0;
}
.snippet-code {
  white-space: pre-wrap;
  font-family: ui-monospace, Consolas, monospace;
  font-size: 0.74em;
  line-height: 1.3;
  background: #fafafa;
  border: 1px solid #e4e4e7;
  border-radius: 4px;
  padding: 0.42rem 0.52rem;
  margin: 0 0 0.35rem;
  overflow-wrap: anywhere;
}
.constraints-section {
  margin: 0.35rem 0 0.55rem;
  padding: 0.38rem 0 0.42rem;
  border-top: 1px solid #e8e8ef;
  border-bottom: 1px solid #ececf3;
}
.constraints-section p {
  margin: 0 0 0.22em;
}
.constraints-section ul,
.constraints-section ol {
  margin: 0.18em 0 0;
  padding-left: 1.2em;
}
.constraints-section li { margin: 0.05em 0; }
"""

# TOC + article chrome only for the browsable HTML preview (--html).
HTML_PREVIEW_CHROME_CSS = """
body { max-width: 44rem; margin: 0 auto; background: #fff; }
.preview-banner {
  font-family: system-ui, -apple-system, 'Segoe UI', sans-serif;
  font-size: 0.78rem;
  color: #475569;
  background: #f1f5f9;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  padding: 0.55rem 0.75rem;
  margin-bottom: 1.25rem;
  line-height: 1.45;
}
.preview-banner code {
  font-family: ui-monospace, Consolas, monospace;
  font-size: 0.85em;
  background: #fff;
  padding: 0.08em 0.28em;
  border-radius: 3px;
}
.preview-toc {
  font-family: system-ui, -apple-system, 'Segoe UI', sans-serif;
  font-size: 0.82rem;
  margin-bottom: 1.45rem;
  padding: 0.72rem 0.85rem;
  background: #fafafa;
  border: 1px solid #e4e4e7;
  border-radius: 8px;
}
.preview-toc h2 {
  font-size: 0.95rem;
  margin: 0 0 0.55rem;
  color: #334155;
  font-weight: 600;
}
.preview-toc ol { margin: 0; padding-left: 1.35rem; }
.preview-toc li { margin: 0.2em 0; }
.preview-toc a { color: #2563eb; text-decoration: none; }
.preview-toc a:hover { text-decoration: underline; }
article.problem {
  margin-bottom: 1.75rem;
  padding-bottom: 1.35rem;
  border-bottom: 1px solid #e4e4e7;
}
article.problem:last-child {
  border-bottom: none;
  margin-bottom: 0;
  padding-bottom: 0;
}
"""

# PDF via Playwright: print rules + cover (extends preview chrome / problem CSS).
PDF_PRINT_CSS = """
html {
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
body {
  max-width: none !important;
  padding-bottom: 1rem !important;
}
.pdf-cover {
  font-family: system-ui, -apple-system, 'Segoe UI', sans-serif;
  margin: 0 0 1.15rem;
  padding-bottom: 0.75rem;
  border-bottom: 2px solid #e2e8f0;
}
.pdf-cover h1 {
  font-size: 1.35rem;
  font-weight: 650;
  margin: 0 0 0.35rem;
  color: #0f172a;
  letter-spacing: -0.02em;
}
.pdf-cover-meta {
  margin: 0;
  font-size: 0.82rem;
  color: #64748b;
}
article.problem {
  page-break-before: always;
  break-before: page;
}
.problem-heading {
  page-break-after: avoid;
  break-after: avoid-page;
}
.statement pre,
.statement img,
.snippet-code {
  break-inside: avoid;
  page-break-inside: avoid;
}
"""


@dataclass
class CodeSnippet:
    lang: str
    lang_slug: str
    code: str


@dataclass
class Problem:
    frontend_id: str
    title: str
    slug: str
    difficulty: str
    topics: list[str]
    description_html: str
    code_snippets: list[CodeSnippet] = field(default_factory=list)


def slug_from_url(link: str) -> str | None:
    link = link.strip()
    if not link or link.startswith("#"):
        return None
    m = re.search(r"/problems/([^/?#]+)", link)
    return m.group(1) if m else None


def load_slugs(path: Path) -> list[str]:
    slugs: list[str] = []
    seen: set[str] = set()
    text = path.read_text(encoding="utf-8", errors="replace")
    for line in text.splitlines():
        s = slug_from_url(line)
        if s and s not in seen:
            seen.add(s)
            slugs.append(s)
    return slugs


def create_session() -> requests.Session:
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36"
            ),
            "Accept-Language": "en-US,en;q=0.9",
        }
    )
    session.get(SITE_ORIGIN, timeout=30)
    csrf = session.cookies.get("csrftoken")
    if csrf:
        session.headers["x-csrftoken"] = csrf
    return session


def fetch_problem(session: requests.Session, title_slug: str) -> Problem:
    payload = {
        "operationName": "questionData",
        "variables": {"titleSlug": title_slug},
        "query": GRAPHQL_QUERY,
    }
    headers = {
        "Content-Type": "application/json",
        "Referer": f"{SITE_ORIGIN}/problems/{title_slug}/",
    }
    resp = session.post(GRAPHQL_URL, json=payload, headers=headers, timeout=60)
    resp.raise_for_status()
    data = resp.json()
    if "errors" in data:
        raise RuntimeError(json.dumps(data["errors"], indent=2))
    q = data.get("data", {}).get("question")
    if not q:
        raise RuntimeError(f"No question data for slug: {title_slug}")
    topics = [t["name"] for t in q.get("topicTags") or []]
    snippets_raw = q.get("codeSnippets") or []
    code_snippets = [
        CodeSnippet(
            lang=str(row.get("lang") or ""),
            lang_slug=str(row.get("langSlug") or ""),
            code=str(row.get("code") or ""),
        )
        for row in snippets_raw
        if isinstance(row, dict)
    ]
    return Problem(
        frontend_id=str(q.get("questionFrontendId") or ""),
        title=q.get("title") or title_slug,
        slug=q.get("titleSlug") or title_slug,
        difficulty=q.get("difficulty") or "UNKNOWN",
        topics=topics,
        description_html=q.get("content") or "",
        code_snippets=code_snippets,
    )


def problem_title_line(p: Problem) -> str:
    return f"{p.frontend_id}. {p.title}" if p.frontend_id else p.title


def problem_canonical_url(p: Problem) -> str:
    return f"{SITE_ORIGIN}/problems/{p.slug}/"


def problem_url_display_text(p: Problem) -> str:
    """Human-readable URL path (no scheme) for the heading line."""
    return f"leetcode.com/problems/{p.slug}/"


def escaped_tab_title(name: str, file_kind: str) -> str:
    """Escaped <title> for browser tabs, PDF metadata, etc.; ``file_kind`` names the format."""
    return html.escape(f"{name} | {file_kind}")


def _is_blank_spacer_p(tag: Tag) -> bool:
    if tag.name != "p":
        return False
    return not tag.get_text(strip=True)


def _is_example_block_start(tag: Tag) -> bool:
    if tag.name != "p":
        return False
    s = tag.find("strong")
    if s is None:
        return False
    classes = s.get("class") or []
    if "example" in classes:
        return True
    return s.get_text(strip=True).startswith("Example")


def _is_constraints_heading(tag: Tag) -> bool:
    if tag.name != "p":
        return False
    s = tag.find("strong")
    if s is None:
        return False
    return s.get_text(strip=True).startswith("Constraints")


def _constraints_block_end(nodes: list[Tag], start: int) -> int:
    end = start + 1
    while end < len(nodes) and nodes[end].name in ("ul", "ol"):
        end += 1
    return end


def reorder_statement_html(fragment: str) -> str:
    """
    Remove empty spacer paragraphs and, when LeetCode orders Examples before Constraints,
    move the Constraints block immediately below the prose description (before Examples).
    Wrapped in ``<section class=\"constraints-section\">`` for styling.
    """
    soup = BeautifulSoup(f'<div id="lc-root">{fragment}</div>', "html.parser")
    root = soup.find(id="lc-root")
    if root is None:
        return fragment

    nodes = [c for c in root.children if isinstance(c, Tag)]
    nodes = [n for n in nodes if not _is_blank_spacer_p(n)]

    example_start = next((i for i, n in enumerate(nodes) if _is_example_block_start(n)), None)
    constraints_start = next(
        (i for i, n in enumerate(nodes) if _is_constraints_heading(n)), None
    )

    if (
        example_start is not None
        and constraints_start is not None
        and constraints_start > example_start
    ):
        constraints_end = _constraints_block_end(nodes, constraints_start)
        desc = nodes[:example_start]
        examples = nodes[example_start:constraints_start]
        cons = nodes[constraints_start:constraints_end]
        tail = nodes[constraints_end:]
        cons_wrapped = (
            '<section class="constraints-section">'
            + "".join(str(x) for x in cons)
            + "</section>"
        )
        return (
            "".join(str(x) for x in desc)
            + cons_wrapped
            + "".join(str(x) for x in examples)
            + "".join(str(x) for x in tail)
        )

    return "".join(str(x) for x in nodes)


def difficulty_css_class(difficulty: str) -> str:
    key = (difficulty or "").strip().upper()
    return {"EASY": "easy", "MEDIUM": "medium", "HARD": "hard"}.get(key, "unknown")


def epub_meta_html(p: Problem) -> str:
    diff_cls = difficulty_css_class(p.difficulty)
    safe_diff = html.escape(p.difficulty)
    parts = [
        f'<span class="difficulty difficulty-{diff_cls}">{safe_diff}</span>',
    ]
    if p.topics:
        topics_safe = html.escape(", ".join(p.topics))
        parts.append(f'<span class="topics">{topics_safe}</span>')
    inner = '<span class="meta-sep"> &middot; </span>'.join(parts)
    return f'<div class="meta">{inner}</div>'


def normalize_code_lang_slug(raw: str) -> str:
    return (raw or "").strip().lower()


def find_code_snippet(p: Problem, lang_slug: str) -> CodeSnippet | None:
    """Match LeetCode ``langSlug`` (e.g. ``python3``, ``cpp``). Case-insensitive."""
    want = normalize_code_lang_slug(lang_slug)
    if not want:
        return None
    for sn in p.code_snippets:
        if normalize_code_lang_slug(sn.lang_slug) == want:
            return sn
    if want == "python":
        for candidate in ("python3", "python"):
            for sn in p.code_snippets:
                if normalize_code_lang_slug(sn.lang_slug) == candidate:
                    return sn
    return None


def code_snippet_section_html(p: Problem, sn: CodeSnippet) -> str:
    """Single-language starter template below the statement (flows on the same page when it fits)."""
    label = sn.lang or sn.lang_slug or "Code"
    slug_disp = html.escape(normalize_code_lang_slug(sn.lang_slug) or "code")
    problem_line = html.escape(problem_title_line(p))
    head_id = f"templates-head-{p.slug}"
    parts = [
        '<section class="code-templates" '
        f'aria-labelledby="{html.escape(head_id, quote=True)}">',
        f'<h2 id="{html.escape(head_id, quote=True)}" class="templates-heading">Starter code</h2>',
        f'<p class="snippet-context">{problem_line} · {html.escape(label)} '
        f"(<code>{slug_disp}</code>)</p>",
        f'<pre class="snippet-code">{html.escape(sn.code)}</pre>',
        "</section>",
    ]
    return "\n".join(parts)


def problem_body_fragment_html(
    p: Problem,
    *,
    include_code_snippets: bool = False,
    code_lang: str = "python3",
) -> str:
    """HTML fragment matching EPUB chapter body (title + meta + statement)."""
    safe_title = html.escape(problem_title_line(p))
    href = html.escape(problem_canonical_url(p), quote=True)
    url_label = html.escape(problem_url_display_text(p))
    inner_html = reorder_statement_html(p.description_html)
    extra = ""
    if include_code_snippets:
        sn = find_code_snippet(p, code_lang)
        if sn is not None:
            extra = "\n" + code_snippet_section_html(p, sn)
    return "\n".join(
        [
            '<header class="problem-heading">',
            '<div class="problem-heading-top">',
            f'<h1 class="problem-title">{safe_title}</h1>',
            '<div class="problem-meta-column">',
            epub_meta_html(p),
            f'<div class="problem-source-line">'
            f'<a class="problem-source-url" href="{href}">{url_label}</a>'
            f"</div>",
            "</div>",
            "</div>",
            "</header>",
            f'<div class="statement">{inner_html}</div>',
        ]
    ) + extra


def _toc_and_articles_html(
    problems: list[Problem],
    *,
    include_code_snippets: bool = False,
    code_lang: str = "python3",
) -> tuple[str, str]:
    """Table-of-contents nav + concatenated <article> blocks (preview/PDF)."""
    toc_links: list[str] = []
    articles: list[str] = []
    for p in problems:
        title_line = problem_title_line(p)
        safe_anchor = html.escape(p.slug, quote=True)
        toc_links.append(f'<li><a href="#{safe_anchor}">{html.escape(title_line)}</a></li>')
        articles.append(
            f'<article id="{safe_anchor}" class="problem">\n'
            f"{problem_body_fragment_html(p, include_code_snippets=include_code_snippets, code_lang=code_lang)}\n"
            "</article>"
        )
    toc_block = (
        '<nav class="preview-toc" aria-labelledby="toc-head">\n'
        f'<h2 id="toc-head">Problems ({len(problems)})</h2>\n'
        "<ol>\n"
        + "\n".join(toc_links)
        + "\n</ol>\n</nav>"
    )
    return toc_block, "\n".join(articles)


def export_pdf(
    path: Path,
    problems: Iterable[Problem],
    book_title: str,
    *,
    include_code_snippets: bool = False,
    code_lang: str = "python3",
) -> None:
    """Render PDF from the same HTML/CSS as EPUB via headless Chromium."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError(
            "PDF generation requires Playwright. Run:\n"
            "  python -m pip install playwright\n"
            "  python -m playwright install chromium"
        ) from exc

    plist = list(problems)
    path.parent.mkdir(parents=True, exist_ok=True)
    toc_block, articles_html = _toc_and_articles_html(
        plist,
        include_code_snippets=include_code_snippets,
        code_lang=code_lang,
    )
    safe_book_title = html.escape(book_title)
    tab_title = escaped_tab_title(book_title, "PDF")
    cover = (
        '<header class="pdf-cover">\n'
        f"<h1>{safe_book_title}</h1>\n"
        f'<p class="pdf-cover-meta">{len(plist)} problem(s)</p>\n'
        "</header>"
    )
    doc = (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '<meta charset="utf-8"/>\n'
        f'<base href="{SITE_ORIGIN}/"/>\n'
        f"<title>{tab_title}</title>\n"
        "<style>\n"
        f"{PROBLEM_STATEMENT_CSS}\n"
        f"{HTML_PREVIEW_CHROME_CSS}\n"
        f"{PDF_PRINT_CSS}\n"
        "</style>\n"
        "</head>\n"
        "<body>\n"
        f"{cover}\n"
        f"{toc_block}\n"
        f"{articles_html}\n"
        "</body>\n</html>\n"
    )

    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page()
            page.set_content(doc, wait_until="load", timeout=120_000)
            page.wait_for_timeout(1000)
            page.pdf(
                path=str(path.resolve()),
                format="A4",
                print_background=True,
                margin={
                    "top": "14mm",
                    "bottom": "14mm",
                    "left": "16mm",
                    "right": "16mm",
                },
            )
        finally:
            browser.close()


def export_epub(
    path: Path,
    problems: list[Problem],
    book_title: str,
    *,
    include_code_snippets: bool = False,
    code_lang: str = "python3",
) -> None:
    book = epub.EpubBook()
    book.set_identifier("leetcode-export")
    book.set_title(f"{book_title} | EPUB")
    book.set_language("en")
    book.add_author("LeetCode (exported)")

    css = epub.EpubItem(
        uid="style_main",
        file_name="style/main.css",
        media_type="text/css",
        content=PROBLEM_STATEMENT_CSS,
    )
    book.add_item(css)

    chapters: list[epub.EpubHtml] = []
    toc: list = []

    for idx, p in enumerate(problems):
        title = problem_title_line(p)
        chapter_id = f"chap_{idx + 1:04d}_{p.slug}"
        filename = f"{chapter_id}.xhtml"

        body_html = problem_body_fragment_html(
            p,
            include_code_snippets=include_code_snippets,
            code_lang=code_lang,
        )

        # EpubHtml runs content through lxml; a Unicode string must not include an XML
        # encoding declaration (lxml raises and ebooklib then writes empty chapter files).
        # Body-only markup + title/link via EpubHtml API matches ebooklib's chapter template.
        chapter = epub.EpubHtml(title=title, file_name=f"text/{filename}", lang="en")
        chapter.content = body_html
        chapter.add_link(
            href="../style/main.css",
            rel="stylesheet",
            type="text/css",
        )

        book.add_item(chapter)
        chapters.append(chapter)
        toc.append(epub.Link(f"text/{filename}", title, chapter_id))

    book.toc = tuple(toc)
    book.add_item(epub.EpubNcx())
    book.spine = chapters

    epub.write_epub(str(path), book, {})


def export_html_preview(
    path: Path,
    problems: list[Problem],
    book_title: str,
    *,
    include_code_snippets: bool = False,
    code_lang: str = "python3",
) -> None:
    """
    Single-page HTML for browser review: embeds PROBLEM_STATEMENT_CSS (EPUB/MOBI parity)
    plus HTML_PREVIEW_CHROME_CSS (TOC + article separators only for this file).
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    toc_block, articles_joined = _toc_and_articles_html(
        problems,
        include_code_snippets=include_code_snippets,
        code_lang=code_lang,
    )

    tab_title = escaped_tab_title(book_title, "HTML preview")
    banner = (
        '<p class="preview-banner"><strong>Styling preview.</strong> '
        "Problem blocks use the same CSS as EPUB/MOBI (<code>PROBLEM_STATEMENT_CSS</code> "
        "in <code>build_pack.py</code>). Edit that constant, re-run with "
        "<code>--html PATH</code>, refresh the browser. TOC layout uses "
        "<code>HTML_PREVIEW_CHROME_CSS</code> (this page only).</p>"
    )
    doc = (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '<meta charset="utf-8"/>\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1"/>\n'
        f"<title>{tab_title}</title>\n"
        "<style>\n"
        f"{PROBLEM_STATEMENT_CSS}\n"
        f"{HTML_PREVIEW_CHROME_CSS}\n"
        "</style>\n"
        "</head>\n"
        "<body>\n"
        f"{banner}\n"
        f"{toc_block}\n"
        f"{articles_joined}\n"
        "</body>\n</html>\n"
    )
    path.write_text(doc, encoding="utf-8")


def try_epub_to_mobi(epub_path: Path, mobi_path: Path) -> bool:
    exe = shutil.which("ebook-convert")
    if not exe:
        return False
    cmd = [exe, str(epub_path), str(mobi_path)]
    subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return True


def warn_missing_code_snippets(problems: list[Problem], code_lang: str) -> None:
    lang = normalize_code_lang_slug(code_lang) or "python3"
    for p in problems:
        if find_code_snippet(p, lang) is not None:
            continue
        if not p.code_snippets:
            print(
                f"WARN {p.slug}: LeetCode returned no code snippets "
                "(starter section skipped).",
                file=sys.stderr,
            )
        else:
            available = ", ".join(
                sorted(
                    {
                        s.lang_slug
                        for s in p.code_snippets
                        if normalize_code_lang_slug(s.lang_slug)
                    }
                )
            )
            print(
                f"WARN {p.slug}: no starter for language {lang!r} "
                f"(try --code-lang …); available: {available}",
                file=sys.stderr,
            )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build PDF/EPUB/MOBI/HTML from a pack folder and URLs.txt."
    )
    parser.add_argument(
        "pack_directory",
        type=Path,
        help="Pack folder containing URLs.txt (see init_pack.py).",
    )
    parser.add_argument(
        "--with-code-snippets",
        action="store_true",
        help=(
            "Add starter code for one language below each problem's statement "
            "(see --code-lang; same printed page when space allows)."
        ),
    )
    parser.add_argument(
        "--code-lang",
        default="python3",
        metavar="SLUG",
        help=(
            "LeetCode editor language slug when using --with-code-snippets "
            "(default: %(default)s), e.g. cpp, java, javascript."
        ),
    )
    args_ns = parser.parse_args()
    code_lang = normalize_code_lang_slug(args_ns.code_lang) or "python3"

    pd = _resolve_base_dir(args_ns.pack_directory)
    if not pd.is_dir():
        print(f"Not a directory: {pd}", file=sys.stderr)
        return 1

    links_path = discover_links_file(pd)
    stem = sanitize_pack_slug(pd.name)
    args = SimpleNamespace(
        links=links_path,
        pack_dir=pd,
        packs_root=Path("study-packs"),
        pack=None,
        pdf=Path(f"{stem}.pdf"),
        mobi=Path(f"{stem}.mobi"),
        html=Path(f"{stem}_preview.html"),
        epub=None,
        book_title=default_book_title(pd),
        with_code_snippets=args_ns.with_code_snippets,
        code_lang=code_lang,
    )

    if not args.links.is_file():
        print(f"Links file not found: {args.links}", file=sys.stderr)
        return 1

    slugs = load_slugs(args.links)
    if not slugs:
        print("No problem URLs found in links file.", file=sys.stderr)
        return 1

    pack_dir = resolve_pack_directory(
        args.pack_dir, args.packs_root, args.pack, args.links
    )
    links_in_pack, copied_links = copy_links_into_pack(args.links, pack_dir)
    print(f"Study pack: {pack_dir}")
    if copied_links:
        print(f"Copied links file: {links_in_pack.name}")
    else:
        print(f"Links file (already in pack): {links_in_pack.name}")

    session = create_session()
    problems: list[Problem] = []
    for slug in slugs:
        try:
            problems.append(fetch_problem(session, slug))
            print(f"OK  {slug}")
        except Exception as exc:
            print(f"ERR {slug}: {exc}", file=sys.stderr)

    if not problems:
        print("No problems fetched successfully.", file=sys.stderr)
        return 1

    if args.with_code_snippets:
        warn_missing_code_snippets(problems, args.code_lang)

    pdf_path = resolve_artifact_path(args.pdf, pack_dir)
    mobi_path = resolve_artifact_path(args.mobi, pack_dir)
    html_path = (
        resolve_artifact_path(args.html, pack_dir) if args.html is not None else None
    )
    epub_disk_path = (
        resolve_artifact_path(args.epub, pack_dir) if args.epub is not None else None
    )

    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    mobi_path.parent.mkdir(parents=True, exist_ok=True)

    try:
        export_pdf(
            pdf_path,
            problems,
            args.book_title,
            include_code_snippets=args.with_code_snippets,
            code_lang=args.code_lang,
        )
        print(f"Wrote PDF:  {pdf_path}")
    except Exception as exc:
        print(
            f"PDF export failed (EPUB/MOBI still run): {exc}",
            file=sys.stderr,
        )

    if html_path is not None:
        html_path.parent.mkdir(parents=True, exist_ok=True)
        export_html_preview(
            html_path,
            problems,
            args.book_title,
            include_code_snippets=args.with_code_snippets,
            code_lang=args.code_lang,
        )
        print(f"Wrote HTML: {html_path}")

    epub_path: Path
    temp_epub: Path | None = None
    if epub_disk_path is not None:
        epub_path = epub_disk_path
        epub_path.parent.mkdir(parents=True, exist_ok=True)
    else:
        fd, tmp_name = tempfile.mkstemp(suffix=".epub", prefix="build_pack_")
        os.close(fd)
        temp_epub = Path(tmp_name)
        epub_path = temp_epub

    export_epub(
        epub_path,
        problems,
        args.book_title,
        include_code_snippets=args.with_code_snippets,
        code_lang=args.code_lang,
    )
    if epub_disk_path is not None:
        print(f"Wrote EPUB: {epub_path}")

    if try_epub_to_mobi(epub_path, mobi_path):
        print(f"Wrote MOBI: {mobi_path}")
        if temp_epub is not None:
            temp_epub.unlink(missing_ok=True)
    else:
        msg = (
            "MOBI not generated: Calibre's `ebook-convert` was not found on PATH.\n"
            "Install Calibre, then run:\n"
            f'  ebook-convert "{epub_path}" "{mobi_path}"'
        )
        print(msg, file=sys.stderr)
        if temp_epub is not None:
            print(
                f"(temporary EPUB left at {epub_path}; run ebook-convert manually)",
                file=sys.stderr,
            )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
