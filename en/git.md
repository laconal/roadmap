# 10. Git and Team Development

A Middle should be able not only to use Git at a basic level but also to work effectively in a team: read other people's code, find problems in an implementation, and discuss architectural decisions with arguments. Each special term is explained in parentheses at first use.

## Git branching strategies

### Git Flow

A strict model with several long-lived branches: `main`/`master` (always reflects production), `develop` (the integration branch for the next release), `feature/*` (branches for individual features, branched off `develop`), `release/*` (preparing a specific release), `hotfix/*` (urgent fixes directly in production, bypassing `develop`).

```
main ────●──────────────●────────────→
          \            /
develop ───●──●──●──●──●──→
            \  \    /
feature/x ───●──●──/
feature/y ──────●─/
```

Suitable for products with infrequent, explicitly separated releases (for example, a desktop/mobile application with versioned releases) — excessively complex for services with continuous deployment.

### GitHub Flow / Trunk-Based Development

A simplified model: one main branch (`main`), from which short-lived feature branches are created and merged back into `main` right after passing review (see below) and CI (see [[devops]]) — without an intermediate `develop`:

```
main ────●──●──●──●──●──●──→
          \    /  \    /
feature/x  ●──●    │
feature/y            ●──●
```

Suitable for services with frequent, continuous deployment (many teams deploy `main` to production several times a day) — requires discipline: feature branches must be short-lived (hours to days, not weeks) so as not to accumulate large differences that are hard to merge (merge conflicts, see below), and `main` must always be in a deployable state.

## Merge and Rebase

Two different ways to integrate the changes of one branch into another.

### Merge

```bash
git checkout main
git merge feature/x
```

Creates a new **merge commit** — a commit with two parents that combines the history of both branches. It preserves the full, honest history of how and when the branches were actually developed in parallel, but makes the history graph more "branchy" and harder to read with frequent merges.

### Rebase

```bash
git checkout feature/x
git rebase main
```

**Rebase** — rewrites the history of the feature branch as if it had been started not from the old point of `main` but from its current tip — each commit of the feature branch is "replayed" (reapplied) on top of the new base, getting new commit hashes:

```
Before rebase:      main ──●──●──●
                              \
                     feature   ●──●

After rebase:        main ──●──●──●
                                    \
                           feature   ●'──●'  (new commits with new hashes)
```

It gives a linear, "clean" history without merge commits — `git log` is easier to read, but it **changes history** (commit hashes change), so rebasing commits that have already been pushed to a shared repository — that is, ones other team members have already seen/used — is very unsafe: for other developers who continued working from the old commits, history will "diverge" from the rewritten one, requiring painful manual reconciliation. The rule: **rebase only your local, not yet published history**; after publishing — only merge (or `git push --force`, if the team has explicitly agreed on this for a specific branch, which requires caution).

### Squash

A particular technique that combines several small "working" commits (`fix typo`, `wip`, `actually fix the bug`) into one clean commit before merging into the main branch — many teams configure "Squash and merge" as the only allowed way to merge Pull Requests precisely for this reason.

## Conflict resolution

A **merge conflict** occurs when two branches changed the same lines of a file differently, and Git cannot automatically determine which version is correct:

```
<<<<<<< HEAD
    price = calculate_discount(total) * 0.9
=======
    price = calculate_discount(total, user.tier)
>>>>>>> feature/tiered-pricing
```

Resolution: manually choose (or combine) the correct code between the `<<<<<<<`/`=======`/`>>>>>>>` markers, delete the markers themselves, then `git add` the resolved file and finish the merge/rebase (`git commit` or `git rebase --continue`). It's important to understand: Git signals a conflict only at the level of text lines — a conflict "successfully resolved" from Git's point of view can still break the program's logic if both changes are combined mechanically without understanding the code's meaning — after resolving a conflict, always double-check that the code actually works correctly (run the tests).

## Pull Requests (PR, also Merge Request in some systems)

