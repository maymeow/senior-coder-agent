---
name: code-review
description: Review a diff or pull request for correctness, regressions, security impact, and missing tests. Use when asked to review code or before finalizing a change.
---

1. Read the repository guidance, the complete diff, and enough surrounding code and tests to understand the change.
2. Compare the implementation with the requested behavior. Report only concrete findings, ordered by severity, with file and line references.
3. Check error paths, compatibility, concurrency, security impact, secrets, and unrelated edits.
4. Check that tests cover the changed behavior and important edge cases. Run relevant read-only checks when useful.
5. Do not edit files during a review unless the user asked for fixes. Before finalizing your own change, fix demonstrated in-scope issues or report them plainly.
6. If no findings remain, say so and list any residual risks or untested areas.
