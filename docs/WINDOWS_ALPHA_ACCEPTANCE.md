# Target-machine developer alpha acceptance

Standalone SAM product; no CI/AX identifier. This is a validation harness, NOT evidence of
Windows success. No release is published by these files. Do not call SAM production-ready.

## Local target run

Commit these files into the SAM checkout; the harness refuses dirty/untracked source.
Use a Windows machine with Git, Python 3.11, internet access for initial wheel preparation,
and sufficient free disk for a venv, Torch wheels, source and evidence. From the checkout:

    py -3.11 scripts/validate_windows_alpha.py

No activation or administrator privileges are required. Keep the output in ignored runs/.
The harness archives the exact clean Git revision, extracts it into a temporary source tree,
creates a new venv, builds runtime/test wheels, and installs from that wheelhouse with
--no-index. It verifies installed imports outside the checkout, runs the whole pytest suite,
requires named model/runtime/Windows lifecycle tests and zero skips/failures/errors,
then runs tokenizer/training/generation smoke commands and the CSV PDF workflow.

Pytest intentionally uses the archived source tree via pyproject configuration; the installed
wheel is separately import-tested. Results are tied to the exact source revision and resolved
package versions, not to arbitrary future dependency versions.

## Evidence and packaging

Each invocation creates a timestamped evidence directory with acceptance.json, command logs,
JUnit XML, package inventory, pip freeze, source archive, wheelhouse and sample artifacts.
Only a passing run exposes an experimental Windows ZIP, after CRC validation and atomic rename.
SHA256SUMS covers the evidence files. A failed run records failure and creates no final release ZIP.
Old successful ZIPs are not evidence that a newer failed run passed; check stamp/revision.
No model weights or claim of useful model capability is packaged; smoke checkpoints are temporary.
The package is platform/Python-specific, not a universal installer. Full air-gap OS/runtime,
license inventory/SBOM, visual PDF inspection and long-running load remain separate gates.
Review logs for local paths or sensitive package-index information before sharing publicly.

## Lifecycle coverage

Windows-only tests inspect actual descendant process handles after execution cancellation,
verification cancellation and timeout, before acknowledgment/retry. They reopen SQLite and
create new coordinators to check persistence and non-reexecution of completed/cancelled work.
These are clean coordinator/store restarts, NOT recovery from a killed coordinator with orphan
workers. Existing fail-closed recovery policy remains; never requeue unknown side effects.
An acceptance command timeout records a failure; reconcile leftover processes before rerunning.
The outer harness is not itself a complete Windows process supervisor.

## GitHub-hosted option

The optional manually dispatched workflow runs the same harness on windows-2022, uploads
failure/success evidence with read-only repository permission, and does NOT create a release.
A hosted-runner pass validates that VM environment, not the user's Windows laptop. Target-machine
acceptance still requires a local run or a separately configured trusted self-hosted Windows runner.
Hosted CI is a development option, never a required SAM inference/training service.
Actions are version-tag references, not immutable SHA pins; pin reviewed actions before release.

## Failure handling and release authorization

Fix only observed failures. Keep the failure logs, make a new commit, rerun from clean source,
and compare evidence. Linux helper tests do not establish Windows behavior. After target results
pass, inspect package versions/licenses, evidence and known limits; publish an explicitly
experimental prerelease only after separate approval of the exact tag and release artifacts.
