## What changed and why

<!-- Target `develop`, not `main`. `main` only receives release merges; a PR opened
against it will be asked to retarget and rebase onto `develop`.

Brief description. Link the issue this closes (a bug fix without an issue can
leave this blank; a maintainer will open one and link it): -->

Closes #

<!-- This project has an opinionated roadmap — see CONTRIBUTING.md's "Pull requests"
section. The most direct path to a merge is a bug fix with a clear reproduction, or
an issue already labeled `ready-for-development`. For a feature or anything else that
isn't a bug fix, open an issue first explaining the use case and your approach, so
roadmap fit is settled before you put in the work.

Anything a release note would mention gets a changelog fragment —
`changelog.d/<this PR's number>.<type>.md` holding the entry's text (see
CONTRIBUTING.md's "For every PR"). That number arrives only once the PR is
open — add or rename the fragment then, before the merge (`0.<type>.md` is the
draft-name convention). CHANGELOG.md itself is compiled at release time,
so PRs don't edit it (#1497).

Don't edit `CLAUDE.md` or anything under `.claude/`. If your change alters a rule a
module documents, update the "Invariants" section of that module's docstring instead
(see CONTRIBUTING.md's "For every PR"). -->

## Testing done

<!-- Bug fix: what QA test case or reproduction confirms it's fixed?
     Refactor: what confirms behavior is unchanged (tests/QA still green)?
     New tool: QA test cases added per CONTRIBUTING.md's "Adding a new tool"? -->

## Anything else the reviewer should know

<!-- Optional: tradeoffs made, things intentionally left out, follow-up issues filed -->
