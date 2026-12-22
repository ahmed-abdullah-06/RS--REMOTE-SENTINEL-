---
name: system_reporter
description: Deep machine report — hardware, OS, processes, network.
---

# system_reporter

A structured look at the machine RS is running on. Deeper than the
built-in `get_system_info`: it adds top processes, network interfaces
and uptime in one call.

## Tools

- `system_report(section, top)` — `section` is one of
  `all`, `hardware`, `os`, `processes`, `network`, `uptime`.
- `top_processes(count, sort_by)` — busiest processes by
  `cpu`, `ram` or `name`.

## When to use

Health questions, "why is this slow", spec checks, and anything the
monitoring agent needs in more detail than a snapshot gives.