A formal request to merge changes from one branch into another, enabling team discussion and review before the changes land in the main branch. A PR usually includes: a description of the changes (what was done and why — "why", not only "what", see [[architecture]] on engineering thinking), a link to the corresponding task/ticket, and the results of automated CI checks (see [[devops]]).

**A good PR**: small in size (easier and faster to review carefully), with a clear, narrow purpose (one logical task per PR, not several unrelated changes "while I'm at it"), with an understandable description of the context for a reviewer who isn't as deeply immersed in the task as the author.

## Code Review

The process of another team member checking proposed changes before they are merged. What is checked:
- **Correctness** — does the code really do what it claims, are edge cases handled.
- **Readability/maintainability** — will another developer understand the code in six months without the author's context.
- **Compliance with the project's architectural conventions** — does the change violate patterns adopted in the project (see [[architecture]]).
- **Security** — does the change introduce vulnerabilities (see [[security]]).
- **Test coverage** — are there tests for the new functionality/fixed bug (see [[testing]]).

A constructive review culture is no less important than technical accuracy: comments should be reasoned ("this approach can lead to an N+1 problem as data grows, see [[database]]", not just "I don't like it"), with a clear separation between blocking comments (must fix before merge) and optional suggestions (nit — "a minor thing", nice-to-have — "would be good, but not critical").

## Conventional Commits

A standardized format for commit messages that simplifies automatic generation of a changelog (the list of changes between versions) and determining the next version according to Semantic Versioning (see below):

```
feat(orders): add support for partial refunds
fix(auth): correctly validate expired JWT tokens
docs(readme): update deployment instructions
refactor(payments): extract payment validation into separate service
test(orders): add integration tests for discount calculation
chore(deps): bump fastapi to 0.115.0
```

Format: `<type>(<scope>): <description>` — `type` indicates the nature of the change (`feat` — new functionality, `fix` — bug fix, `refactor`, `docs`, `test`, `chore` — routine tasks such as updating dependencies), `scope` (optional) — which part of the system is affected. A `!` after the type or `BREAKING CHANGE:` in the commit body signals a breaking change (see [[api]] on versioning) — a change that breaks backward compatibility, which under Semantic Versioning requires a major version bump.

## Git tags and Semantic Versioning

A **Git tag** — a named, usually immutable label on a specific commit, most often used to mark releases:

```bash
git tag -a v2.3.1 -m "Release 2.3.1"
git push origin v2.3.1
```

**Semantic Versioning (SemVer)** — a version numbering convention in the format `MAJOR.MINOR.PATCH` (for example, `2.3.1`):
- **MAJOR** — incremented for breaking changes (API/behavior changes incompatible with the previous version).
- **MINOR** — incremented when new functionality is added while preserving backward compatibility.
- **PATCH** — incremented for bug fixes without changing the public API.

This is directly related to dependency versioning (see [[python]] on lock files): the constraint `fastapi = "^0.115.0"` in `pyproject.toml` means "any version SemVer-compatible with 0.115.0" — trusting this convention lets you automatically receive bug fixes and minor improvements without the risk of breaking changes, provided the library itself correctly follows SemVer.

## Reading other people's code and discussing architectural decisions

The ability to effectively read and understand code you didn't write (be it legacy code, a colleague's code in a PR, or the code of a third-party open-source library when debugging a problem) is an underestimated but critical Middle skill. Practical techniques:
- Start by understanding the module's **entry and exit points** (the public API, what it accepts and what it returns) before diving into the details of the internal implementation.
- Use Git history (`git log -p <file>`, `git blame <file>`) to understand *why* the code is written the way it is — often a decision that isn't obvious at first glance was a deliberate answer to a specific past problem, recorded in the commit message or a related ticket.
- When discussing architectural decisions in the team — argue your position through concrete consequences ("this approach will make adding a new payment type harder, because the if/elif logic will grow with each new type — see the Open/Closed Principle in [[architecture]]"), not through abstract preferences ("I think it's prettier this way").

---

## Additionally: what else a Middle should know

### git bisect — finding the commit that broke everything

