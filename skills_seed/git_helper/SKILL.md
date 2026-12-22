---
name: git_helper
description: Status, diff and log summaries for the current repository.
---

# git_helper

Read-only Git reporting. It never stages, commits or pushes — if the
user wants to change the repo, use `run_shell` with an explicit git
command so they can see exactly what will run.

## Tools

- `git_status(path)` — branch, staged/modified/untracked counts.
- `git_log(path, limit)` — short one-line history.
- `git_diff(path, stat_only)` — what changed, or just the stat summary.

## When to use

Answering "what state is my repo in?" without burning an agent step
on shell output parsing. For writing commits or resolving conflicts,
use `run_shell` instead.
