#!/usr/bin/env python3
"""Render an assembled lint-preset report as one HTML file on stdout."""

import sys

from markdown_it import MarkdownIt


STYLE = """
:root { color-scheme: light; color: #24292f; font: 16px/1.65 system-ui, -apple-system, sans-serif; }
body { box-sizing: border-box; max-width: 82rem; margin: 1.75rem auto 3rem; padding-inline: clamp(.85rem, 3vw, 1.5rem); }
h2 { margin: 2rem 0 .85rem; font-size: 1.36rem; line-height: 1.4; }
h2:first-child { margin-top: 0; }
h3 { margin: 1.5rem 0 .6rem; font-size: 1.06rem; line-height: 1.5; }
a { color: #1f5389; text-underline-offset: .16em; }
h3, th, td, p, li { overflow-wrap: anywhere; }
table { border-collapse: collapse; table-layout: fixed; width: 100%; margin: 0 0 1.25rem; }
th, td { text-align: left; vertical-align: top; border-bottom: 1px solid #e1e5ea; padding: .55rem .7rem; }
th { background: #f3f5f7; font-size: .9rem; }
th:first-child { width: 23%; }
th:nth-child(2), .status-table th:nth-child(3) { width: 6em; }
table:not(.status-table) th:nth-child(3) { width: 24%; }
td:nth-child(2), .status-table td:nth-child(3) { font-variant-numeric: tabular-nums; }
code { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: .88em; }
:not(pre) > code { background: #f3f5f7; border-radius: .2rem; padding: .08em .22em; }
pre { margin: 0; padding: .55rem .7rem; background: #f6f8fa; border-radius: .3rem; font-size: .85rem; line-height: 1.55; tab-size: 4; white-space: pre; overflow-x: auto; }
pre code { font-size: inherit; }
td > span + pre { margin-top: .35rem; }
li + li { margin-top: .3rem; }
@media (max-width: 44rem) {
  table { display: block; overflow-x: auto; }
  th:first-child { min-width: 9rem; }
  th:nth-child(2), .status-table th:nth-child(3) { min-width: 4.75rem; }
  th:last-child, table:not(.status-table) th:nth-child(3) { min-width: 10rem; }
  pre { max-width: 24rem; }
}
"""

SCRIPT = r"""
const blocks = [...document.querySelectorAll('pre > code[data-language]:not([data-language="text"])')];

function highlight(code, highlighter, theme) {
  const original = code.textContent;
  const breaks = original.match(/\r\n|\r|\n/g) ?? [];
  const lines = highlighter.codeToTokensBase(original.replace(/\r\n?/g, '\n'), { lang: code.dataset.language, theme });
  const fragment = document.createDocumentFragment();
  for (const [index, tokens] of lines.entries()) {
    if (index) fragment.append(breaks[index - 1] ?? '\n');
    for (const { content, color } of tokens) {
      const token = document.createElement('span');
      token.textContent = content;
      token.style.color = color ?? '';
      fragment.append(token);
    }
  }
  if (fragment.textContent !== original) return;
  code.replaceChildren(fragment);
  code.classList.add('shiki');
}

if (blocks.length) {
  try {
    const { createHighlighter } = await import('https://fastly.jsdelivr.net/npm/shiki@3.20.0/+esm');
    const theme = 'github-light';
    const langs = [...new Set(blocks.map(code => code.dataset.language))];
    const highlighter = await createHighlighter({ langs, themes: [theme] });
    for (const code of blocks) {
      try {
        highlight(code, highlighter, theme);
      } catch {
        // Leave this example as plain text if tokenization fails.
      }
    }
    highlighter.dispose();
  } catch {
    // The inline examples are already readable when Shiki is unavailable.
  }
}
"""


def render(source):
    markdown = MarkdownIt("commonmark", {"html": True}).enable(["table"])
    return f'''<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>依赖升级报告</title>
<style>{STYLE}</style>
</head>
<body>
{markdown.render(source)}<script type="module">{SCRIPT}</script>
</body>
</html>
'''


if __name__ == "__main__":
    sys.stdout.write(render(sys.stdin.read()))
