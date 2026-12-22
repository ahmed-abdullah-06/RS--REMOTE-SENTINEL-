# ============================================================
#  skill: git_helper — read-only Git reporting
#  Installed by rs skill install (bundled seed skill)
# ============================================================

import os
import subprocess

import config


SKILL = {
    "name": "git_helper",
    "description": "Status, diff and log summaries for the current repository.",
    "tools": [
        {"name": "git_status",
         "description": "Branch, and how many files are staged/modified/untracked.",
         "properties": {"path": {"type": "string",
                                 "description": "Repo path (defaults to the RS folder)"}},
         "required": []},
        {"name": "git_log",
         "description": "Short one-line commit history.",
         "properties": {"path": {"type": "string"},
                        "limit": {"type": "integer", "default": 10}},
         "required": []},
        {"name": "git_diff",
         "description": "Uncommitted changes, optionally as a stat summary only.",
         "properties": {"path": {"type": "string"},
                        "stat_only": {"type": "boolean", "default": True}},
         "required": []},
    ],
}

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _git(args, cwd, timeout=30):
    """Runs one git command. Returns (returncode, output)."""
    cwd = cwd or config.BASE_DIR
    if not os.path.isdir(cwd):
        return 1, f"Not a folder: {cwd}"
    try:
        proc = subprocess.run(["git"] + args, cwd=cwd, capture_output=True,
                              text=True, encoding="utf-8", errors="replace",
                              timeout=timeout, creationflags=_NO_WINDOW)
    except FileNotFoundError:
        return 1, "git is not installed on this machine."
    except subprocess.TimeoutExpired:
        return 1, f"git {' '.join(args)} timed out."
    out = (proc.stdout or "") + (("\n" + proc.stderr) if proc.stderr else "")
    return proc.returncode, out.strip()


def run(tool, args):
    cwd = args.get("path") or config.BASE_DIR

    if tool == "git_status":
        code, branch = _git(["rev-parse", "--abbrev-ref", "HEAD"], cwd)
        if code != 0:
            return f"Not a git repository ({cwd}).\n{branch}"
        code, porcelain = _git(["status", "--porcelain"], cwd)
        lines = [l for l in porcelain.splitlines() if l.strip()]

        staged = sum(1 for l in lines if l[:2].strip() and l[0] in "MADR")
        modified = sum(1 for l in lines if "M" in l[:2] or "T" in l[:2])
        untracked = sum(1 for l in lines if l.startswith("??"))
        conflict = sum(1 for l in lines if l[:2] in ("UU", "AA", "DD"))

        head = f"Branch: {branch.strip()}"
        if not lines:
            return head + "\nWorking tree clean."
        detail = (f"{staged} staged · {modified} modified · "
                  f"{untracked} untracked · {conflict} conflicted")
        preview = "\n".join(f"  {l}" for l in lines[:15])
        more = f"\n  … {len(lines) - 15} more" if len(lines) > 15 else ""
        return f"{head}\n{detail}\n{preview}{more}"

    if tool == "git_log":
        limit = int(args.get("limit", 10) or 10)
        limit = max(1, min(limit, 50))
        code, out = _git(["log", f"-{limit}", "--oneline", "--no-decorate"], cwd)
        if code != 0:
            return out or "No commits yet."
        return out or "No commits yet."

    if tool == "git_diff":
        args_list = ["diff", "--stat"] if args.get("stat_only", True) \
            else ["diff", "--no-color"]
        code, out = _git(args_list, cwd)
        if code != 0:
            return out or "git diff failed."
        return out or "No uncommitted changes."

    return f"git_helper has no tool '{tool}'."
