---
name: systematic-debugging
description: Reproduce and isolate software failures before editing. Use for bugs, failing tests, crashes, and regressions.
---

1. Capture the exact error, expected and actual behavior, relevant environment, and recent changes.
2. Reproduce the failure with the narrowest reliable case and preserve the evidence.
3. Form a hypothesis from the code, logs, and test output. Change one variable at a time and compare results.
4. Fix the demonstrated root cause and add a focused regression test. Avoid speculative rewrites or dependency changes.
5. If you cannot reproduce the failure, report what you tried and the exact information needed to continue. Keep unrelated failures separate.
