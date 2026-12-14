#!/usr/bin/env python3
"""Check an official-release review before automatic writes or report handoff."""

import argparse
import csv
from html import escape
import json
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import urlparse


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
    columns = "version rule url summary fail pass setup example_source"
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


def exact_references(root, rule):
    # These are leads for source review, not a parser for executable configurations.
    result = subprocess.run(
        ["git", "-C", str(root), "grep", "-n", "-F", "-e", rule, "--", "."],
        text=True, capture_output=True, check=False,
    )
    if result.returncode not in (0, 1):
        raise ValueError(result.stderr.strip())
    return result.stdout.splitlines()


def row_errors(example, key, kind):
    if not example:
        return [f"{key}: missing rule/version row for the package table."]
    errors = []
    summary, fail, passed, setup = (example[field] for field in ("summary", "fail", "pass", "setup"))
    if any(urlparse(example[field]).scheme != "https" for field in ("url", "example_source")):
        errors.append(f"{key}: cite the HTTPS rule link and specific example or removal evidence.")
    if not re.search(r"[\u3400-\u9fff]", summary) or "\n" in summary:
        errors.append(f"{key}: write one Chinese change statement.")
    if re.search(rf"(?<![\w.])v?{re.escape(example['version'])}(?![\w.])", summary):
        errors.append(f"{key}: keep the release number in the version column.")
    if kind == "removal" and any((fail, passed, setup)):
        errors.append(f"{key}: leave the example empty for a pure removal.")
    if kind != "removal" and (not fail.strip() or not passed.strip() or fail == passed):
        errors.append(f"{key}: record distinct failing and passing code under the changed rule.")
    return errors


def review_sources(directory, releases):
    supplemental = directory / "supplemental.tsv"
    return releases + (read_tsv(supplemental, "version url evidence") if supplemental.exists() else [])


def release_bodies(directory, releases):
    bodies = {}
    for row in releases:
        body = directory / row["evidence"]
        if not row["evidence"].startswith("gap:") and body.is_file():
            bodies.setdefault(row["version"], []).append(body.read_text(encoding="utf-8"))
    return {version: "\n\n".join(excerpts) for version, excerpts in bodies.items()}


def release_mentions(bodies, declared):
    patterns = {
        rule: re.compile(rf"(?<![\w/@-])(?:{re.escape(rule)}|{re.escape(rule.rsplit('/', 1)[-1])})(?![\w/@-])")
        for rule in sorted(declared)
    }
    for version, text in bodies.items():
        for line in text.splitlines():
            for rule, pattern in patterns.items():
                if pattern.search(line):
                    yield version, rule, line.strip()


def release_leads(directory):
    path = directory / "rule-leads.tsv"
    return read_tsv(path, "version label link release_quote") if path.exists() else []


def write_queue(directory, namespace, stream):
    releases = read_tsv(directory / "releases.tsv", "version url evidence")
    declared = set((directory / "declared.txt").read_text(encoding="utf-8").split())
    bodies = release_bodies(directory, review_sources(directory, releases))
    quotes = {}
    for row in release_leads(directory):
        label = row["label"]
        rule = f"{namespace}/{label}" if namespace and "/" not in label else label
        quotes.setdefault((row["version"], rule), []).append(row["release_quote"])
    for version, rule, quote in release_mentions(bodies, declared):
        quotes.setdefault((version, rule), []).append(quote)
    writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
    writer.writerow("version rule kind scope reason release_quote".split())
    for (version, rule), excerpts in quotes.items():
        writer.writerow((version, rule, "", "pending", "", "\n".join(dict.fromkeys(excerpts))))


def unclassified_leads(directory, items, bodies):
    classified = {}
    for item in items:
        key = item["version"], item["rule"].rsplit("/", 1)[-1]
        classified.setdefault(key, set()).add(" ".join(item["release_quote"].split()))
    errors = []
    for row in release_leads(directory):
        version, label = row["version"], row["label"]
        quote = " ".join(row["release_quote"].split())
        key = version, label.rsplit("/", 1)[-1]
        if not quote or quote not in bodies.get(version, ""):
            errors.append(f"{version} {label}: the list entry must match its official release body.")
        elif not any(quote in excerpt for excerpt in classified.get(key, ())):
            errors.append(f"{version} {label}: classify this official list entry in items.tsv and retain its quote.")
    return errors