A binary search through history: Git picks commits in the middle of the range itself, and you mark whether each one is good or bad. Among 1000 commits, the culprit is found in about 10 steps:

```bash
git bisect start
git bisect bad                  # the current version is broken
git bisect good v2.3.0          # everything worked in this version
# Git checks out a commit in the middle — you test it and mark it:
git bisect good   # or git bisect bad
# ... repeat until Git names the first bad commit
git bisect reset

# Can be fully automated with a test:
git bisect run pytest tests/test_discount.py
```

It works especially well when commits are small and each of them builds and passes tests — yet another reason to make small atomic commits.

### revert vs reset

- **`git revert <commit>`** — creates a **new** commit that undoes the changes of the specified one. History is not rewritten — safe for shared branches (`main`). The standard way to roll back a failed change that has already reached production.
- **`git reset`** — moves the branch pointer backward, "erasing" commits from the branch. Rewrites history — only for local, not yet published commits (the same rule as for rebase above). `--soft` keeps the changes in the index, `--mixed` (default) — in the working directory, `--hard` — **deletes** uncommitted changes irreversibly.

### reflog — the safety net

`git reflog` — a log of all movements of `HEAD` in the **local** repository: every checkout, commit, reset, rebase. If after an unfortunate `reset --hard` or rebase it seems that commits have "disappeared" — you can almost always find them in the reflog and restore them:

```bash
git reflog
# a1b2c3d HEAD@{2}: commit: add partial refunds   ← the "lost" commit
git branch rescue a1b2c3d   # create a branch at this commit
```

Reflog entries live for a limited time (around 90 days by default) and only locally.

### cherry-pick and stash

```bash
git cherry-pick a1b2c3d     # apply one specific commit from another branch (e.g., carry a hotfix over to a release branch)
git stash push -m "wip: refunds"   # temporarily put away uncommitted changes to switch to an urgent task
git stash pop                       # bring them back
```

`cherry-pick` creates a **copy** of the commit with a new hash — a later merge of the same branches may produce conflicts/duplicates; it shouldn't be your main way of moving changes around.

### Git hooks and pre-commit

**Git hooks** — scripts that Git runs on certain events (before a commit, before a push). The **pre-commit** framework lets you describe checks in the repository and run them identically for all developers:

```yaml
# .pre-commit-config.yaml
repos:
  - repo: https://github.com/astral-sh/ruff-pre-commit
    rev: v0.8.0
    hooks:
      - id: ruff          # linter
      - id: ruff-format   # formatting
  - repo: https://github.com/gitleaks/gitleaks
    rev: v8.21.0
    hooks:
      - id: gitleaks      # search for accidentally committed secrets
```

Errors are caught in seconds on the developer's machine rather than after 10 minutes in CI (see [[devops]]). But hooks are local and can be skipped, so the same checks must be duplicated in CI.

### Secrets in history

If a secret ends up in a commit, deleting the file in the next commit is **not enough** — the secret remains in history (see [[security]]). The correct order: (1) immediately revoke/replace the secret — this is the main thing; (2) if necessary, purge the history (`git filter-repo`), understanding that this rewrites history for the whole team, and copies may already have spread. `.gitignore` for `.env` and a secret scanner in pre-commit prevent the problem in advance.

### A good commit message

Besides the Conventional Commits format (see above): a subject line up to ~72 characters in the imperative mood ("add", not "added"), and in the body — **why** the change was made, what options were considered, a link to the task. A year from now, `git blame` (see above) will lead someone exactly to this message — and "fix" won't explain anything there.

### Monorepo vs Polyrepo

- **Monorepo** — many services/libraries in one repository: atomic changes across several services at once, unified tools and dependency versions, easier refactoring. Requires tooling to build/test only what changed (otherwise CI becomes very slow).
- **Polyrepo** — a separate repository per service: independent releases and access rights, but changes affecting several services require coordinating several PRs and versions of shared libraries.

The choice is an organizational trade-off (see [[architecture]] on architecture reflecting team structure), not a question of "correctness".
