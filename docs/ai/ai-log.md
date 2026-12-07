# AI-use log

Tool: Claude (Anthropic), chat interface, used as development support.

| Date | Purpose | What was produced | How it was checked / changed / rejected |
|---|---|---|---|
| 2026-10-28 | Planning and repository setup guidance | Checkpoint plan, issue and decision-record drafts | confirmed API parameters against live responses |
| 2026-10-28 | Time-alignment decision (0002) | Draft decision record | Checked against real API samples (15-min weather vs hourly air-quality interval) |
| 2026-10-28 | SQLite schema, migration runner, schema tests | Draft SQL and Python | Ran `pytest`; files were first in the wrong folders (a `src` folder inside `migrations`), found with `dir /s /b`, moved `db.py` to `src\uzair\`; 9 tests passed |
| 2026-10-28 | Validation, collector, CLI, offline tests | validate.py, collector.py, query.py, cli.py, 16 tests | Ran on my machine; fixed 2 import/path errors (details below); live demo and database checks passed; commit 4572c05 |
| 2026-11-02 | Windows Task Scheduler setup | Used Claude's guidance to configure Windows Task Scheduler for automatic hourly execution of the UzAir data collector. | Followed the instructions, configured the scheduled task and checked its execution and collection logs. |

## 2026-10-28 — Validation, Collector and CLI

### Problem 1: Test imports failed

**Problem:** When I ran `python -m pytest -v`, two test modules failed with `ModuleNotFoundError: No module named 'conftest'`.

**My investigation:** I checked the test files and project structure. The issue was related to how helper modules were imported within the `tests` package.

**AI-assisted solution:** I used AI to understand the difference between top-level and relative imports in a Python package. I changed the imports to `from .conftest import ...` in both test modules.

**Verification:** I reran the test suite and confirmed that all 25 tests passed.

### Problem 2: The CLI could not find the Python package

**Problem:** Running `python -m uzair.cli collect` failed with `No module named 'uzair'`.

**My investigation:** I checked the project structure and found that `pytest.ini` configured `pythonpath = src`, but this setting did not apply to regular Python commands.

**AI-assisted solution:** I used AI to understand Python package installation and configured the project for editable installation using `pyproject.toml` and `pip install -e .`.

**Verification:** After installation, I checked that the CLI commands and test suite worked without manually setting `PYTHONPATH`.

### Reflection

I first investigated the errors by checking file locations, imports, and command behavior. I then used AI to understand the underlying Python packaging concepts and implement appropriate fixes. This helped me distinguish between pytest configuration and Python's package discovery mechanism.

### Hourly behavior check (2026-10-28, 15:05 Tashkent)

I assumed that hourly polling creates a new row each hour and that
`is_native_step` is 1 only on 3-hourly UTC boundaries. I tested this with
a second collect at 10:05Z: 8 of 8 cities were stored with valid=10:00Z
and native=0 (the earlier 09:00Z rows have native=1). The assumption was
confirmed. Native-only analysis will have at most 56 rows per city over
7 days.

## ChatGPT assistance

Tool: ChatGPT (OpenAI), chat interface.

| Date | Purpose | Assistance provided | Verification and my contribution |
|---|---|---|---|
| 2026-11-03 | Module Leader clarification and analysis protocol | Helped interpret the Module Leader's email on native three-hourly analysis, hourly sensitivity analysis, exact t+6 h matching and sample-size reporting. Helped translate these requirements into documentation changes for the analysis protocol. | The Module Leader's written email was treated as the authoritative requirement. I reviewed and applied the documentation changes. |
| 2026-11-04 | CP1 documentation and evidence review | Helped review the CP1 checkpoint addendum, evidence register, decision record and manual baseline. Helped identify documentation inconsistencies and clarify the manual baseline transcription result. | Repository files, Git history and command outputs were checked. I confirmed that the manual baseline contained 9 correct entries and 1 incorrect entry out of 10. |

ChatGPT suggestions were treated as assistance rather than evidence. Final documentation claims were checked against repository files, Git history, command outputs and the Module Leader's written instructions. Unverified results were not reported as completed.

### 2026-11-10: CP2 evidence review and documentation

Tool: ChatGPT (OpenAI), chat interface.

Purpose: Review the Checkpoint 2 evidence and documentation against the actual repository state, command outputs and the Module Leader's late-freeze instructions.

Assistance provided:
- Reviewed the CP2 checkpoint draft, coverage and audit evidence, incident records and AI-use log.
- Helped distinguish observed coverage figures from earlier estimates: 1,311 valid primary rows, 302/336 hourly test pairs and 88/112 native three-hourly test pairs.
- Helped document the 6 November partial poll, the 8 November DNS failures and the two missed polls with UTC and Asia/Tashkent times.
- Identified that the available Task Scheduler evidence did not establish the cause of the two missed polls; the cause was therefore recorded as unknown.
- Advised not to run preparation or snapshot commands before the late-freeze decision and required checks were documented.

My verification and contribution:
I ran the commands in the development repository and supplied their outputs. I reviewed and corrected the incident and checkpoint documentation. The test suite returned 82 passed, and the assessed database verification reported 2,638 raw responses checked with 0 hash mismatches. ChatGPT did not independently run these commands or inspect the live database.

### 2026-11-11: Stakeholder queries and tests

Tool: Claude (Anthropic), AI assistant.

Purpose: Assist with drafting the read-only stakeholder queries and their tests for the CP2 monitoring work.

Assistance provided:
- Helped draft `monitoring/queries.py` and `tests/test_queries.py`.
- The initial suggestions did not fully match the project's actual database structure and requirements.

My review and contribution:

My changes were limited to targeted corrections rather than substantial edits to both files:
- Updated the relevant docstring in `monitoring/queries.py`.
- Corrected the quarantine accounting to count unique requests.
- Added one corresponding test in `tests/test_queries.py`.

I reviewed the AI-generated suggestions critically and did not treat them as verified evidence.

| 2026-11-18 | CP3 analysis protocol and implementation decisions (Decision 0010) | Review of preprocessing, model configuration, evaluation safeguards, inference and robustness procedures | Used ChatGPT to discuss and critically review the implementation plan. Final decisions and repository changes were reviewed and made by the author. |

### 2026-11-19: Retrospective record of CP2 assistance

Tool: Claude (Anthropic), AI assistant.

**Work period:** 2026-11-08 to 2026-11-11. This entry was added retrospectively on 2026-11-19 after comparing the AI-use log with `docs/cp2.md`.

**Assistance provided:**
- Helped draft the first set of `monitoring/` tools and their tests, including coverage, audit, preparation, snapshot and stakeholder-query work.
- Helped draft boundary tests for temperature, pressure and wind direction.
- Assisted with `monitoring/queries.py` and its tests (also recorded in the separate 2026-11-11 entry above).
- Helped prepare drafts of Decisions 0008 and 0009 and GitHub issue descriptions.

**My verification and contribution:**

I reviewed and adapted the suggestions to the actual repository and project requirements. I ran the commands and tests myself and checked the resulting outputs. The CP2 documentation and repository evidence were used to verify the scope of this retrospective entry. AI suggestions were treated as development assistance, not as evidence of successful execution.

### 2026-11-22: CP3 implementation review and testing

Tool: ChatGPT (OpenAI), chat interface.

Purpose: Obtain development support while implementing and testing the CP3 model-selection pipeline.

Assistance provided:
- Discussed the implementation requirements in Decisions 0009 and 0010.
- Reviewed code that I wrote for the analysis data layer, preprocessing, model selection and synthetic tests.
- Helped examine implementation choices, identify potential issues and interpret test results.
- Discussed the population-standard-deviation rule (`ddof=0`) and its consistency with Decision 0010.

My verification and contribution:

I wrote and modified the project code myself. I shared relevant code and command outputs for review, considered the feedback, and made the repository changes. I ran the tests locally using the project's virtual environment. The selection tests returned 18 passed, and the full test suite returned 128 passed. I checked the changes and committed and pushed them as `11dec23`.

No assessed-snapshot model selection or test-period evaluation had been run at this stage. ChatGPT provided discussion and review support; it did not write the implementation or independently execute the project commands.

### 2026-11-24: CP3 evaluation guard, decisions and verification

Tool: ChatGPT (OpenAI), chat interface.

Purpose: Review and complete the CP3 evaluation safeguards and decision
documentation before assessed-snapshot model selection.

Assistance provided:
- Reviewed the evaluation guard and post-test behaviour, including the
  distinction between frozen paths and files that may change after the
  first test evaluation.
- Helped identify gaps in regression-test coverage and review the
  implementation against Decisions 0011 and 0012.
- Helped check the CLI interfaces and prepare accurate CP3 pipeline
  documentation.

My verification and contribution:

I reviewed the suggestions, made the repository changes myself, and ran the commands locally. The full test suite returned 284 passed with 2 warnings. I checked the Git diff and decision documentation and verified the CLI help outputs. ChatGPT provided review, explanations and command guidance; it did not independently modify the repository or execute project commands.

Tool: Claude (Anthropic), AI assistant.

Assistance provided:
- Conducted repository reviews of the CP3 decisions, protocol,
  provenance, freeze and evaluation implementation.
- Ran tests and a synthetic rehearsal of evaluation and inference using
  9,999 replications.
- Proposed the post-test guard rule, related regression-test changes
  and wording for Decisions 0011 and 0012.

My verification and contribution:

I reviewed and adapted the suggestions to the repository and project
requirements, made the final documentation and code changes, and
verified the results locally. The synthetic rehearsal used synthetic
fixtures only; it was not an assessed-snapshot evaluation.

No assessed-snapshot model selection, freeze or test-period evaluation
had been run by the end of this work.

## 2026-11-25: Minor documentation and consistency review

Tool: ChatGPT (OpenAI), chat interface.

ChatGPT was used for limited review and guidance on a few minor documentation and consistency issues during this session. In this session I made the repository changes, ran the selection and freeze operations and performed the Git actions myself. This statement covers the 2026-11-25 session only; AI assistance with code, tests and documentation in other periods is recorded in the other entries of this log.
### 2026-11-22 to 2026-11-24: CP3 repository review support

Tool: Claude (Anthropic), chat interface and Claude Code.

Purpose: Obtain additional review feedback on the CP3 decisions, protocol and analysis implementation before the assessed selection run.

Assistance provided:
- Reviewed parts of the CP3 protocol, analysis code, freeze provenance and evaluation safeguards.
- Pointed out potential issues involving prediction and target timestamps, non-estimable Q1–Q4 inference, paired block bootstrap input validation, and freeze and evaluation provenance.
- Provided suggestions for regression tests and documentation improvements.

My verification and contribution:

I checked the reported issues against the actual code and project requirements. I implemented the changes myself, added or updated the relevant tests, and reviewed the resulting diffs. The related implementation commits were:

- `22662ae` — prediction timestamps
- `54472b5` — non-estimable Q1–Q4 results and Holm p-value checks
- `5705812` — bootstrap input validation
- `a68676f` — freeze and provenance safeguards

I ran the tests and checked the changes locally. Claude provided review feedback and explanations; I made the final implementation decisions and repository changes. Its suggestions were not treated as verified evidence without my own checks.

### 2026-11-26: CP3 closing review

Tool: Claude (Anthropic), chat interface and Claude Code.

Purpose: Review whether the CP3 checkpoint documentation and evidence were ready to close against the assignment brief and the Module Leader's written instructions.

Assistance provided:
- Reviewed the CP3 checkpoint report, README and evidence-register wording.
- Helped identify documentation gaps concerning the value statement, sample sufficiency, test-pair coverage and clean-checkout evidence.
- Suggested wording to clarify the distinction between the frozen submission tag and later documentation or post-test work.

My verification and contribution:

I checked the relevant repository files, Git history, tags and recorded analysis outputs myself. I decided which suggested changes were appropriate, edited the documentation and ran the verification commands.

I also performed the independent Windows clean-checkout verification from the `cp3-submission` tag using Python 3.12.6. The full test suite returned 286 passed in 104.89 seconds. Snapshot verification processed 2,638 raw responses with 0 hash mismatches. The integrity dry-run, full-window EDA and post-test evaluation completed. The original held-out evaluation was not rerun.

I updated the README, CP3 checkpoint report, demo-output note and evidence register. These documentation changes were committed as `66cec4d` (`docs: finalise CP3 checkpoint evidence`). The `cp3-submission` and `late-freeze-20261125-0954` tags were left unchanged.

Claude provided review suggestions and wording assistance. I independently checked the evidence, made the final decisions and carried out the repository changes and verification.

### 2026-11-29 to 2026-12-03: CP4 planning, implementation support and verification

**AI tool used:** Claude (Anthropic), chat interface and Claude Code cloud environment.

**Purpose:** Plan the CP4 integrated application within the CP3 constraints, draft issue texts, generate the dashboard template, and review and verify the completed implementation.

### Assistance provided

- **Planning (2026-11-29).** Claude produced a written CP4 plan: the protected paths that must not change (Decision 0011 section 8), a separate top-level `app/` package, a separate `data/live.db` for collect-now, the endpoint list (`/api/health`, `/api/observations/latest`, `/api/coverage`, `/api/results`, `POST /api/collect-now` with 409/502 behaviour), the advisory rules (persistence as default, frozen models labelled experimental, exact t-3/t-6 lags, research-threshold flag), a list of test cases, and the definitions of value measures V1–V4.
- **Issue drafts (2026-11-29).** Claude drafted the texts and acceptance criteria for the CP4 issues (#28–#35).
- **Decision 0013.** The scope and constraints in Decision 0013 are based on this plan.
- **Dashboard template.** Claude generated the dashboard HTML in `app/templates/dashboard.html`.
- **Review and verification.** Claude reviewed the completed implementation and documentation against Decisions 0013 and 0014, ran the test suite and the post-test guard in a separate cloud copy, and reviewed the attribution and disclaimer wording.

### My own work and decisions

- I reviewed the plan and decided what to adopt, change or leave out.
- I wrote the remaining CP4 application code, tests and value-measure script, integrated them with the frozen collector and models, and made the commits.
- I ran the application on my Windows machine, ran live collection for all eight cities and checked the dashboard in a browser.
- I made the final decisions on the documentation and on all repository changes.

### Verification

- Cloud run at commit `521a65d`, before the dashboard charts commit: **386 passed**.
- Windows run on 2026-12-03 at the same stage (`.venv\Scripts\python.exe -m pytest -q`, Python 3.12): **386 passed** in 160.45 seconds.
- Commit `1540795` added the dashboard charts and 13 tests. Final clean-checkout run on 2026-12-03 (`docs/checkpoints/cp4-clean-checkout-2026-12-03.txt`): **399 passed**, 1 warning, in 196.93 seconds.
- Post-test guard: passed in a separate throwaway copy of the repository.

### Scope of AI-generated work

- **Generated by Claude:** the CP4 plan and issue texts, which were then adapted, and the dashboard HTML template.
- **Not generated by AI:** the rest of the application code, tests and integration.
- **Review only:** Claude's review comments were checked against the code and the test results; they were not treated as evidence on their own.
