---
name: test-strategy
description: Plan and execute verification for a code change. Use when implementing, fixing, or reviewing tests and checks.
---

1. Map the change to its risks, inspect the project manifests and guidance, and identify the verification commands used by that project. Do not assume a language or toolchain.
2. Run the narrowest useful test first. Expand to relevant lint, typecheck, build, and integration checks when the risk warrants them, using the project's own commands or the operator-configured verification commands.
3. Follow the repository's existing test patterns. Add a focused regression test for a bug and avoid brittle mocks or tests that only restate the implementation.
4. Read actual exit codes and output. Never claim a check ran or passed without evidence.
5. Separate in-scope failures from unrelated or blocked failures. Fix demonstrated in-scope causes; report the exact command and concise error for the rest.
6. Report the exact commands, results, and remaining coverage gaps. Do not change dependencies or CI configuration to make a check pass.
