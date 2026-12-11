# Instructions for coding agents

The working rules, conventions and commands for this repository are in
[`CLAUDE.md`](CLAUDE.md). They apply to every agent, not only Claude. In short:

1. Read `docs/plans/2026-12-11-v3-react-python-plan.md` and the decision records in
   `docs/decisions/` before changing anything.
2. Design first: no code, dependency or config change in a stage before the user approves
   its stage sheet and decision record.
3. Only the dependencies approved in `docs/decisions/0001-v3-architecture.md`.
4. Tests first; keep `pytest`, `ruff`, `mypy` and the web typecheck and tests green.
5. No git commands, commits or pushes unless the user asks.
