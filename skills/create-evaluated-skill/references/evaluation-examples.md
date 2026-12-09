# Evaluation examples

Use these examples to choose what evidence to collect and how to interpret it. Set the criteria and thresholds for the target workflow.

## Objective evaluation

- **Review code changes like a particular reviewer.** Create a Skill that learns from past code reviews what issues the reviewer flags and when they approve without comment. Use one set of reviews to derive the rules and a separate set to test them. On a held-out change with a historical finding, require at least one new finding in the same file, on overlapping lines, and with the same underlying concern. On a change approved without comments, require zero findings. Under this rubric, additional findings on changes with historical comments do not by themselves cause failure.
- **Screen resumes for a specific role.** Create a Skill that learns a role's screening criteria from past reviewer decisions and returns a pass or reject recommendation for a new resume. Split the records by candidate so no candidate appears in both sets. Give a fresh evaluator the frozen Skill and the held-out case evidence without the decisions. Compare its recommendations with the sealed decisions using balanced accuracy and per-class recall. These scores measure agreement with past reviewer decisions.

## Independent blind comparison

- **Write in a particular author's voice.** Create a Skill that learns reusable style rules from the author's writing and applies them to new drafts. For each held-out document, give the writer a neutral topic prompt without showing the original. Give an independent judge excerpts from the original and the draft in random order without identifying either source. Ask which excerpt the author wrote and compare the correct identification rate with the chance baseline to see how readily the imitation can be distinguished.

## Delegated trial runs

- **Design pages that reflect a user's visual preferences.** Create a Skill that turns the user's design feedback into reusable principles for new pages. Give fresh agents the current principles and briefs for pages with different purposes. Have the user review the pages and explain what works or needs changing. Update the principles and run another round, checking whether they transfer to pages that received no targeted feedback. Finish when the user explicitly accepts the result.
