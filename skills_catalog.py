# ============================================================
#  R.S. - Red Shirt AI Agent
#  skills_catalog.py — skills marketplace (installable skills)
#
#  OpenJarvis's differentiator: skills are NOT hardcoded. Each one is
#  a folder you can install from GitHub, a local path or a URL, and it
#  registers new tools into the brain at load time.
#
#     skills_store/
#       catalog.json          known sources (registry)
#       <skill_name>/
#         SKILL.md            what it does + how to use it
#         skill.py            SKILL dict (tools) + run() executor
#         .source.json        provenance (where it came from)
#
#  Contract for skill.py:
#     SKILL = {"name": ..., "description": ...,
#              "tools": [{"name","description","properties","required"}]}
#     def run(tool_name, args) -> str
#
#  Installed skills become first-class brain tools — the agent never
#  has to know the difference between a built-in and an installed one.
# ============================================================

import os
import re
import json
import time
import shutil
import zipfile
import tempfile
import subprocess
from datetime import datetime

import config


# ============================================================
#  PART 1 — DISCOVERY
# ============================================================

def _skill_dir(name):
    return os.path.join(config.SKILLS_DIR, os.path.basename(str(name)))


def _read_meta(name):
    """Provenance written at install time (.source.json)."""
    try:
        with open(os.path.join(_skill_dir(name), ".source.json"),
                  "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _write_meta(name, meta):
    try:
        with open(os.path.join(_skill_dir(name), ".source.json"),
                  "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=1)
    except Exception:
        pass


def _front_matter(md_text):
    """
    Reads the --- fenced block at the top of SKILL.md:
        ---
        name: pdf_tools
        description: Merge and split PDFs
        ---
    Returns {} when absent — a skill only needs skill.py to work.
    """
    m = re.match(r"\s*---\s*\n(.*?)\n---\s*\n", md_text, re.S)
    if not m:
        return {}
    meta = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            key, _, value = line.partition(":")
            meta[key.strip().lower()] = value.strip()
    return meta


def load(name):
    """
    Loads one installed skill.
    Returns {name, description, path, readme, tools, module} or None.
    Never raises — a broken skill must not break the brain.
    """
    folder = _skill_dir(name)
    readme_path = os.path.join(folder, "SKILL.md")
    module_path = os.path.join(folder, "skill.py")

    if not os.path.isfile(readme_path) and not os.path.isfile(module_path):
        return None

    readme, meta_text = "", {}
    if os.path.isfile(readme_path):
        try:
            with open(readme_path, "r", encoding="utf-8", errors="replace") as f:
                readme = f.read()
            meta_text = _front_matter(readme)
        except Exception:
            pass

    skill = {
        "name":        meta_text.get("name") or os.path.basename(folder),
        "description": meta_text.get("description", ""),
        "path":        folder,
        "readme":      readme,
        "tools":       [],
        "module":      None,
        "error":       None,
    }

    if os.path.isfile(module_path):
        try:
            module = _import_module(os.path.basename(folder), module_path)
            skill["module"] = module
            spec = getattr(module, "SKILL", None) or {}
            skill["tools"] = list(spec.get("tools", []))
            if not skill["description"]:
                skill["description"] = spec.get("description", "")
            if not skill["name"]:
                skill["name"] = spec.get("name", skill["name"])
        except Exception as e:
            skill["error"] = f"{type(e).__name__}: {e}"

    skill["source"] = _read_meta(name).get("source", "local")
    return skill


def _import_module(name, path):
    """Imports skill.py under a unique, collision-free module name."""
    import importlib.util
    safe = "rs_skill_" + re.sub(r"\W+", "_", str(name))
    spec = importlib.util.spec_from_file_location(safe, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def list_installed():
    """Every valid skill folder in skills_store/."""
    out = []
    try:
        entries = sorted(os.listdir(config.SKILLS_DIR))
    except Exception:
        return out

    for entry in entries:
        if entry.startswith(".") or entry in ("catalog.json",):
            continue
        folder = os.path.join(config.SKILLS_DIR, entry)
        if not os.path.isdir(folder):
            continue
        skill = load(entry)
        if skill:
            out.append(skill)
    return out


def tool_definitions():
    """
    Flat OpenAI-style tool list from every installed skill.
    brain.py appends this to its own TOOLS at load time.
    """
    defs = []
    for skill in list_installed():
        if skill.get("error"):
            continue
        for tool in skill["tools"]:
            name = tool.get("name")
            if not name:
                continue
            defs.append({
                "type": "function",
                "function": {
                    "name":        name,
                    "description": f"[skill:{skill['name']}] "
                                   + (tool.get("description") or skill["description"]),
                    "parameters": {
                        "type":       "object",
                        "properties": tool.get("properties") or {},
                        "required":   tool.get("required") or [],
                    },
                },
            })
    return defs


def has_tool(name):
    """Is this tool name provided by an installed skill?"""
    return any(t["function"]["name"] == name for t in tool_definitions())


def run(tool_name, args):
    """Dispatches a skill tool call to its skill.py run() executor."""
    for skill in list_installed():
        if skill.get("error") or not skill.get("module"):
            continue
        if any(t.get("name") == tool_name for t in skill["tools"]):
            executor = getattr(skill["module"], "run", None)
            if executor is None:
                return (f"Skill '{skill['name']}' defines {tool_name} but has no "
                        f"run() function — the skill is incomplete.")
            return str(executor(tool_name, args or {}))[:3000]
    return f"Unknown skill tool: {tool_name}"


def skills_prompt_block():
    """
    Compact skill guidance for the brain's system prompt.

    This is injected into EVERY request, so it must be cheap: the old
    version pasted whole SKILL.md files (front-matter, headings, prose)
    and cost ~514 tokens per call. The tool definitions already carry
    each tool's description with a "[skill:name]" marker — all this
    block needs to add is WHEN to reach for the skill, in one line.
    """
    lines = []
    for skill in list_installed():
        if skill.get("error"):
            continue
        names = ", ".join(t.get("name", "?") for t in skill["tools"])
        if not names:
            continue

        # One line of guidance: the front-matter description if present,
        # else the first prose line of SKILL.md, else the skill name.
        hint = (skill.get("description") or "").strip()
        if not hint and skill.get("readme"):
            for raw in skill["readme"].splitlines():
                text = raw.strip().lstrip("#").strip()
                if len(text) > 20 and not text.startswith(("---", "`", "-")):
                    hint = text
                    break
        hint = (hint or skill["name"]).replace("\n", " ")[:120]

        lines.append(f"- {skill['name']}: {names} — {hint}")

    if not lines:
        return ""
    return ("\n\n--- INSTALLED SKILLS (use these tools when they fit) ---\n"
            + "\n".join(lines)
            + "\n--- END SKILLS ---\n")


# ============================================================
#  PART 2 — INSTALL / UNINSTALL / SYNC
# ============================================================

def _stage(source_dir, name=None, source="local"):
    """
    Copies a folder that already contains SKILL.md/skill.py into
    skills_store/. Returns (ok, message).
    """
    if not os.path.isdir(source_dir):
        return False, f"Not a folder: {source_dir}"

    has_skill = (os.path.isfile(os.path.join(source_dir, "SKILL.md")) or
                 os.path.isfile(os.path.join(source_dir, "skill.py")))
    if not has_skill:
        return False, ("No SKILL.md or skill.py in that folder — "
                       "it does not look like an RS skill.")

    name = name or os.path.basename(os.path.normpath(source_dir))
    name = re.sub(r"\W+", "_", str(name)).strip("_").lower()
    if not name:
        return False, "Could not derive a skill name."

    target = _skill_dir(name)
    if os.path.isdir(target):
        shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(source_dir, target)

    _write_meta(name, {"source": source, "path": source_dir,
                       "installed_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")})
    return True, f"Installed skill '{name}' into {target}"


def install(source, name=None):
    """
    Installs a skill from any of:
       github:owner/repo        git clone, then take the skill folder(s)
       https://....zip          download + extract
       C:/path/to/skill-folder  copy it directly
    Returns (ok, message) — same shape as every other RS command.
    """
    source = str(source).strip()

    # ── local folder ──
    if os.path.isdir(source):
        if os.path.isfile(os.path.join(source, "skill.py")) or \
           os.path.isfile(os.path.join(source, "SKILL.md")):
            return _stage(source, name=name, source=source)
        # a repo root containing skills/ subfolders
        found = _find_skill_folders(source)
        if not found:
            return False, f"No skill folder found under {source}"
        return _install_many(found, source)

    # ── GitHub ──
    if source.startswith("github:"):
        return _install_github(source[len("github:"):], name)

    # ── plain git URL ──
    if source.endswith(".git") or source.startswith("git@"):
        return _install_git(source, name)

    # ── zip over HTTP ──
    if source.startswith("http") and ".zip" in source.split("?")[0].lower():
        return _install_zip(source, name)

    if source.startswith("http"):
        # a raw SKILL.md/skill.py URL pair isn't a thing — try git instead
        return _install_git(source, name)

    return False, (f"Unrecognized source '{source}'. Use "
                   f"github:owner/repo, a git/zip URL, or a local folder.")


def _find_skill_folders(root, max_depth=3):
    """Finds folders under `root` that contain a SKILL.md or skill.py."""
    hits = []
    root = os.path.normpath(root)
    for dirpath, dirnames, filenames in os.walk(root):
        depth = dirpath.replace(root, "").count(os.sep)
        if depth >= max_depth:
            dirnames[:] = []
            continue
        # skip vendored/VCS noise
        dirnames[:] = [d for d in dirnames
                       if d not in (".git", "node_modules", "__pycache__",
                                    ".venv", "venv", "tests")]
        if "skill.py" in filenames or "SKILL.md" in filenames:
            hits.append(dirpath)
            dirnames[:] = []        # don't descend into the skill itself
    return hits


def _install_many(folders, source):
    installed, errors = [], []
    for folder in folders:
        ok, msg = _stage(folder, source=source)
        (installed if ok else errors).append(msg)
    if not installed:
        return False, "Nothing installed. " + " | ".join(errors[:3])
    text = f"Installed {len(installed)} skill(s): " + \
           ", ".join(os.path.basename(_skill_dir_from_msg(m)) for m in installed)
    if errors:
        text += f"  ({len(errors)} skipped: {errors[0]})"
    return True, text


def _skill_dir_from_msg(message):
    m = re.search(r"skills_store[/\\]([\w\-]+)", message)
    return m.group(0) if m else ""


def _clone(url, name=None, depth=1):
    """Shallow-clones into a temp dir. Returns (path, message)."""
    tmp = tempfile.mkdtemp(prefix="rs_skill_")
    cmd = ["git", "clone", "--depth", str(depth)]
    if name:
        cmd += ["--branch", str(name)]
    cmd += [url, os.path.join(tmp, "repo")]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              timeout=180,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except FileNotFoundError:
        return None, "git is not installed — install Git to clone skills."
    except subprocess.TimeoutExpired:
        return None, "git clone timed out after 180s."
    if proc.returncode != 0:
        return None, (proc.stderr or proc.stdout or "git clone failed").strip()[:300]
    return os.path.join(tmp, "repo"), ""


def _install_github(slug, name=None):
    slug = slug.strip().strip("/")
    if slug.startswith("https://github.com/"):
        slug = slug[len("https://github.com/"):]
    if slug.endswith(".git"):
        slug = slug[:-4]
    if slug.count("/") != 1:
        return False, f"Expected github:owner/repo, got '{slug}'"
    return _install_git(f"https://github.com/{slug}.git", name)


def _install_git(url, name=None):
    path, err = _clone(url)
    if not path:
        return False, err

    # exact skill folder at the repo root?
    if os.path.isfile(os.path.join(path, "skill.py")) or \
       os.path.isfile(os.path.join(path, "SKILL.md")):
        return _stage(path, name=name, source=url)

    folders = _find_skill_folders(path)
    if not folders:
        return False, (f"Cloned {url} but found no SKILL.md/skill.py in it — "
                       f"not an RS skill repository.")
    return _install_many(folders, url)


def _install_zip(url, name=None):
    tmp = tempfile.mkdtemp(prefix="rs_skill_zip_")
    archive = os.path.join(tmp, "skill.zip")
    try:
        import requests
        r = requests.get(url, timeout=60, stream=True)
        r.raise_for_status()
        with open(archive, "wb") as f:
            for chunk in r.iter_content(65536):
                f.write(chunk)
    except Exception as e:
        return False, f"Download failed: {e}"

    extract = os.path.join(tmp, "x")
    try:
        with zipfile.ZipFile(archive) as z:
            z.extractall(extract)
    except Exception as e:
        return False, f"Not a valid zip: {e}"

    # a zip of a single folder usually has one top-level dir
    entries = [os.path.join(extract, e) for e in os.listdir(extract)]
    if len(entries) == 1 and os.path.isdir(entries[0]):
        extract = entries[0]

    if os.path.isfile(os.path.join(extract, "skill.py")) or \
       os.path.isfile(os.path.join(extract, "SKILL.md")):
        return _stage(extract, name=name, source=url)

    folders = _find_skill_folders(extract)
    if not folders:
        return False, "The zip contains no SKILL.md/skill.py."
    return _install_many(folders, url)


def uninstall(name):
    """Removes an installed skill. Returns (ok, message)."""
    folder = _skill_dir(name)
    if not os.path.isdir(folder):
        return False, f"No skill named '{name}' installed."
    try:
        shutil.rmtree(folder)
        return True, f"Uninstalled '{name}'."
    except Exception as e:
        return False, f"Could not remove {folder}: {e}"


def sync():
    """
    Re-installs every skill that came from a remote source, so
    `rs skill sync` pulls updates. Returns (ok, message).
    """
    updated, failed, local = [], [], 0

    for skill in list_installed():
        meta  = _read_meta(skill["name"])
        source = meta.get("source", "local")
        if not str(source).startswith(("http", "github:")) and \
           not str(source).endswith(".git"):
            local += 1
            continue

        ok, msg = install(source, name=skill["name"])
        (updated if ok else failed).append(skill["name"])

    parts = []
    if updated:
        parts.append(f"updated {len(updated)}: {', '.join(updated)}")
    if failed:
        parts.append(f"failed {len(failed)}: {', '.join(failed)}")
    if local:
        parts.append(f"{local} local skill(s) untouched")
    if not parts:
        return True, "Nothing to sync — no skills installed."
    return not failed, "Sync — " + "; ".join(parts)


# ============================================================
#  PART 3 — REGISTRY (catalog.json) + SEED SKILLS
# ============================================================

DEFAULT_CATALOG = [
    {"name": "system_reporter",
     "source": "builtin",
     "description": "Deep machine report: hardware, OS, processes, network."},
    {"name": "text_tools",
     "source": "builtin",
     "description": "Word/char counts, case conversion, find & replace."},
    {"name": "git_helper",
     "source": "builtin",
     "description": "Status, diff, log summaries for the current repo."},
]


def load_catalog():
    """Known skill sources — what `rs skill list` shows as available."""
    try:
        with open(config.CATALOG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list) and data:
            return data
    except Exception:
        pass
    save_catalog(DEFAULT_CATALOG)
    return list(DEFAULT_CATALOG)


def save_catalog(entries):
    try:
        os.makedirs(os.path.dirname(config.CATALOG_PATH), exist_ok=True)
        with open(config.CATALOG_PATH, "w", encoding="utf-8") as f:
            json.dump(entries, f, ensure_ascii=False, indent=1)
        return True
    except Exception as e:
        print(f"Catalog error: {e}")
        return False


def catalog_add(name, source, description=""):
    entries = load_catalog()
    entries = [e for e in entries if e.get("source") != source]
    entries.append({"name": name, "source": source,
                    "description": description,
                    "added": datetime.now().strftime("%Y-%m-%d")})
    save_catalog(entries)
    return True, f"Catalogued '{name}' from {source}"


def seed_builtins(force=False):
    """
    First-run convenience: copy the bundled skills_seed/ skills into
    skills_store/ so `rs skill list` is never empty on a fresh clone.
    """
    seed_root = config.path("skills_seed")
    if not os.path.isdir(seed_root):
        return 0
    planted = 0
    for entry in sorted(os.listdir(seed_root)):
        src = os.path.join(seed_root, entry)
        if not os.path.isdir(src):
            continue
        if os.path.isdir(_skill_dir(entry)) and not force:
            continue
        ok, _ = _stage(src, name=entry, source="builtin")
        planted += 1 if ok else 0
    return planted


def status():
    """One-line summary for the HUD / `rs skill list`."""
    installed = list_installed()
    broken = [s for s in installed if s.get("error")]
    tools = sum(len(s["tools"]) for s in installed)
    line = (f"{len(installed)} skill(s) · {tools} tool(s)")
    if broken:
        line += f" · {len(broken)} broken ({broken[0]['name']}: {broken[0]['error']})"
    return line


def install_report():
    """Multi-line report for the CLI."""
    installed = list_installed()
    lines = []
    for s in installed:
        mark = "✗" if s.get("error") else "●"
        tools = ", ".join(t.get("name", "?") for t in s["tools"]) or "—"
        lines.append(f"  {mark} {s['name']:20s} {s['description'][:52]}")
        lines.append(f"      tools: {tools}")
        if s.get("error"):
            lines.append(f"      error: {s['error']}")
        if s.get("source") and s["source"] != "local":
            lines.append(f"      source: {s['source']}")
    if not lines:
        lines.append("  (none installed — try: rs skill install github:owner/repo)")
    return "\n".join(lines)
