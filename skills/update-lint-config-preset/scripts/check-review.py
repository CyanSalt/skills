#!/usr/bin/env python3
"""Check an official-release review before automatic writes or report handoff."""

import argparse
from collections import Counter
import csv
from html import escape
import json
from pathlib import Path
import sys
from urllib.parse import urlparse

from markdown_it import MarkdownIt


INLINE = MarkdownIt("commonmark", {"html": False})
SECTIONS = ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies")
EXAMPLE_COLUMNS = "version rule url summary fail pass setup example_source language"
LANGUAGES = {"javascript", "typescript", "jsx", "tsx", "html", "vue", "css", "scss", "json", "markdown", "yaml", "toml", "text"}


def read_tsv(path, columns):
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream, delimiter="\t", strict=True)
        if reader.fieldnames != columns.split():
            raise ValueError(f"{path.name}: expected columns {columns}")
        rows = list(reader)
        if any(None in row or None in row.values() for row in rows):
            raise ValueError(f"{path.name}: inconsistent column count")
        return rows


def merge_summaries(draft, summaries, stream):
    columns = EXAMPLE_COLUMNS
    rows = read_tsv(draft, columns)
    descriptions = read_tsv(summaries, "version rule summary")
    by_key = {(row["version"], row["rule"]): row["summary"].strip() for row in descriptions}
    if len(by_key) != len(descriptions):
        raise ValueError("Duplicate summary rule/version pairs.")
    keys = {(row["version"], row["rule"]) for row in rows}
    if len(keys) != len(rows):
        raise ValueError("Duplicate example rule/version pairs in the draft.")
    if by_key.keys() - keys:
        raise ValueError("Provide summaries only for rows in the selected example draft.")
    for row in rows:
        key = row["version"], row["rule"]
        row["summary"] = by_key.get(key, row["summary"]).strip()
    missing = [f"{row['version']} {row['rule']}" for row in rows if not row["summary"]]
    if missing:
        raise ValueError("Write the remaining Chinese summaries: " + ", ".join(missing))
    writer = csv.DictWriter(stream, fieldnames=columns.split(), delimiter="\t", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)


def row_errors(example, key, kind):
    if not example:
        return [f"{key}: missing rule/version row for the package table."]
    summary, fail, passed, setup, language = (example[field] for field in ("summary", "fail", "pass", "setup", "language"))
    errors = []
    if not summary.strip() or not all(is_https(example[field]) for field in ("url", "example_source")):
        errors.append(f"{key}: provide a summary and HTTPS rule and evidence URLs.")
    if kind == "removal" and any((fail, passed, setup, language)):
        errors.append(f"{key}: leave the example empty for a pure removal.")
    if kind != "removal" and (not fail.strip() or not passed.strip() or fail == passed):
        errors.append(f"{key}: record distinct failing and passing code under the changed rule.")
    if kind != "removal" and language not in LANGUAGES:
        errors.append(f"{key}: specify a supported example language (use text when no grammar applies).")
    return errors


def is_https(url):
    parsed = urlparse(url)
    return parsed.scheme == "https" and bool(parsed.netloc)


def review_sources(directory, releases):
    supplemental = directory / "supplemental.tsv"
    return releases + (read_tsv(supplemental, "version url evidence") if supplemental.exists() else [])


def source_key(row):
    return row["version"], row["evidence"]


def release_list_errors(leads, bodies, findings):
    seen = set()
    for row in leads:
        version, evidence, entry, rule, quote = row.values()
        key = version, evidence, entry
        if key in seen or not entry.strip() or not quote.strip() or quote not in bodies.get((version, evidence), ""):
            yield f"{version} {entry}: cite a distinct explicit list entry in its source."
        seen.add(key)
        if (version, evidence, rule) not in findings:
            yield f"{version} {entry}: connect this list entry to its resolved rule finding in the same source."


def coverage_errors(directory, sources, bodies, findings, list_entries):
    coverage = read_tsv(directory / "coverage.tsv", "version evidence status entries list_entries reason")
    keys = [source_key(row) for row in coverage]
    if len(set(keys)) != len(keys) or set(keys) != set(sources):
        yield "Record one review outcome for each primary and supplemental release source."
    for row in coverage:
        key = source_key(row)
        if key not in sources:
            continue
        status = row["status"]
        expected = "gap" if key not in bodies else "reviewed" if findings[key] else "no-impact"
        if status != expected or not row["reason"].strip():
            yield f"{key}: review outcome must be {expected} with a review note; found {status or 'pending'}."
        if row["entries"] != str(findings[key]):
            yield f"{key}: reconcile the recorded finding count with items.tsv."
        if row["list_entries"] != str(list_entries[key]):
            yield f"{key}: reconcile the number of explicit list entries with rule-leads.tsv."