def coverage_errors(directory, versions, releases):
    path = directory / "coverage.tsv"
    if not path.exists():
        yield "Save coverage.tsv with a review status for each expected release."
        return
    coverage = read_tsv(path, "version status list_entries")
    if sorted(row["version"] for row in coverage) != sorted(versions):
        yield "Record a review status for each expected release in coverage.tsv."
    gaps = {row["version"] for row in releases if row["evidence"].strip().startswith("gap:")}
    leads = release_leads(directory)
    counts = {version: sum(row["version"] == version for row in leads) for version in versions}
    for version, status, entries in (row.values() for row in coverage):
        expected = "gap" if version in gaps else "reviewed"
        if status != expected:
            yield f"{version}: release review is not closed ({status or 'pending'}); record {expected} only after reviewing its sources."
        if entries != str(counts.get(version, 0)):
            yield f"{version}: reconcile the count of explicit list entries with rule-leads.tsv."


def automatic_exclusion_errors(directory, items, bodies):
    path = directory / "exclusions.tsv"
    rows = read_tsv(path, "version rule release_quote verification_url") if path.exists() else []
    verified = {(row["version"], row["rule"], " ".join(row["release_quote"].split()))
                for row in rows if urlparse(row["verification_url"]).scheme == "https"}
    for item in items:
        if item["scope"] not in {"nonconfig", "absent"}:
            continue
        version, rule = item["version"], item["rule"]
        excerpts = [" ".join(line.split()) for line in item["release_quote"].splitlines() if line.strip()]
        if not excerpts or any((version, rule, excerpt) not in verified or excerpt not in bodies.get(version, "") for excerpt in excerpts):
            yield f"{version} {rule}: verify each excluded release entry before automatic upgrade (exclusions.tsv)."


def inspect(directory, root, mode, report):
    versions = (directory / "versions.txt").read_text(encoding="utf-8").split()
    releases = read_tsv(directory / "releases.tsv", "version url evidence")
    items = read_tsv(directory / "items.tsv", "version rule kind scope reason release_quote")
    examples = (read_tsv(report, "version rule url summary fail pass setup example_source") if report else [])
    rows = {(row["version"], row["rule"]): row for row in examples}
    errors = []
    if not versions or len(set(versions)) != len(versions):
        errors.append("List the distinct reviewed versions in versions.txt.")
    if sorted(row["version"] for row in releases) != sorted(versions):
        errors.append("Release rows must cover each version in versions.txt exactly once.")
    sources = review_sources(directory, releases)
    errors.extend(coverage_errors(directory, versions, sources))
    for row in sources:
        evidence = row["evidence"].strip()
        if row["version"] not in versions or urlparse(row["url"]).scheme != "https" or not evidence:
            errors.append(f"{row['version']}: expected a version in the interval, official release URL, and saved body locator.")
        elif evidence.startswith("gap:"):
            if mode == "automatic":
                errors.append(f"{row['version']}: open release gap; keep this package unchanged.")
        else:
            body = directory / evidence
            if not body.is_file() or not body.stat().st_size:
                errors.append(f"{row['version']}: saved body not found: {body}")
    declared = set((directory / "declared.txt").read_text(encoding="utf-8").split())
    recorded = {(row["version"], row["rule"]) for row in items}
    source_bodies = release_bodies(directory, sources)
    bodies = {version: " ".join(text.split()) for version, text in source_bodies.items()}
    errors.extend(unclassified_leads(directory, items, bodies))
    missed = {(version, rule) for version, rule, _ in release_mentions(source_bodies, declared)} - recorded
    for version, rule in sorted(missed):
        errors.append(f"{version} {rule}: classify this official release mention before closing the review.")
    if len(recorded) != len(items):
        errors.append("Merge duplicate rule/version items before closing the review.")
    if len(rows) != len(examples):
        errors.append("Duplicate example rule/version pairs.")
    introductions = {}
    for row in items:
        if row["kind"] == "new":
            introductions.setdefault(row["rule"], set()).add(row["version"])
    for rule, introduced in sorted(introductions.items()):
        if len(introduced) > 1:
            errors.append(f"{rule}: multiple introductions ({', '.join(sorted(introduced))}); verify the rule identity and reconcile the later entries.")
    for row in items:
        version, rule, kind, scope, reason, quote = row.values()
        key = f"{version} {rule}"
        if scope == "pending":
            errors.append(f"{key}: classify this release item and finish its evidence before closing the review.")
            continue
        if version not in versions or kind not in ("new", "contract", "removal", "behavior") or not reason.strip():
            errors.append(f"{key}: expected a version in the interval, a valid kind, and a source/scope reason.")
            continue
        if scope == "include":
            excerpts = [" ".join(line.split()) for line in quote.splitlines() if line.strip()]
            if not excerpts or any(excerpt not in bodies.get(version, "") for excerpt in excerpts):
                errors.append(f"{key}: quote the official release entry that identifies the change.")
        if scope not in ("include", "absent", "nonconfig"):
            errors.append(f"{key}: invalid scope {scope}.")
        if kind == "new" and scope != "include":
            errors.append(f"{key}: a genuine new rule belongs in the report even when unused.")
        if kind in {"contract", "removal"} and scope == "nonconfig":
            errors.append(f"{key}: a contract change cannot be excluded as behavior-only.")
        if kind == "behavior" and scope == "include":
            errors.append(f"{key}: report a configuration or lifecycle change, not a diagnostic-only change.")
        if kind in {"contract", "removal"} and scope == "absent":
            if rule in declared:
                errors.append(f"{key}: the baseline declares or inherits this rule; use include.")
            else:
                refs = exact_references(root, rule)
                if refs and not all(ref.split(":", 1)[0] in reason for ref in refs):
                    errors.append(f"{key}: exact-ID references need a scope explanation: " + "; ".join(refs[:5]))
        if mode == "automatic" and scope == "include":
            errors.append(f"{key}: reportable change; keep this package unchanged.")
        if mode == "report" and scope == "include":
            errors.extend(row_errors(rows.pop((version, rule), None), key, kind))
    if rows:
        errors.append("Report rows must match included rule/version items: " + ", ".join(f"{v} {r}" for v, r in rows))
    if mode == "automatic" and any(row["scope"] in {"nonconfig", "absent"} for row in items):
        errors.extend(automatic_exclusion_errors(directory, items, bodies))
    return errors


