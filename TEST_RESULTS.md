# Test Results

| Check | Result | Details |
|---|---|---|
| `ruff check .` | PASS | All checks passed. |
| `mypy backend` | PASS | No issues in 97 source files after declaring pytesseract. |
| `pytest -vv --tb=short` | PASS | 195 passed, 0 failed, 0 skipped, 0 errors in 20.54s after the CI fix. |
| Isolated formerly hanging test | PASS | `tests/integration/test_agent_workflow.py::test_agent_workflow_full_lifecycle` passed in 1.03s outside the sandbox. |
| Frontend `npm run type-check` | PASS | TypeScript completed successfully. |
| Frontend `npm run test` | PASS | 7 files, 21 tests passed. |
| Frontend `npm run build` | PASS | Vite production bundle built successfully. |
| Docker Compose / image build | NOT TESTED | Docker daemon availability not confirmed in this pass. |
| Playwright against production | BLOCKED | Provider/service account access unavailable; no production workflow run. |
| Production smoke checks | NOT TESTED | Live endpoint fetch was inaccessible through the available web tool. |

Pytest totals: 195 passed, 0 failed, 0 skipped, 0 errors, 0 not executed. One Starlette/AnyIO deprecation warning was emitted.

## GitHub PR check investigation

- PR #1 head before this fix: `186245cb1d1603354d89400cc8a25479232f50a3`.
- Failed run: `49567167482`; failed job `Backend Linting & Static Type Safety` (`152622443524`).
- CI used Ubuntu 26.04.1, CPython 3.11.18, Ruff 0.17.7, and MyPy 2.4.1. Ruff passed. MyPy failed at `backend/ingestion/ocr.py:121` with `import-not-found` for `pytesseract` and an unused `import-untyped` ignore.
- Root cause: `pytesseract` was absent from `requirements.txt`; it was installed in the developer environment, masking the CI dependency gap. The ignore did not suppress the missing-module error.
- Fix: declare `pytesseract>=0.3.10,<0.4.0` as a runtime OCR dependency. Retain the narrow `import-untyped` ignore because this distribution has no type stubs/`py.typed`; after installation MyPy reports `import-untyped`, not `import-not-found`.
- Local checks previously passed because the local virtual environment already had pytesseract installed while GitHub Actions installs the declared requirements.
- Post-fix GitHub PR workflow run `49568777459` at code commit `4cef2c27de7d48ba1dee605637ca0ec65d86e678`: PASS. Backend lint/type safety, backend unit/integration tests, frontend TypeScript/Vite, Docker/Compose validation, and both Vercel statuses completed successfully.