def inspect(directory, mode, report, target=None):
    versions = (directory / "versions.txt").read_text(encoding="utf-8").split()
    releases = read_tsv(directory / "releases.tsv", "version url evidence")
    items = read_tsv(directory / "items.tsv", "version rule kind scope reason evidence release_quote verification_url")
    examples = read_tsv(report, EXAMPLE_COLUMNS) if report else []
    rows = {(row["version"], row["rule"]): row for row in examples}
    errors = []
    if not versions or len(set(versions)) != len(versions) or (target and target not in versions):
        errors.append("List each published version in the interval, including the reviewed target.")
    if sorted(row["version"] for row in releases) != sorted(versions):
        errors.append("Release rows must cover each version in versions.txt exactly once.")
    sources = {}
    bodies = {}
    for row in review_sources(directory, releases):
        version, evidence = key = source_key(row)
        if key in sources or version not in versions or not is_https(row["url"]) or not evidence:
            errors.append(f"{key}: expected a unique source in the interval with an HTTPS release URL.")
            continue
        sources[key] = row["url"]
        if evidence.startswith("gap:"):
            if not evidence.removeprefix("gap:").strip():
                errors.append(f"{version}: specify which release material is unavailable.")
            if mode == "automatic":
                errors.append(f"{version}: missing release information; keep this package unchanged.")
        else:
            body = (directory / evidence).resolve()
            if not body.is_relative_to(directory.resolve()) or not body.is_file() or not body.stat().st_size:
                errors.append(f"{key}: expected a nonempty source file inside the review directory.")
            else:
                bodies[key] = body.read_text(encoding="utf-8")
    declared = set((directory / "declared.txt").read_text(encoding="utf-8").split())
    leads = read_tsv(directory / "rule-leads.tsv", "version evidence entry rule release_quote")
    counts = Counter(source_key(row) for row in items)
    list_counts = Counter(source_key(row) for row in leads)
    errors.extend(coverage_errors(directory, sources, bodies, counts, list_counts))
    errors.extend(release_list_errors(leads, bodies, {(row["version"], row["evidence"], row["rule"]) for row in items}))
    seen = set()
    presentations = {}
    introductions = {}
    for row in items:
        version, rule, kind, scope, reason, evidence, quote, verification = row.values()
        key = version, rule
        finding = version, evidence, rule
        if finding in seen or not rule.strip() or not reason.strip() or kind not in {"new", "contract", "removal", "behavior"}:
            errors.append(f"{finding}: record a unique classified finding and its review note.")
        seen.add(finding)
        if kind == "new":
            if introductions.setdefault(rule, version) != version or scope != "include":
                errors.append(f"{key}: report a new rule once, even when unused.")
        if scope not in {"include", "absent", "nonconfig"}:
            errors.append(f"{key}: a finding still needs a final scope.")
        if (kind in {"contract", "removal"} and (scope == "nonconfig" or (scope == "absent" and rule in declared))) or (kind == "behavior" and scope == "include"):
            errors.append(f"{key}: reconcile the disposition with the recorded kind and declared rule inventory.")
        if not quote.strip() or quote not in bodies.get((version, evidence), ""):
            errors.append(f"{key}: cite verbatim text from the specified release source file.")
        if mode == "automatic":
            if scope == "include":
                errors.append(f"{key}: reportable change; keep this package unchanged.")
            elif not is_https(verification):
                errors.append(f"{key}: record the HTTPS source used to verify the exclusion.")
        if scope == "include" and (presentations.setdefault(key, kind) == "removal") != (kind == "removal"):
            errors.append(f"{key}: reconcile removal and non-removal findings before presenting one row.")
    if len(rows) != len(examples):
        errors.append("Duplicate example rule/version pairs.")
    if mode == "report":
        for key, kind in presentations.items():
            errors.extend(row_errors(rows.pop(key, None), key, kind))
    if rows:
        errors.append("Example rows must match included rule/version findings exactly.")
    return errors


