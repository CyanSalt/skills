---
name: review-skill-changes
description: Reviews changes to one Skill in a Git repository against a stated goal. Use when the user identifies a Skill and asks whether its changes achieve the intended outcome or include unrelated edits.
---

# Review Skill Changes

## Locate the Skill and scope

1. Use the user's Skill identifier (such as a name or path) and intended outcome. Locate the Git repository and follow its review instructions. Resolve the identifier against the repository's `SKILL.md` files and their frontmatter names using the relevant revisions, index, or working tree. Check baseline paths for moved or deleted Skills. Ask for the missing goal or for clarification if the Skill cannot be resolved uniquely.
2. Default to all uncommitted changes: staged, unstaged, and non-ignored untracked files. Use `git diff --cached --name-status --find-renames`, `git diff --name-status --find-renames`, and `git ls-files --others --exclude-standard` from the repository root to inventory them. Keep the staged and unstaged views separate so both are visible even when they offset each other. If the user specifies another scope, inspect only that scope.
3. Filter the inventory to the Skill directory, including bundled resources and both sides of moves involving it. Check matching deletions and untracked additions for moves that Git does not pair. Outside that directory, include only changes demonstrably specific to the Skill, such as its entry in a shared manifest or changes to its dedicated tests. For shared files, isolate the relevant hunks. Exclude other Skills and unrelated repository changes from the review.

## Assess the changes

1. Read the scoped patches, including removals, and inspect untracked files as additions. Read unchanged context as needed to trace the Skill from its entry point to its resources. Summarize every distinct change to the Skill, grouping related edits and distinguishing staged and unstaged edits when their effects differ.
2. Break the goal into concrete outcomes. Map each outcome to the changes that support it and identify gaps or regressions. For the default scope, assess the resulting working-tree behavior and call out any materially different staged behavior. Use relevant verification where it can be done without modifying repository files or the index. Distinguish what the evidence demonstrates from what remains unverified.
3. Judge relevance separately for each change. Count changes that implement, enable, document, or verify the stated goal as related when that link is concrete. Flag edits with no such link, even when they share a file or hunk with goal-related edits. Keep uncertain attribution separate from confirmed unrelated edits. Leave the repository unchanged.

## Report

State the Skill and review scope, then list the changes with file and line or section references. Give two separate conclusions in the user's language:

- **Goal coverage:** State whether the changes support the goal fully, partly, or not at all, or whether evidence is insufficient. Explain the supporting changes and any gaps.
- **Unrelated changes:** State whether any were found. If so, identify each and explain why it falls outside the goal. Note any whose relevance could not be determined.

If the Skill has no changes in scope, state that explicitly. Distinguish the absence of changes supporting the goal from whether the baseline already provides the desired behavior.
