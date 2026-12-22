# ============================================================
#  skill: text_tools — string utilities
#  Installed by rs skill install (bundled seed skill)
#
#  Contract: SKILL describes the tools, run() executes them.
# ============================================================

import re


SKILL = {
    "name": "text_tools",
    "description": "Word/char counts, case conversion, find & replace.",
    "tools": [
        {
            "name": "text_stats",
            "description": "Count words, characters, lines and reading time of a text.",
            "properties": {"text": {"type": "string", "description": "Text to measure"}},
            "required": ["text"],
        },
        {
            "name": "text_transform",
            "description": "Convert text case/format: upper, lower, title, snake, camel, kebab.",
            "properties": {
                "text": {"type": "string", "description": "Text to convert"},
                "mode": {"type": "string",
                         "description": "upper | lower | title | snake | camel | kebab",
                         "enum": ["upper", "lower", "title", "snake", "camel", "kebab"]},
            },
            "required": ["text", "mode"],
        },
        {
            "name": "text_replace",
            "description": "Literal find & replace over a text.",
            "properties": {
                "text": {"type": "string"},
                "find": {"type": "string", "description": "Text to look for"},
                "replace": {"type": "string", "description": "Replacement"},
                "ignore_case": {"type": "boolean", "default": False},
            },
            "required": ["text", "find", "replace"],
        },
    ],
}


def _snake(s):
    s = re.sub(r"[\s\-]+", "_", s.strip())
    s = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", s)
    return re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", s).lower().strip("_")


def _camel(s):
    parts = re.split(r"[\s_\-]+", s.strip())
    if not parts:
        return ""
    return parts[0].lower() + "".join(p.capitalize() for p in parts[1:])


def run(tool, args):
    if tool == "text_stats":
        text = str(args.get("text", ""))
        words = len(text.split())
        lines = text.count("\n") + 1 if text else 0
        minutes = max(1, round(words / 200))
        return (f"{words} words · {len(text)} characters · {lines} lines · "
                f"~{minutes} min read")

    if tool == "text_transform":
        text = str(args.get("text", ""))
        mode = str(args.get("mode", "")).lower()
        if mode == "upper":   return text.upper()
        if mode == "lower":   return text.lower()
        if mode == "title":   return text.title()
        if mode == "snake":   return _snake(text)
        if mode == "camel":   return _camel(text)
        if mode == "kebab":   return _snake(text).replace("_", "-")
        return f"Unknown mode '{mode}'. Use upper, lower, title, snake, camel or kebab."

    if tool == "text_replace":
        text = str(args.get("text", ""))
        find = str(args.get("find", ""))
        repl = str(args.get("replace", ""))
        if not find:
            return "Nothing to find."
        flags = re.IGNORECASE if args.get("ignore_case") else 0
        out = re.sub(re.escape(find), lambda _: repl, text, flags=flags)
        return f"Replaced {text.count(find) if not flags else len(re.findall(re.escape(find), text, flags))} occurrence(s).\n{out}"

    return f"text_tools has no tool '{tool}'."