def inline_text(text):
    return INLINE.renderInline(text)


def render_table(report):
    rows = read_tsv(report, EXAMPLE_COLUMNS)
    if not rows:
        return
    yield "<table>"
    yield "<thead><tr><th>规则（链接）</th><th>变化版本</th><th>变化</th><th>示例</th></tr></thead>"
    yield "<tbody>"
    for row in rows:
        version, rule, url, summary, fail, passed, setup, _, language = row.values()
        note = f"<span>设置：{inline_text(setup)}</span>" if setup else ""
        # Keep the Markdown HTML block intact without changing the example's line breaks.
        code = escape(f"// ✅\n{passed}\n// ❌\n{fail}", quote=False).replace("\r", "&#13;").replace("\n", "&#10;")
        example = f'{note}<pre><code data-language="{escape(language)}">{code}</code></pre>' if fail else ""
        yield (f'<tr><td><a href="{escape(url)}">{escape(rule)}</a></td><td>{escape(version)}</td>'
               f"<td><span>{inline_text(summary)}</span></td><td>{example}</td></tr>")
    yield "</tbody></table>"


def review_scope(directory, outdated):
    original = json.loads(outdated.read_text(encoding="utf-8"))
    candidates = {name: entry for name, entry in original.items() if entry.get("current") != entry.get("latest")}
    rules = set((directory / "rule-packages.txt").read_text(encoding="utf-8").split())
    if not rules <= candidates.keys():
        raise ValueError("rule-packages.txt must list only packages in the candidate set.")
    return candidates, rules


def review_target(candidate):
    return candidate.get("target", candidate.get("latest"))


def check_automatic_batch(directory, project, outdated, allowlist):
    candidates, rules = review_scope(directory, outdated)
    rows = read_tsv(allowlist, "package target section reason")
    manifest = json.loads((project / "package.json").read_text(encoding="utf-8"))
    seen = set()
    for row in rows:
        name, target = row["package"], row["target"]
        if name in seen or name not in candidates or target != review_target(candidates[name]) or not row["reason"].strip():
            yield f"{name}: use one exact reviewed candidate target and record its reason."
            continue
        seen.add(name)
        section = row["section"]
        if section not in SECTIONS or name not in manifest.get(section, {}) or candidates[name].get("dependencyType", section) != section:
            yield f"{name}: use the dependency section recorded in the selected manifest."
        if name in rules:
            package = directory / name
            for error in inspect(package, "automatic", None, target):
                yield f"{name}: {error}"


def saved_resolutions(directory, project):
    manifest = json.loads((project / "package.json").read_text(encoding="utf-8"))
    entries = json.loads((directory / "saved-lockfile.json").read_text(encoding="utf-8"))
    saved, = (entry for entry in entries if Path(entry["path"]).resolve() == project.resolve())
    sections = ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies")
    names = set().union(*(manifest.get(section, {}) for section in sections))
    return {name: dependency.get("version") for section in sections
            for name, dependency in saved.get(section, {}).items() if name in names}


