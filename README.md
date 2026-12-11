# CyanSalt's Agent Skills

[![AI-DECLARATION: auto](https://img.shields.io/badge/䷼%20AI--DECLARATION-auto-ede9fe?labelColor=ede9fe)](https://ai-declaration.md)

A collection of [Agent Skills](https://agentskills.io/home) created and used by me and AI agents.

## Installation

Install all Skills from this repository:

```shell
pnpm dlx skills add CyanSalt/skills
```

Install a specific Skill:

```shell
pnpm dlx skills add CyanSalt/skills --skill <skill-name>
```

## Skills

| Skill | Description |
|-------|-------------|
| [create-evaluated-skill](skills/create-evaluated-skill/SKILL.md) | Creates and evaluates reusable Skills from workflows, examples, or feedback. |
| [design-as-me](skills/design-as-me/SKILL.md) | Designs and refines pages using my personal design preferences. |
| [design-as-them](skills/design-as-them/SKILL.md) | Creates a personalized `design-as-me` skill from the user's design preferences. |
| [lint-as-if-perfect](skills/lint-as-if-perfect/SKILL.md) | Audits selected files with ESLint and Unicorn presets or broad Ruff risk categories, with agent-reviewed repairs and Git or pre-edit comparison. |
| [review-skill-changes](skills/review-skill-changes/SKILL.md) | Reviews changes to a Skill for goal coverage and unrelated edits. |
| [update-lint-config-preset](skills/update-lint-config-preset/SKILL.md) | Upgrades dependencies and reviews rule configuration changes in ESLint or Stylelint preset packages. |
