#!/usr/bin/env python3
"""Generate architecture.html from architecture.md for presentation."""

from __future__ import annotations

import html
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MD_PATH = ROOT / "architecture.md"
OUT_PATH = ROOT / "architecture.html"


def architecture_diagram_embed() -> str:
    return """<div class="arch-visual-embed">
  <div class="arch-visual-embed__bar">
    <span>Interactive system architecture — boxes, ports, and data flows</span>
    <a href="architecture-diagram.html" target="_blank" rel="noopener" class="btn btn--primary arch-visual-embed__open">Open full screen</a>
  </div>
  <iframe
    src="architecture-diagram.html"
    title="LLM Monitoring POC architecture diagram"
    class="arch-visual-embed__frame"
    loading="lazy"
  ></iframe>
</div>"""


def slugify(text: str) -> str:
    text = re.sub(r"`([^`]+)`", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"[^a-z0-9\s-]", "", text.lower())
    return re.sub(r"\s+", "-", text.strip())[:80]


def inline_md(text: str) -> str:
    text = html.escape(text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    text = re.sub(
        r"\[([^\]]+)\]\(([^)]+)\)",
        r'<a href="\2" class="link">\1</a>',
        text,
    )
    return text


def parse_table(lines: list[str], start: int) -> tuple[str, int]:
    rows: list[list[str]] = []
    i = start
    while i < len(lines) and lines[i].strip().startswith("|"):
        row = [c.strip() for c in lines[i].strip().strip("|").split("|")]
        rows.append(row)
        i += 1
    if len(rows) < 2:
        return "", start

    header = rows[0]
    sep = len(rows) > 1 and all(re.match(r"^[-:]+$", c.strip()) for c in rows[1])
    body_rows = rows[2:] if sep else rows[1:]

    out = ['<div class="table-wrap"><table>']
    out.append("<thead><tr>" + "".join(f"<th>{inline_md(c)}</th>" for c in header) + "</tr></thead>")
    out.append("<tbody>")
    for row in body_rows:
        cells = row + [""] * (len(header) - len(row))
        out.append("<tr>" + "".join(f"<td>{inline_md(c)}</td>" for c in cells[: len(header)]) + "</tr>")
    out.append("</tbody></table></div>")
    return "\n".join(out), i


def parse_markdown(md: str) -> str:
    lines = md.splitlines()
    parts: list[str] = []
    i = 0
    in_code = False
    code_lang = ""
    code_buf: list[str] = []

    while i < len(lines):
        line = lines[i]

        if in_code:
            if line.strip() == "```":
                content = "\n".join(code_buf)
                if code_lang == "mermaid":
                    parts.append(f'<div class="mermaid-wrap"><pre class="mermaid">{html.escape(content)}</pre></div>')
                elif "CLIENTS / USERS" in content and "PROMETHEUS" in content:
                    parts.append(architecture_diagram_embed())
                elif code_lang == "text" or not code_lang:
                    parts.append(f'<pre class="ascii-diagram">{html.escape(content)}</pre>')
                else:
                    parts.append(f'<pre class="code-block"><code class="lang-{code_lang}">{html.escape(content)}</code></pre>')
                in_code = False
                code_buf = []
                code_lang = ""
            else:
                code_buf.append(line)
            i += 1
            continue

        if line.strip().startswith("```"):
            in_code = True
            code_lang = line.strip()[3:].strip()
            i += 1
            continue

        if line.startswith("# "):
            sid = slugify(line[2:])
            parts.append(f'<section id="{sid}" class="doc-section hero-section"><h1>{inline_md(line[2:])}</h1>')
            i += 1
            continue

        if line.startswith("## "):
            sid = slugify(line[3:])
            parts.append(f'</section><section id="{sid}" class="doc-section"><h2>{inline_md(line[3:])}</h2>')
            i += 1
            continue

        if line.startswith("### "):
            sid = slugify(line[4:])
            parts.append(f'<h3 id="{sid}">{inline_md(line[4:])}</h3>')
            i += 1
            continue

        if line.startswith("#### "):
            sid = slugify(line[5:])
            parts.append(f'<h4 id="{sid}">{inline_md(line[5:])}</h4>')
            i += 1
            continue

        if line.strip().startswith("|"):
            table_html, i = parse_table(lines, i)
            parts.append(table_html)
            continue

        if line.strip() == "---":
            parts.append('<hr class="divider" />')
            i += 1
            continue

        if not line.strip():
            i += 1
            continue

        if re.match(r"^[-*] ", line):
            ul: list[str] = ["<ul>"]
            while i < len(lines) and re.match(r"^[-*] ", lines[i]):
                ul.append(f"<li>{inline_md(lines[i][2:].strip())}</li>")
                i += 1
            ul.append("</ul>")
            parts.append("\n".join(ul))
            continue

        if re.match(r"^\d+\. ", line):
            ol: list[str] = ["<ol>"]
            while i < len(lines) and re.match(r"^\d+\. ", lines[i]):
                ol.append(f"<li>{inline_md(re.sub(r'^\d+\.\s*', '', lines[i]))}</li>")
                i += 1
            ol.append("</ol>")
            parts.append("\n".join(ol))
            continue

        parts.append(f"<p>{inline_md(line)}</p>")
        i += 1

    if in_code and code_buf:
        content = "\n".join(code_buf)
        parts.append(f'<pre class="code-block"><code>{html.escape(content)}</code></pre>')

    parts.append("</section>")
    return "\n".join(parts)


def build_nav(md: str) -> str:
    items: list[str] = []
    for line in md.splitlines():
        if line.startswith("## "):
            title = re.sub(r"`([^`]+)`", r"\1", line[3:])
            title = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", title)
            sid = slugify(line[3:])
            items.append(f'<a href="#{sid}" class="nav-link">{html.escape(title)}</a>')
        elif line.startswith("### "):
            title = re.sub(r"`([^`]+)`", r"\1", line[4:])
            sid = slugify(line[4:])
            items.append(f'<a href="#{sid}" class="nav-link nav-link--sub">{html.escape(title)}</a>')
    return "\n".join(items)


HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en" data-theme="dark">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>LLM Monitoring POC — Architecture</title>
  <link rel="icon" href="nse-portal/assets/nse-icon.svg" type="image/svg+xml" />
  <script src="https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.min.js"></script>
  <style>
    :root {{
      --page-bg: #0b0e14;
      --surface: #161922;
      --surface-2: #1c2030;
      --border: #2a3042;
      --text: #e8eaef;
      --text-muted: #9aa3b5;
      --accent: #2dd4bf;
      --accent-purple: #6b4fd4;
      --accent-orange: #f58220;
      --header-h: 64px;
      --nav-w: 280px;
      --radius: 12px;
      --shadow: 0 8px 32px rgba(0, 0, 0, 0.35);
    }}

    html[data-theme="light"] {{
      --page-bg: #f4f6fb;
      --surface: #ffffff;
      --surface-2: #eef1f7;
      --border: #d8deea;
      --text: #1a1f36;
      --text-muted: #5c6478;
      --accent: #3c348b;
      --accent-purple: #3c348b;
      --shadow: 0 4px 24px rgba(60, 52, 139, 0.08);
    }}

    * {{ box-sizing: border-box; }}
    html {{ scroll-behavior: smooth; }}
    body {{
      margin: 0;
      font-family: "Segoe UI", system-ui, -apple-system, sans-serif;
      background: var(--page-bg);
      color: var(--text);
      line-height: 1.6;
    }}

    .topbar {{
      position: fixed;
      top: 0; left: 0; right: 0;
      height: var(--header-h);
      background: var(--surface);
      border-bottom: 1px solid var(--border);
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding: 0 1.5rem;
      z-index: 100;
      box-shadow: var(--shadow);
    }}

    .topbar__brand {{
      display: flex;
      align-items: center;
      gap: 0.75rem;
      font-weight: 700;
      font-size: 1.05rem;
      color: var(--accent);
    }}

    .topbar__brand img {{ height: 32px; }}

    .topbar__actions {{
      display: flex;
      gap: 0.5rem;
      align-items: center;
    }}

    .btn {{
      border: 1px solid var(--border);
      background: var(--surface-2);
      color: var(--text);
      padding: 0.4rem 0.85rem;
      border-radius: 8px;
      cursor: pointer;
      font-size: 0.85rem;
      transition: background 0.15s, border-color 0.15s;
    }}

    .btn:hover {{ border-color: var(--accent); }}
    .btn--primary {{
      background: linear-gradient(135deg, var(--accent-purple), #3d2f8a);
      color: #fff;
      border: none;
    }}

  html[data-theme="light"] .btn--primary {{
      background: linear-gradient(135deg, #6b4fd4, #3c348b);
    }}

    .layout {{
      display: flex;
      padding-top: var(--header-h);
      min-height: 100vh;
    }}

    .sidebar {{
      position: fixed;
      top: var(--header-h);
      left: 0;
      width: var(--nav-w);
      height: calc(100vh - var(--header-h));
      overflow-y: auto;
      background: var(--surface);
      border-right: 1px solid var(--border);
      padding: 1rem 0.75rem 2rem;
    }}

    .sidebar__title {{
      font-size: 0.7rem;
      text-transform: uppercase;
      letter-spacing: 0.08em;
      color: var(--text-muted);
      padding: 0 0.75rem 0.5rem;
      margin: 0;
    }}

    .nav-link {{
      display: block;
      padding: 0.45rem 0.75rem;
      color: var(--text-muted);
      text-decoration: none;
      font-size: 0.88rem;
      border-radius: 8px;
      border-left: 3px solid transparent;
      transition: all 0.15s;
    }}

    .nav-link:hover, .nav-link.is-active {{
      color: var(--text);
      background: var(--surface-2);
      border-left-color: var(--accent-orange);
    }}

    .nav-link--sub {{
      padding-left: 1.25rem;
      font-size: 0.82rem;
    }}

    .content {{
      margin-left: var(--nav-w);
      flex: 1;
      max-width: 1100px;
      padding: 2rem 2.5rem 4rem;
    }}

    .hero-section h1 {{
      font-size: 2.25rem;
      margin: 0 0 1rem;
      background: linear-gradient(135deg, var(--accent-purple), var(--accent-orange));
      -webkit-background-clip: text;
      -webkit-text-fill-color: transparent;
      background-clip: text;
    }}

    html[data-theme="dark"] .hero-section h1 {{
      background: linear-gradient(135deg, #2dd4bf, #6b4fd4);
      -webkit-background-clip: text;
      background-clip: text;
    }}

    .doc-section {{
      margin-bottom: 3rem;
      scroll-margin-top: calc(var(--header-h) + 1rem);
    }}

    h2 {{
      font-size: 1.65rem;
      margin: 0 0 1rem;
      padding-bottom: 0.5rem;
      border-bottom: 2px solid var(--border);
      color: var(--accent);
    }}

    html[data-theme="light"] h2 {{ color: var(--accent-purple); }}

    h3 {{
      font-size: 1.2rem;
      margin: 1.75rem 0 0.75rem;
      color: var(--text);
    }}

    h4 {{
      font-size: 1rem;
      margin: 1.25rem 0 0.5rem;
      color: var(--text-muted);
    }}

    p {{ margin: 0.75rem 0; }}
    strong {{ color: var(--text); }}

    .link {{
      color: var(--accent-orange);
      text-decoration: none;
    }}

    html[data-theme="dark"] .link {{ color: #2dd4bf; }}
    .link:hover {{ text-decoration: underline; }}

    code {{
      font-family: "Cascadia Code", "Fira Code", Consolas, monospace;
      font-size: 0.88em;
      background: var(--surface-2);
      padding: 0.15em 0.4em;
      border-radius: 4px;
      border: 1px solid var(--border);
    }}

    .table-wrap {{
      overflow-x: auto;
      margin: 1rem 0 1.5rem;
      border-radius: var(--radius);
      border: 1px solid var(--border);
      box-shadow: var(--shadow);
    }}

    table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 0.9rem;
      background: var(--surface);
    }}

    th {{
      text-align: left;
      padding: 0.75rem 1rem;
      background: var(--surface-2);
      color: var(--accent);
      font-weight: 600;
      border-bottom: 2px solid var(--border);
      white-space: nowrap;
    }}

    html[data-theme="light"] th {{ color: var(--accent-purple); }}

    td {{
      padding: 0.65rem 1rem;
      border-bottom: 1px solid var(--border);
      vertical-align: top;
    }}

    tr:hover td {{ background: rgba(107, 79, 212, 0.06); }}

    .ascii-diagram, .code-block {{
      background: #0d1117;
      color: #c9d1d9;
      padding: 1.25rem;
      border-radius: var(--radius);
      overflow-x: auto;
      font-family: "Cascadia Code", Consolas, monospace;
      font-size: 0.72rem;
      line-height: 1.35;
      border: 1px solid var(--border);
      margin: 1rem 0 1.5rem;
      box-shadow: var(--shadow);
    }}

    html[data-theme="light"] .ascii-diagram,
    html[data-theme="light"] .code-block {{
      background: #f6f8fa;
      color: #24292f;
    }}

    .arch-visual-embed {{
      margin: 1.25rem 0 1.75rem;
      border-radius: var(--radius);
      border: 1px solid var(--border);
      overflow: hidden;
      box-shadow: var(--shadow);
      background: var(--surface);
    }}

    .arch-visual-embed__bar {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 1rem;
      padding: 0.65rem 1rem;
      background: var(--surface-2);
      border-bottom: 1px solid var(--border);
      font-size: 0.85rem;
      color: var(--text-muted);
    }}

    .arch-visual-embed__open {{
      text-decoration: none;
      white-space: nowrap;
      flex-shrink: 0;
    }}

    .arch-visual-embed__frame {{
      display: block;
      width: 100%;
      height: 1180px;
      border: none;
      background: var(--page-bg);
    }}

    .mermaid-wrap {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 1.5rem;
      margin: 1.25rem 0 1.75rem;
      overflow-x: auto;
      box-shadow: var(--shadow);
    }}

    .mermaid {{ background: transparent !important; }}

    .divider {{
      border: none;
      border-top: 1px solid var(--border);
      margin: 2rem 0;
    }}

    ul, ol {{
      margin: 0.75rem 0;
      padding-left: 1.5rem;
    }}

    li {{ margin: 0.35rem 0; }}

    .stack-badge {{
      display: inline-block;
      background: linear-gradient(135deg, var(--accent-purple), var(--accent-orange));
      color: #fff;
      padding: 0.2rem 0.6rem;
      border-radius: 6px;
      font-size: 0.8rem;
      font-weight: 600;
      margin-right: 0.35rem;
    }}

    .presentation-mode .sidebar {{ display: none; }}
    .presentation-mode .content {{
      margin-left: 0;
      max-width: 100%;
      padding: 2rem 4rem;
    }}

    .presentation-mode .doc-section {{
      min-height: calc(100vh - var(--header-h) - 4rem);
      display: flex;
      flex-direction: column;
      justify-content: flex-start;
      page-break-after: always;
    }}

    @media print {{
      .topbar, .sidebar, .topbar__actions {{ display: none !important; }}
      .content {{ margin: 0; max-width: 100%; padding: 1rem; }}
      .mermaid-wrap {{ break-inside: avoid; }}
      .doc-section {{ page-break-inside: avoid; }}
    }}

    @media (max-width: 900px) {{
      .sidebar {{ display: none; }}
      .content {{ margin-left: 0; padding: 1.25rem; }}
    }}
  </style>
</head>
<body>
  <header class="topbar">
    <div class="topbar__brand">
      <img src="nse-portal/assets/nse-icon.svg" alt="" />
      <span>LLM Monitoring POC — Architecture</span>
    </div>
    <div class="topbar__actions">
      <button type="button" class="btn" id="theme-toggle" aria-label="Toggle theme">Light / Dark</button>
      <button type="button" class="btn btn--primary" id="presentation-toggle">Presentation mode</button>
    </div>
  </header>

  <div class="layout">
    <nav class="sidebar" aria-label="Table of contents">
      <p class="sidebar__title">Contents</p>
      {nav}
    </nav>

    <main class="content">
      {body}
    </main>
  </div>

  <script>
    mermaid.initialize({{
      startOnLoad: true,
      theme: document.documentElement.dataset.theme === "light" ? "default" : "dark",
      securityLevel: "loose",
      flowchart: {{ useMaxWidth: true, htmlLabels: true, curve: "basis" }},
      sequence: {{ useMaxWidth: true, wrap: true }}
    }});

    const htmlEl = document.documentElement;
    const savedTheme = localStorage.getItem("arch-theme");
    if (savedTheme) htmlEl.dataset.theme = savedTheme;

    document.getElementById("theme-toggle").addEventListener("click", () => {{
      const next = htmlEl.dataset.theme === "dark" ? "light" : "dark";
      htmlEl.dataset.theme = next;
      localStorage.setItem("arch-theme", next);
      location.reload();
    }});

    document.getElementById("presentation-toggle").addEventListener("click", () => {{
      document.body.classList.toggle("presentation-mode");
      const on = document.body.classList.contains("presentation-mode");
      document.getElementById("presentation-toggle").textContent = on ? "Exit presentation" : "Presentation mode";
    }});

    const sections = [...document.querySelectorAll(".doc-section[id], h3[id]")];
    const navLinks = [...document.querySelectorAll(".nav-link")];

    const observer = new IntersectionObserver((entries) => {{
      entries.forEach((entry) => {{
        if (!entry.isIntersecting) return;
        const id = entry.target.id;
        navLinks.forEach((link) => {{
          link.classList.toggle("is-active", link.getAttribute("href") === "#" + id);
        }});
      }});
    }}, {{ rootMargin: "-20% 0px -70% 0px", threshold: 0 }});

    sections.forEach((el) => observer.observe(el));
  </script>
</body>
</html>
"""


def main() -> None:
    md = MD_PATH.read_text(encoding="utf-8")
    body = parse_markdown(md)
    nav = build_nav(md)
    out = HTML_TEMPLATE.format(nav=nav, body=body)
    OUT_PATH.write_text(out, encoding="utf-8")
    print(f"Wrote {OUT_PATH} ({len(out):,} bytes)")


if __name__ == "__main__":
    main()
