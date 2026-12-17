#!/usr/bin/env python3
"""Serialize a locatable node tree for one Markdown or HTML source.

Markdown uses markdown-it-py's SyntaxTreeNode; HTML uses BeautifulSoup's
native DOM. Nodes carry tag/type, raw source span, verbatim content, children,
and a locator. No version, rule-name, heading-role, or pass/fail inference.
"""

import argparse
import json
from pathlib import Path
import sys
from urllib.parse import urlparse
from urllib.request import urlopen

try:
    from markdown_it import MarkdownIt
    from markdown_it.tree import SyntaxTreeNode
except ImportError:
    MarkdownIt = None

try:
    from bs4 import BeautifulSoup
except ImportError:
    BeautifulSoup = None

MD_SUFFIXES = {".md", ".markdown", ".mdx"}
HTML_SUFFIXES = {".html", ".htm"}


# ---------------------------------------------------------------------------
# Markdown
# ---------------------------------------------------------------------------


def line_starts(text):
    starts = [0]
    for index, char in enumerate(text):
        cr_break = char == "\r" and (index + 1 == len(text) or text[index + 1] != "\n")
        if char == "\n" or cr_break:
            starts.append(index + 1)
    return starts


def md_span(text, starts, map_):
    if map_ is None:
        return None
    start = starts[map_[0]]
    end = starts[map_[1]] if map_[1] < len(starts) else len(text)
    return {"start": start, "end": end, "lines": [map_[0] + 1, map_[1]]}


def md_node(text, starts, node, counter):
    counter[0] += 1
    out = {"id": f"md-{counter[0]}", "type": node.type, "tag": getattr(node, "tag", None)}
    span = md_span(text, starts, node.map)
    if span is not None:
        out["source"] = span
        out["raw"] = text[span["start"]:span["end"]]
    if node.content:
        out["content"] = node.content
    info = getattr(node, "info", None)
    if info:
        out["info"] = info
    children = [md_node(text, starts, child, counter) for child in node.children]
    if children:
        out["children"] = children
    return out


def parse_markdown(text):
    if MarkdownIt is None:
        raise RuntimeError("markdown-it-py is not installed; run: pip install markdown-it-py")
    md = MarkdownIt("commonmark", {"html": True}).enable(["table"])
    root = SyntaxTreeNode(md.parse(text))
    starts = line_starts(text)
    counter = [0]
    return [md_node(text, starts, child, counter) for child in root.children]


# ---------------------------------------------------------------------------
# HTML
# ---------------------------------------------------------------------------


def sibling_index(element):
    for index, sibling in enumerate(element.parent.find_all(element.name, recursive=False)):
        if sibling is element:
            return index + 1
    return 1


def css_path(element, soup):
    parts = []
    while element is not None and element != soup:
        parts.append(f"{element.name}:nth-of-type({sibling_index(element)})")
        element = element.parent
    return " > ".join(reversed(parts))


def html_node(element, soup, counter, is_root=False):
    counter[0] += 1
    node = {"id": f"html-{counter[0]}", "tag": element.name,
            "classes": element.get("class", []), "path": css_path(element, soup)}
    if is_root:
        node["root"] = True
    children = [html_node(child, soup, counter)
                for child in element.find_all(True, recursive=False) if child.name]
    if children:
        node["children"] = children
    node["text"] = element.get_text(" ", strip=True)
    node["raw"] = str(element)
    return node


def parse_html(markup, selector):
    if BeautifulSoup is None:
        raise RuntimeError("beautifulsoup4 is not installed; run: pip install beautifulsoup4")
    soup = BeautifulSoup(markup, "html.parser")
    counter = [0]
    if selector:
        roots = soup.select(selector)
    else:
        scope = soup.body or soup
        roots = [child for child in scope.find_all(True, recursive=False) if child.name]
    return [html_node(el, soup, counter, is_root=True) for el in roots]


# ---------------------------------------------------------------------------
# Input and CLI
# ---------------------------------------------------------------------------


def guess_format(ref, media_type=None):
    suffix = Path(urlparse(ref).path).suffix.lower()
    if suffix in MD_SUFFIXES:
        return "md"
    if suffix in HTML_SUFFIXES:
        return "html"
    return {
        "text/html": "html",
        "application/xhtml+xml": "html",
        "text/markdown": "md",
        "text/x-markdown": "md",
    }.get(media_type)


def load_source(ref, explicit_format):
    parsed = urlparse(ref)
    if parsed.scheme:
        if parsed.scheme != "https":
            raise ValueError("Only HTTPS URLs are supported.")
        with urlopen(ref, timeout=20) as response:
            markup = response.read().decode("utf-8")
            content_type = response.headers.get("Content-Type", "")
            fmt = explicit_format or guess_format(ref, response.headers.get_content_type())
        source = {"ref": ref, "remote": True, "content_type": content_type}
    else:
        markup = Path(ref).read_bytes().decode("utf-8")
        source = {"ref": str(Path(ref)), "remote": False}
        fmt = explicit_format or guess_format(ref)
    if fmt not in ("md", "html"):
        raise ValueError("Cannot detect the source format; pass --format md or --format html.")
    return markup, fmt, source


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", help="HTTPS URL or local Markdown/HTML file path")
    cli.add_argument("--format", choices=["md", "html"], help="Override the detected source format")
    cli.add_argument("--selector", help="CSS selector restricting the HTML subtree(s)")
    args = cli.parse_args()

    try:
        text, fmt, source = load_source(args.source, args.format)
        nodes = parse_markdown(text) if fmt == "md" else parse_html(text, args.selector)
        result = {"source": {**source, "format": fmt, "selector": args.selector}, "nodes": nodes}
    except (OSError, ValueError, RuntimeError) as error:
        result = {"source": {"ref": args.source}, "error": str(error), "nodes": []}
        print(json.dumps(result, ensure_ascii=False))
        return 1

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
