---
name: create-evaluated-skill
description: Creates or refines a reusable Skill and evaluates its behavior. Use when the user asks to turn an existing workflow, past examples, or expert feedback into a Skill and verify that the result works on representative tasks.
---

# Create Evaluated Skill

## Define what to verify

1. Establish the workflow's inputs, expected outcomes, and limits, and resolve the target Skill location. Follow the host and repository's Skill authoring conventions. Ask only for missing decisions that change what to build or how to accept it.
2. Use authorized examples or execution records. Keep source records, reference outputs, scores, and review notes outside the generated Skill. Test with local fixtures or a safe test environment when execution would otherwise modify external state.
3. Choose a path for each outcome. Use **objective evaluation** when a fixed criterion can decide whether an outcome passes; **independent blind comparison** when outcomes can be compared against a reference but have no fixed pass criterion; **delegated trial runs** when neither of those paths is feasible. Combine paths if different parts need different evidence. Read [worked examples](references/evaluation-examples.md) if the choice or scoring is unclear.
4. Before running the evaluation, define representative tasks, the acceptance signal, and when to stop. Set any score threshold and iteration limit before seeing results. If a check needs human approval, identify what that person will review.

## Build the Skill

1. When using historical examples, split them before inferring rules. Keep duplicates and related records together on one side of the split. Use only training examples to derive rules; keep held-out outputs and labels out of drafting and execution context.
2. Write the reusable workflow and its decision rules. Keep only runtime instructions and necessary resources in the generated Skill. Check the whole Skill for coherent instructions, valid metadata and resource links, and accidental inclusion of source material.
3. Freeze the version under test. Run it through its actual entry point with the task inputs and normal prerequisites. Include representative and boundary cases; setup checks alone do not establish behavior.

## Run the selected evaluation

### Objective evaluation

Run the Skill on held-out tasks or, if there is no historical corpus, on representative test cases prepared independently of the implementation. Freeze its outputs before scoring. Apply the predefined checks case by case, using reference results or checks derived from task requirements. Use semantic equivalence when the criterion concerns meaning, and deterministic checks for exact matches or structured outcomes. Report the pass rate or agreed metrics with their denominators and describe the main failure patterns.

### Independent blind comparison

Use a fresh execution context that has the Skill and held-out task inputs but cannot see the corresponding reference outputs. Freeze the new outputs. Give an independent judge matched pairs of reference and generated outputs, with source markers removed and their order randomized. Provide only the task context needed to judge them. Ask either which output better meets the requirement (record wins, ties, and losses), or which output is genuine (record correct identification against the chance baseline). Apply the acceptance rule chosen before the trial. If the host cannot keep the relevant context separate, describe the run as a non-blind comparison and report the limitation.

### Delegated trial runs

Give another agent the current Skill and representative tasks without coaching it on the expected outputs. Have the Skill author or a human reviewer inspect the results and identify what worked and what needs to change. Turn feedback into reusable rules, then try them on tasks that did not receive case-specific feedback. Report what worked under trial and whose feedback or approval supports the result. If no separate execution context or required human review is available, mark that part pending.

## Refine and deliver

Revise the affected rules or workflow based on failure patterns, then review the whole Skill and rerun the affected checks. Treat cases whose results informed revisions as calibration or regression evidence; use fresh cases to substantiate claims about unseen tasks.

Deliver the Skill and summarize the path used, tasks run, results, and any unmet criteria or unverified behavior. Distinguish agreement with a historical reference, a blind-comparison result, and reviewer acceptance. If the agreed stopping point arrives before acceptance, report the remaining gap and label the Skill as a draft or best effort.
