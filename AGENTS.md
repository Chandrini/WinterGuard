# Instructions for Codex and Claude Code

Read CONSTRAINTS.md, HANDOFF.md, docs/PLAN.md, contracts/README.md and your assigned docs/progress file at startup and after context compaction. Apply the same scope to tools and subagents. If the files are missing, identify the gap and do not infer a release or change approval.

Check branch, status and existing changes. State your role, issue, files, impact, tests and rollback. Start read-only. Respect the explicit approval stages in CONSTRAINTS.md. Work only in the assigned area. Never use a personal cloud session or read credentials. No real device control. No direct changes to main. Use synthetic test data. Work locally and keep existing user edits.

With authorization, run python tools/check.py and the relevant domain tests. Record exactly what passed, what is blocked, files changed and the next reproducible step in your own progress file before ending a milestone. The integrator maintains HANDOFF.md. Updating documentation is not authority to change project scope.