def table_line(cells):
    return "| " + " | ".join(cell.replace("|", r"\|").replace("\n", "<br>") for cell in cells) + " |"


def inline_text(text):
    return re.sub(r"`([^`\n]+)`", r"<code>\1</code>", escape(text))


def render_table(report):
    rows = read_tsv(report, "version rule url summary fail pass setup example_source")
    if not rows:
        return
    yield "<table>"
    yield "<thead><tr><th>规则（链接）</th><th>变化版本</th><th>变化</th><th>示例</th></tr></thead>"
    yield "<tbody>"
    for row in rows:
        version, rule, url, summary, fail, passed, setup, _ = row.values()
        note = f"<span>设置：{inline_text(setup)}</span>" if setup else ""
        # Keep the Markdown HTML block intact while preserving newlines in the browser.
        code = escape(f"// ✅\n{passed}\n// ❌\n{fail}", quote=False).replace("\n", "&#10;")
        example = f"{note}<pre><code>{code}</code></pre>" if fail else ""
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
    seen = set()
    for row in rows:
        name, target = row["package"], row["target"]
        if name in seen or name not in candidates or target != review_target(candidates[name]) or not row["reason"].strip():
            yield f"{name}: use one exact reviewed candidate target and record its reason."
            continue
        seen.add(name)
        if name in rules:
            package = directory / name
            for error in inspect(package, project, "automatic", None):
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
    status = ["## 版本更新状态", "", "| 包名 | 当前版本 | 最新版本 | 是否已升级 |", "| --- | --- | --- | --- |"]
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
            if not reason.strip() or "\n" in reason:
                errors.append(f"{name}: give one direct non-upgrade reason.")
            symbol = "❌" if saved and decision != "blocked" else "❓"
            label = f"{symbol} {reason.strip()}"
        status.append(table_line([name, current, latest or "", label]))
        if name not in rules:
            continue
        package_dir = directory / name
        examples = package_dir / "examples.tsv"
        try:
            problems = inspect(package_dir, project, "report", examples)
            if decision == "apply":
                problems.extend(inspect(package_dir, project, "automatic", None))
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

    handoff = (directory / "handoff.md").read_text(encoding="utf-8").strip()
    if not handoff or re.search(r"^#{1,2}\s", handoff, re.M):
        errors.append("Write the decisions and last saved-state checks in handoff.md without a top-level heading.")
    if errors:
        raise ValueError("\n".join(errors))
    return "\n\n".join(("\n".join(status), "\n".join(changes), "## 待确认事项和检查结果", handoff))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("project", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--mentions", action="store_true", help="List saved release lines naming declared rules")
    mode.add_argument("--queue", action="store_true", help="Start an items TSV with unclassified official-release leads")
    parser.add_argument("--namespace", default="", help="Prefix bare names from a rule list in --queue mode")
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
        if args.queue:
            write_queue(args.directory, args.namespace, sys.stdout)
            return
        if args.mentions:
            releases = read_tsv(args.directory / "releases.tsv", "version url evidence")
            declared = (args.directory / "declared.txt").read_text(encoding="utf-8").split()
            writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
            writer.writerow(["version", "rule", "release_quote"])
            sources = review_sources(args.directory, releases)
            writer.writerows(release_mentions(release_bodies(args.directory, sources), set(declared)))
            return
        if args.automatic_batch:
            errors = list(check_automatic_batch(args.directory, args.project, *args.automatic_batch))
        else:
            errors = inspect(args.directory, args.project, "automatic" if args.automatic else "report", args.report)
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
