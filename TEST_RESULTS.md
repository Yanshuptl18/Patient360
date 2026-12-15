# Test Results

| Check | Result | Details |
|---|---|---|
| `ruff check .` | PASS | All checks passed. |
| `mypy backend` | PASS | No issues in 98 source files. |
| `pytest -vv --tb=short` | PASS | 195 passed, 0 failed, 0 skipped, 0 errors in 22.03s. |
| Isolated formerly hanging test | PASS | `tests/integration/test_agent_workflow.py::test_agent_workflow_full_lifecycle` passed in 1.03s outside the sandbox. |
| Frontend `npm run type-check` | PASS | TypeScript completed successfully. |
| Frontend `npm run test` | PASS | 7 files, 21 tests passed. |
| Frontend `npm run build` | PASS | Vite production bundle built successfully. |
| Docker Compose / image build | NOT TESTED | Docker daemon availability not confirmed in this pass. |
| Playwright against production | BLOCKED | Provider/service account access unavailable; no production workflow run. |
| Production smoke checks | NOT TESTED | Live endpoint fetch was inaccessible through the available web tool. |

The first clean-branch run exposed a race: background ingestion could complete before the duplicate active-job request. The test now holds dispatch so it deterministically checks queued-job deduplication. Final clean-branch suite: 195 passed, 0 failed, 0 skipped, 0 errors, 0 not executed. One Starlette/AnyIO deprecation warning was emitted. The original 243-test branch suite was not used as the clean-main acceptance count.