def assemble(directory, project, outdated):
    candidates, rules = review_scope(directory, outdated)
    resolutions = saved_resolutions(directory, project)
    rows = read_tsv(directory / "decisions.tsv", "package current target saved decision reason")
    decisions = {row["package"]: row for row in rows}
    if len(rows) != len(decisions) or decisions.keys() != candidates.keys():
        missing = ", ".join(sorted(candidates.keys() - decisions.keys()))
        extra = ", ".join(sorted(decisions.keys() - candidates.keys()))
        raise ValueError(f"Reconcile decisions with outdated JSON (missing: {missing or '-'}; extra: {extra or '-'}; duplicates: {len(rows) - len(decisions)}).")

    errors = []
    status = ["## 版本更新状态", "", '<table class="status-table">', "<thead><tr><th>包名</th><th>当前版本</th><th>最新版本</th><th>是否已升级</th></tr></thead>", "<tbody>"]
    changes = ["## 插件规则变化"]
    for name, row in sorted(decisions.items()):
        current, target, saved, decision, reason = (
            row[k] for k in ("current", "target", "saved", "decision", "reason")
        )
        candidate = candidates[name]
        latest = candidate.get("latest")
        if not current or current != (candidate.get("current") or current) or not latest or not target or target != review_target(candidate):
            errors.append(f"{name}: reconcile current and target with the original versions.")
        if decision not in {"apply", "approved", "hold", "blocked", "review-only"}:
            errors.append(f"{name}: record a final apply, approved, hold, blocked, or review-only decision.")
        elif decision in {"apply", "approved"} and saved != target:
            errors.append(f"{name}: save the reviewed target before assembling the report.")
        elif decision in {"hold", "review-only"} and saved != current:
            errors.append(f"{name}: the decision requires leaving the baseline version in place.")
        if (saved or None) != resolutions.get(name):
            errors.append(f"{name}: reported saved version does not match the selected package's lockfile resolution.")
        if decision == "blocked" and saved and saved != current:
            errors.append(f"{name}: a blocked candidate must retain its baseline resolution.")
        if saved and saved != current:
            label = "✅" if saved == latest else f"✅ {saved}"
        else:
            if not reason.strip():
                errors.append(f"{name}: give one direct non-upgrade reason.")
            symbol = "❌" if saved and decision != "blocked" else "❓"
            label = f"{symbol} {reason.strip()}"
        cells = [escape(name), escape(current), escape(latest or ""), inline_text(label)]
        status.append("<tr>" + "".join(f"<td><span>{cell}</span></td>" for cell in cells) + "</tr>")
        if name not in rules:
            continue
        package_dir = directory / name
        examples = package_dir / "examples.tsv"
        try:
            problems = inspect(package_dir, "report", examples, target)
            if decision == "apply":
                problems.extend(inspect(package_dir, "automatic", None, target))
            if problems:
                errors.extend(f"{name}: {problem}" for problem in problems)
                continue
            releases = read_tsv(package_dir / "releases.tsv", "version url evidence")
            partial = any(row["evidence"].strip().startswith("gap:")
                          for row in review_sources(package_dir, releases))
            if partial and decision not in {"blocked", "approved", "review-only"}:
                errors.append(f"{name}: mark the missing release information as unresolved in decisions.tsv.")
            table = list(render_table(examples))
            changes.extend(["", f"### {name}（{current} → {target}）", ""])
            if partial:
                changes.append("下表仅列已确认的变化。" if table else "暂无法确认这次升级会不会影响规则。")
            elif not table:
                changes.append("此区间没有需要报告的规则变化。")
            if table:
                if partial:
                    changes.append("")
                changes.extend(table)
        except (OSError, ValueError, csv.Error) as error:
            errors.append(f"{name}: {error}")

    status.append("</tbody></table>")
    handoff = (directory / "handoff.md").read_text(encoding="utf-8").strip()
    if not handoff:
        errors.append("Write the decisions and last saved-state checks in handoff.md without a top-level heading.")
    if errors:
        raise ValueError("\n".join(errors))
    return "\n\n".join(("\n".join(status), "\n".join(changes), "## 待确认事项和检查结果", handoff))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("project", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--automatic", action="store_true")
    mode.add_argument("--automatic-batch", nargs=2, type=Path, metavar=("OUTDATED_JSON", "ALLOWLIST_TSV"), help="Check an automatic install batch before writing")
    mode.add_argument("--report", type=Path, help="Example TSV to validate and render as a package table")
    mode.add_argument("--merge-summaries", nargs=2, type=Path, metavar=("DRAFT_TSV", "SUMMARIES_TSV"), help="Join reviewed summaries to example drafts")
    mode.add_argument("--assemble", type=Path, metavar="OUTDATED_JSON", help="Render all package reviews and the saved handoff")
    args = parser.parse_args()
    try:
        if args.merge_summaries:
            merge_summaries(*args.merge_summaries, sys.stdout)
            return
        if args.assemble:
            print(assemble(args.directory, args.project, args.assemble))
            return
        if args.automatic_batch:
            errors = list(check_automatic_batch(args.directory, args.project, *args.automatic_batch))
        else:
            errors = inspect(args.directory, "automatic" if args.automatic else "report", args.report)
    except (OSError, ValueError, csv.Error) as error:
        parser.exit(1, f"{error}\n")
    if errors:
        parser.exit(1, "\n".join(errors) + "\n")
    if args.report:
        print("\n".join(render_table(args.report)))
    else:
        print("Review check passed.")


if __name__ == "__main__":
    main()
