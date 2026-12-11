---
name: update-lint-config-preset
description: Upgrades dependencies of ESLint and Stylelint configuration presets and explains changes to their rules. Use when updating a pnpm lint-config package, including its plugins, shared presets, or supporting dependencies.
---

# Update a lint configuration preset

An update request authorizes writing independently compatible upgrades that need no approval. Apply these upgrades during the review, then deliver one Chinese report with the remaining choices. Record an approval-required upgrade and keep reviewing; ask for approval at report handoff. Use review-only mode only when the request calls for it.

## 1. Collect the baseline

- Find the package that exports the preset. At a monorepo root, identify the target package by its manifest and exports; ask if several remain possible. Read local instructions, the manifest, lockfile, preset entry points, and check scripts. Keep existing edits and the preset's own version intact.
- Use the project's Node and pnpm versions. If only Corepack is available, run the selected pnpm through `COREPACK_ENABLE_AUTO_PIN=0 corepack pnpm` (add `@<version>` if needed) without adding a `packageManager` field. If dependencies are absent, install with `--frozen-lockfile` so discovery sees the locked baseline. Run the existing lint, type-check and test checks that apply; use the non-mutating equivalent of formatter/fixer scripts.
- Run `pnpm outdated --json` in the standalone package, or `pnpm --filter '<package-name>' outdated --json` from the workspace root. Keep the original output in scratch, including JSON emitted with an outdated exit status. Use resolved installed or locked versions for the baseline and `latest` for the target unless the user specifies otherwise. If `current` is missing, resolve it from that package's lockfile importer, then omit entries that are already current. Do not use `wanted` or the manifest minimum as the baseline.

## 2. Decide which updates can proceed

Classify by what the dependency supplies. Linters, rule implementations, and shared configs that choose rules are **rule-related**. Parsers, resolvers, and config builders without rules or rule selections are **supporting**.

| Candidate | Review and decision |
| --- | --- |
| Supporting, nonbreaking | Check the APIs and options the project uses at the target, runtime support, and the retained dependency/peer combination. Apply if compatible and independent. A missing release note or unused export change is not a reason to hold this category. |
| Supporting, potentially breaking | Review intervening releases and their actual project impact. Ask for approval even if there is no impact. |
| Rule-related, any version change | Apply when a complete release review finds no reportable rule change and the retained combination is compatible. |
| Any reportable rule change or compatibility choice | Explain the concrete change and options. Hold the dependency upgrade itself and its configuration until the user decides. A genuine new rule requires approval even when it is opt-in or absent from all consumed presets. |

Treat major changes, minor changes within `0.x`, patch changes within `0.0.x`, and other indicated breakage as potentially breaking. Check compatibility against retained versions and the support the preset promises consumers. A peer minimum of a held target constrains that target, not the dependencies retained with its current version. After classification, review the nonbreaking supporting candidates first and save the independent batch, including eligible development dependencies. Their eligibility does not depend on finishing the rule review.

## 3. Review each package

For rule-related packages and potentially breaking supporting upgrades, use [reviewing-releases.md](references/reviewing-releases.md) to read every release in `current < version <= target`. Discover changes **only** from the upstream repository CHANGELOG, GitHub Releases, or the official website changelog. Collect the release texts with [read-releases.py](scripts/read-releases.py) when they are on GitHub tag pages or in a changelog with regular version headings. Use versioned source, actual exports, tests, and published packages only to verify a specific identified change, check its applicability, or ground its example. Do not use bulk diffs of published packages, source, or exports to discover changes or substitute for release notes.

For rule-related packages, report every genuine new rule described by the releases, including unused ones. For a named existing-rule change, look up its exact ID in the preset source and the specific inherited settings before deciding scope. Include disabled rules, optional branches, and unprefixed core rules; do not use a sampled inventory to exclude an item. Report in-scope option, default, lifecycle, or inherited setting changes. A rename counts once; diagnostic, autofix, or wording changes alone are not configuration changes.

Use one work queue per rule supplier. Start `items.tsv` with [check-review.py](scripts/check-review.py) `--queue` after saving release bodies and any explicit rule list in `rule-leads.tsv`. Start [read-examples.rb](scripts/read-examples.rb) for large lists as soon as you confirm the tagged path and upstream labels. While those examples are collected, close smaller reviews and apply any compatible zero-change packages. Finish each release batch from its source text through to verified rows, including the Chinese explanations, before treating it as complete.

## 4. Apply and verify saved files

- Save a batch allowlist before any write: package, exact reviewed target, dependency section, and reason. Before installing an automatic batch, run the `--automatic-batch` check from the reference on that exact list and proceed only when it exits successfully. This checks every listed rule supplier for release gaps, unresolved findings and reportable changes. Keep unclear combinations out of the batch; shared release numbering alone does not establish coupling. Save eligible independent batches while the rest of the review proceeds.
- Install only the allowlisted targets and retain each dependency section and specifier style. For common registry dependencies, group by section and original `^`, `~`, or pinned form: use `pnpm add <name>@<version> ...` with the appropriate section flag and `--config.save-prefix='^'` / `--config.save-prefix='~'` or `--save-exact`. In monorepos run it for the selected package; for aliases/catalogs use the existing declaration mechanism.
- Read the saved manifest and its lockfile importer to verify both the specifier and exact resolution. When available, use `pnpm list --lockfile-only --depth 0 --json` in the target package for machine-readable direct resolutions. Confirm held direct dependencies retain their original resolutions. If a batch brings in an unreviewed direct upgrade or fails, isolate the cause and keep any independent valid updates.
- Run the applicable lint, type-check and test checks on the last saved state. Compare failures against the baseline and re-run affected checks after any edit. Do not hide a regression by rewriting fixtures or unrelated lint settings. Record checks that cannot run and why.

## 5. Deliver and continue after decisions

Deliver one Chinese report with exactly these sections:

1. **版本更新状态** — Table: 包名｜当前版本｜最新版本｜是否已升级. Use only `✅` for an upgrade to latest, or `✅ <saved version>` for an upgrade to another version. For `❌` (unchanged) or `❓` (unresolved), add one direct reason the package did not advance.
2. **插件规则变化** — One table per rule-related package with its reviewed range: 规则（链接）｜变化版本｜变化｜短示例. Write one decision-relevant sentence without restating the release number. For every change other than pure removal, show code that passes and code that fails the changed rule, with any essential setting named briefly. A compact presentation is `// ✅` then passing code, followed by `// ❌` and failing code. Render it in the table as inline code with `<br>`; leave pure-removal examples empty. Use one sentence after a complete review with no changes.
3. **待确认事项和检查结果** — State the choices the user can act on and the necessary saved-state check results. Keep release inventories, compatibility reasoning and example verification in the working notes.

Run `check-review.py --assemble` on the candidate snapshot and saved reviews. Use any errors as the next work list. Before handing off the generated report, reconcile its rules against the published entries and its statuses against the saved lockfile. Keep unavailable upstream evidence separate from unfinished research and approval choices. After the user replies, apply only approved versions and settings, repeat the saved-state verification, and update the same report.
