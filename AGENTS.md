# AGENTS.md

## Scope

These instructions apply to this repository and all of its subdirectories.

## Authoring workflow

- When creating, reviewing, or changing a Skill, read and follow [docs/0001-skill-authoring.md](docs/0001-skill-authoring.md).
- Before changing a Skill to fix an issue, explore authoring guidelines and techniques for that class of problem, then apply the relevant approach.

## Discovery metadata

- Write the frontmatter `description` in the third person and include explicit usage conditions, such as `Applies when ...` or `Use when ...`, tied to concrete tasks or contexts.
- Keep `description` limited to pre-load information: purpose, relevant scope, and trigger or mandatory loading conditions. Put execution steps, implementation details, repair decisions, and result interpretation in the body or appropriate resources.

## Skill text and resources

- Write Skills in English, including `SKILL.md`, references, and comments in bundled resources.
- Keep `SKILL.md` focused on execution: workflow, inputs, prerequisites, side effects, result interpretation, limitations, and completion checks. Keep essential domain rules and output preferences explicit; exclude design history and maintenance explanations.
- For inputs without a fixed format, require the agent to use semantic judgment instead of fixed word lists. For inputs in a defined format, use standard parsers or parsing libraries instead of fixed-pattern matching.
- Keep configuration maps, exception lists, and dependency specifications in their maintained configuration or manifest. Link to them instead of copying them into `SKILL.md`; retain exact details only when needed to execute.
- Keep only resources needed for Skill execution, and reference each directly from `SKILL.md`. State when to read a reference, run a script, or use an asset; place branch-specific execution detail in `references/`.
- Keep `AGENTS.md` limited to core repository-wide rules. Put Skill-specific decisions, implementation constraints, and maintenance notes in repository-root [docs/](docs/), outside distributed Skill folders; read the applicable guide before Skill-specific changes.
- Name repository-root `docs/` Markdown files `NNNN-topic-name.md`, starting at `0001` and using the next available four-digit number. Preserve existing numbers and update references when moving or renaming files. Use descriptive names without required numbering in Skill `references/` directories.
- Keep each Markdown paragraph or list item on one source line; do not hard-wrap prose at a fixed column width.

## Review and verification

- After creating or changing a Skill, review its entire text and referenced instructions for coherence, consistency, and completeness. Remove overly defensive text while preserving necessary prerequisites, limitations, and side-effect guidance.
- Verify added or changed behavior through the actual Skill entry point, covering the reported issue and representative existing tasks. Fix any regressions, then repeat the whole-text review and affected checks; metadata validation and linting do not replace execution checks.
- JavaScript scripts bundled with a Skill must pass `npx oxlint@latest <path>` with no errors.
