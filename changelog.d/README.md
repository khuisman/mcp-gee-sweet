# Changelog fragments

Each PR adds its release-note entry as a file here: `<PR number>.<type>.md`,
holding the entry's text without its leading `- ` — the trailing issue
reference included, exactly as the entry will read. Types: `breaking`,
`feature`, `tool`, `change`, `deprecate`, `removed`, `fix`, `security`, `docs`,
`qa`, `infra`, each mapping to the `CHANGELOG.md` heading it feeds.

At a release, `scripts/compile_changelog.py` folds these into `CHANGELOG.md`
and deletes them, so two PRs never write the same file (#1497). This README
is not a fragment; the compile leaves it alone.

The PR number arrives only once the PR is open — add or rename the fragment
then, before the merge (`0.<type>.md` is the draft-name convention, since a
guessed real number would collide add/add with another PR's fragment).
