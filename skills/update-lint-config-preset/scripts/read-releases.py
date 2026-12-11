#!/usr/bin/env python3
"""Save official release texts from GitHub tag pages or a versioned changelog."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from html.parser import HTMLParser
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit
from urllib.request import urlopen


class ReleaseBody(HTMLParser):
    def __init__(self):
        super().__init__()
        self.depth = 0
        self.parts = []
        self.found = False
        self.heading = ""
        self.heading_text = None
        self.items = []
        self.entries = []
        self.code = None
        self.link = ""

    def handle_starttag(self, tag, attrs):
        if tag == "div":
            if self.depth:
                self.depth += 1
            elif not self.found and "markdown-body" in dict(attrs).get("class", "").split():
                self.depth = 1
                self.found = True
        if not self.depth:
            return
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self.heading_text = []
        if tag in {"li", "p", "pre", "br", "h1", "h2", "h3", "h4", "h5", "h6"}:
            self.parts.append("\n")
        if tag == "li":
            # Preserve the published parent labels when flattening a nested list.
            for text, _ in self.items:
                label = " ".join("".join(text).split())
                if label:
                    self.parts.extend((label, " "))
            self.items.append(([], []))
        if tag == "a" and self.items:
            self.link = dict(attrs).get("href", "")
        if tag == "code" and self.items:
            self.code = []

    def handle_endtag(self, tag):
        if not self.depth:
            return
        if tag == "div":
            self.depth -= 1
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"} and self.heading_text is not None:
            self.heading = "".join(self.heading_text).strip()
            self.heading_text = None
        if tag == "code" and self.code is not None:
            self.items[-1][1].append(("".join(self.code), self.link))
            self.code = None
        if tag == "a":
            self.link = ""
        if tag == "li" and self.items:
            text, identifiers = self.items.pop()
            if identifiers:
                label, url = identifiers[0]
                self.entries.append((self.heading, label, url, " ".join("".join(text).split())))
        if self.depth and tag in {"li", "p", "pre", "h1", "h2", "h3", "h4", "h5", "h6"}:
            self.parts.append("\n")

    def handle_data(self, text):
        if self.depth:
            self.parts.append(text)
            if self.heading_text is not None:
                self.heading_text.append(text)
            if self.items:
                self.items[-1][0].append(text)
            if self.code is not None:
                self.code.append(text)

    def body(self):
        lines = [line.strip() for line in "".join(self.parts).splitlines()]
        return "\n".join(line for line in lines if line)


class HistoryTable(HTMLParser):
    def __init__(self, title):
        super().__init__()
        self.title = title
        self.summary = None
        self.selected = False
        self.table = False
        self.rows = []
        self.cells = None

    def handle_starttag(self, tag, attrs):
        if tag == "summary":
            self.summary = []
        elif tag == "table" and self.selected:
            self.table = True
        elif tag == "tr" and self.table:
            self.cells = []
            self.rows.append(self.cells)
        elif tag == "td" and self.cells is not None:
            self.cells.append([])

    def handle_endtag(self, tag):
        if tag == "summary" and self.summary is not None:
            self.selected = "".join(self.summary).strip() == self.title
            self.summary = None
        elif tag in ("table", "details"):
            self.selected = self.table = False
            self.cells = None

    def handle_data(self, text):
        if self.summary is not None:
            self.summary.append(text)
        if self.cells:
            self.cells[-1].append(text)

    def entries(self):
        for cells in self.rows:
            if len(cells) == 2:
                version, text = (" ".join("".join(cell).split()) for cell in cells)
                yield version.removeprefix("v"), text


def collect_history(rows, directory, title):
    for url in dict.fromkeys(url for _, url in rows):
        if urlsplit(url).scheme != "https":
            raise ValueError(f"Expected an HTTPS changelog URL: {url}")
        parser = HistoryTable(title)
        with urlopen(url, timeout=30) as response:
            parser.feed(response.read().decode("utf-8"))
        entries = dict(parser.entries())
        for version, row_url in rows:
            if row_url != url:
                continue
            if not entries.get(version):
                yield version, url, f"gap: version not found in the {title} table"
                continue
            name = f"history-{version}.txt"
            (directory / name).write_text(entries[version] + "\n", encoding="utf-8")
            yield version, url, name


def collect(row, directory, list_heading):
    version, url = row
    name = f"release-{version}.txt"
    target = urlsplit(url)
    if target.scheme != "https" or target.netloc != "github.com" or "/releases/tag/" not in target.path:
        return (version, url, "gap: expected an official GitHub tag release URL"), []
    parser = ReleaseBody()
    try:
        with urlopen(url, timeout=20) as response:
            parser.feed(response.read().decode("utf-8"))
        body = parser.body()
        if not body:
            return (version, url, "gap: GitHub tag page has no release body"), []
        (directory / name).write_text(body + "\n", encoding="utf-8")
        entries = [(version, label, link, quote) for heading, label, link, quote in parser.entries if heading == list_heading]
        return (version, url, name), entries
    except OSError as error:
        return (version, url, f"gap: {error}"), []


def collect_changelog(rows, directory, heading):
    pattern = re.compile(heading, re.MULTILINE)
    if "version" not in pattern.groupindex:
        raise ValueError("The heading pattern needs a named version group.")
    for url in dict.fromkeys(url for _, url in rows):
        if urlsplit(url).scheme != "https":
            raise ValueError(f"Expected an HTTPS changelog URL: {url}")
        with urlopen(url, timeout=30) as response:
            text = response.read().decode("utf-8")
        matches = list(pattern.finditer(text))
        sections = {}
        for index, match in enumerate(matches):
            version = match["version"]
            if version in sections:
                raise ValueError(f"Changelog contains repeated sections for {version}; select package-specific headings.")
            end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
            sections[version] = text[match.start():end].rstrip()
        for version, row_url in rows:
            if row_url != url:
                continue
            if version not in sections:
                yield version, url, "gap: version heading not found in this changelog"
                continue
            name = f"release-{version}.txt"
            (directory / name).write_text(sections[version] + "\n", encoding="utf-8")
            yield version, url, name


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("sources", type=Path, help="TSV with version and url columns")
    cli.add_argument("review_dir", type=Path, help="Existing scratch directory for release bodies")
    source = cli.add_mutually_exclusive_group()
    source.add_argument("--heading", help="Changelog version heading pattern with a named version group")
    source.add_argument("--history-table", help="Exact summary of a website changelog with version and change columns")
    cli.add_argument("--list-heading", help="Exact heading of a linked rule list on a GitHub tag page")
    cli.add_argument("--entries", type=Path, help="Write the section's rule leads as TSV")
    args = cli.parse_args()
    if bool(args.list_heading) != bool(args.entries) or ((args.heading or args.history_table) and args.entries):
        cli.error("Use --list-heading and --entries together with GitHub tag pages.")
    with args.sources.open(encoding="utf-8", newline="") as stream:
        header, *rows = csv.reader(stream, delimiter="\t", strict=True)
    if header != ["version", "url"] or any(len(row) != 2 or not re.fullmatch(r"[0-9][A-Za-z0-9.+-]*", row[0]) for row in rows):
        cli.error("Expected version and url columns with release versions")
    if len({version for version, _ in rows}) != len(rows):
        cli.error("Use one source per version.")
    output = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    output.writerow(["version", "url", "evidence"])
    if args.heading or args.history_table:
        try:
            sections = (collect_changelog(rows, args.review_dir, args.heading) if args.heading
                        else collect_history(rows, args.review_dir, args.history_table))
            output.writerows(sections)
        except (OSError, ValueError, re.error) as error:
            cli.exit(1, f"{error}\n")
    else:
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(lambda row: collect(row, args.review_dir, args.list_heading), rows))
        output.writerows(release for release, _ in results)
        if args.entries:
            with args.entries.open("w", encoding="utf-8", newline="") as stream:
                writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
                writer.writerow(["version", "label", "link", "release_quote"])
                writer.writerows(entry for _, entries in results for entry in entries)


if __name__ == "__main__":
    main()
