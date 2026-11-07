---
SCHEMA: 4
FORMAT: project-tracker
ID: BUG-01M6VMQV53NYFDQ2HGJPWPDJWJ
TYPE: bug
STATUS: IN_PROGRESS
PRIORITY: High
SEVERITY: High
EFFORT: S
OWNER: null
CONFIDENCE: Medium
TAGS:
- hybrid-fit
- rate-limit
- regression
RELATIONS:
  related:
  - BUG-01M18B55V86MQ82613W3GX9TD5
  - BUG-01M18B1K3BXGDTX977XA5WX5WD
AFFECTS:
  files:
  - api/app/routes/hybrid_fit.py
  - api/app/hybrid_fit/core.py
  - api/tests/test_hybrid_fit_rate_limit.py
  - api/tests/helpers/hybrid_fit_rate_limit_probe.py
  - api/AGENTS.md
  - scripts/smoke.sh
  - web/src/features/hybrid-fit/components/HybridFitPanel.tsx
LINKS: null
VERIFIED_BY: null
CREATED_BY: null
UPDATED_BY: null
CREATED_AT: '2026-11-07T18:36:08.739535+00:00'
UPDATED_AT: '2026-11-07T18:36:08.739535+00:00'
---

# Hybrid fit JSON endpoints fail during SlowAPI header injection

## Background

Six hybrid-fit JSON handlers omit FastAPI's injected response parameter. With rate-limit headers enabled, successful service results fail in SlowAPI and return HTTP 500. Test mode replaces the limiter with a no-op, concealing this defect.

## Investigation

SlowAPI's async wrapper calls the service successfully, then injects rate-limit
headers. When the result is a mapping, it looks up the handler's `response`
argument. All six hybrid-fit JSON handlers omit that argument, so injection
receives `None` and raises. The ZIP handler returns a concrete Response and is
unaffected. An isolated reproduction confirmed that the service completes
before failure and that the same payload succeeds without header injection.

The audit covered all 36 rate-limited handlers: the other 28 JSON handlers
already inject Response, and the two ZIP handlers return concrete Responses.
The pytest configuration and live smoke runner both selected the no-op test
limiter, concealing the missing arguments.

## Decision

Inject `response: Response` into the six affected handlers. Preserve route
payloads, authentication, service behavior, and rate limits. Exercise the real
limiter in an isolated regression process and in the live smoke server.

## Implementation

The six JSON handlers now accept FastAPI's injected Response. A subprocess
regression probe loads the real development application and limiter, stubs
service/auth/database dependencies, verifies successful payloads and rate-limit
headers for all six routes, and verifies the application's 429 response when
the create-session limit is exceeded. An ad hoc in-memory removal of the
parameters reproduces the original failure without changing source files.

The backend guide documents this SlowAPI contract. The live smoke API process
uses development mode with the existing temporary database and Turnstile
bypass, seeds an owned application without model inference, and checks the
authenticated hybrid-fit GET and rate headers through the web gateway.

The release gate exposed existing hybrid-fit lint blockers. Removed an unused
core import and an unused local binding while retaining `_current_fields`'s
validation call. Moved an existing React lint suppression to the state reset it
describes; component behavior is unchanged.

## Verification

Focused hybrid-fit API, skill contract, real-limiter, and abuse-prevention
tests: 25 passed. The regression probe also fails under an ad hoc in-memory
restoration of the missing-parameter defect.

The full backend run completed with 1,237 passed, 1 skipped, and 26 browser/PDF
failures caused by Playwright driver connections closing in the sandbox.
Rerunning the affected modules with browser execution permissions passed all
30 tests, including every previously failing case.

`./dev.sh --smoke` passed with local-server/browser execution permissions:
backend Ruff, frontend React Hooks lint, production build and TypeScript,
isolated migrations, and live same-origin authentication and hybrid-fit
rate-limit header checks. The generated route tree retains its pre-existing
unused ESLint suppression warning; no generated files were changed.

`git diff --check` passed.

## Follow-up
