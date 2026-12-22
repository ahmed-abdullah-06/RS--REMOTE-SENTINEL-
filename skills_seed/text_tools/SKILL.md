---
name: text_tools
description: Word/char counts, case conversion, find & replace on text.
---

# text_tools

String utilities for when you need to measure or transform text
without writing code.

## Tools

- `text_stats(text)` — words, characters, lines, reading time.
- `text_transform(text, mode)` — mode is one of:
  `upper`, `lower`, `title`, `snake`, `camel`, `kebab`.
- `text_replace(text, find, replace, ignore_case)` — literal find/replace.

## When to use

Use these for quick text chores. For anything structural (parsing,
regex over files, restructuring), write Python with `run_python`
instead — it will be faster than chaining these.
