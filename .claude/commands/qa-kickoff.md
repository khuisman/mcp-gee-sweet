Invoked from `.claude/team-roles/qa.md` step 2, after resetting this worktree to the partner Dev's PR branch. Determine which case applies, then send the user **exactly** the block below as your next message — verbatim, no rewording, no splitting across turns — except substitute `<name>` with this role's own lowercase name (e.g. `sky`, `kit`) so the block is directly copy-pasteable, and drop the `/mcp reconnect` line when the "No server-code change" or "server already current" rule below applies, or follow the "Docs-only PR" rule when it applies:

**First QA pass on this PR** (no `/code-review` has run against it yet this cycle):

```
/mcp reconnect mcp-gee-sweet-<name>
/code-review high origin/develop...HEAD
```

**Re-verification round** (Dev pushed a fix for a previously-named finding):

```
/mcp reconnect mcp-gee-sweet-<name>
```

**No server-code change, no reconnect:** if `git diff --name-only origin/develop...HEAD` lists nothing under `src/` and neither `pyproject.toml` nor `uv.lock` (a dependency change alters what the `uv run`-launched server imports), leave the `/mcp reconnect` line out of either block, because the live server never runs the changed code. A re-verification round in that case sends the user nothing and goes straight to the fix commit. PR #866 (a Claude Code hook script) asked for two reconnects that verified nothing. Keep the line, in either block, when this round will call a tool on this slot's `mcp-gee-sweet-<name>` server: a slot's server keeps the code it imported at start, through `/clear` and every worktree reset since, so an unchanged diff doesn't show the server is current.

**Re-verification round, server already current:** also leave the `/mcp reconnect` line out if a reconnect naming this role's own server landed earlier in this session, and `git diff --name-only <head> HEAD` lists nothing under `src/` and neither `pyproject.toml` nor `uv.lock`, where `<head>` is the commit this worktree was on when that reconnect landed. The server already runs this code, so this applies even when the round will call its tools. If no reconnect landed in this session, or you aren't sure which commit it followed, use the "No server-code change" rule instead.

**Docs-only PR, no `/code-review`:** if `git diff --name-only origin/develop...HEAD` lists only paths under `docs/` or `changelog.d/`, root `README.md`, root `CONTRIBUTING.md`, root `CHANGELOG.md`, or `.github/PULL_REQUEST_TEMPLATE.md`, send the user nothing on a first pass either, unless the "No server-code change" rule keeps the reconnect line: then send only that line. `/code-review` looks for code defects, and a docs-only diff has none to find. This replaces only `/code-review`; `qa.md` step 4's live run of any touched `docs/qa/tests/` case still applies. In its place, read the diff yourself and check every claim it makes against its source: the code at this head for a description of code, and GitHub's live state (`gh issue view`, `gh pr view`) for a roadmap or status line. A release note also makes a claim about the last release: check what it says changed against the last stable tag's code too (`git show v<last-stable>:<path>`), since a note can describe a fix to behavior no release had (PR #1788). PR #1318 (a roadmap edit) asked for a `/code-review` that had nothing to review.

On a re-verification round, do not ask for `/code-review` again. After the reconnect lands, run `git show <fix-sha>` on the Dev's new commit yourself and live-verify against its own new QA test case (see `.claude/team-roles/qa.md` Retro). Fall back to a full `/code-review` only if the fix's diff is structurally larger than the named finding, or unrelated commits landed in between. A `develop` merge that leaves the PR's own diff unchanged isn't such a case: follow `qa.md` Retro's "A `develop` merge alone" entry instead, and send the re-verification block as usual.

Either way, once the reconnect confirmation lands, check it names *this role's own* `mcp-gee-sweet-<name>` server before trusting any live tool result — naming the server explicitly in the command above rules out the old bare-`/mcp reconnect` failure mode where the wrong role's server got reconnected, but the confirmation is still worth a glance. Don't rely on `ToolSearch`'s cached tool description as a substitute freshness check either — it can keep showing the pre-reset docstring even after a correct reconnect. Treat a live tool call's own observed behavior as the only reliable signal a reconnect actually took effect.
