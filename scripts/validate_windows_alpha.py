"""Fresh-source Windows acceptance. A failed gate never produces a release ZIP."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
import zipfile


def junit_counts(path):
    root = ET.parse(path).getroot()
    cases = list(root.iter("testcase"))
    if not cases:
        raise ValueError("No tests collected")
    return {"tests": len(cases), "failures": sum(c.find("failure") is not None for c in cases),
            "errors": sum(c.find("error") is not None for c in cases),
            "skipped": sum(c.find("skipped") is not None for c in cases)}


def extract_source(archive, destination):
    destination = Path(destination).resolve()
    with zipfile.ZipFile(archive) as source:
        for item in source.infolist():
            target = (destination / item.filename).resolve()
            if not target.is_relative_to(destination) or item.filename.startswith(("/", "\\")):
                raise ValueError("Unsafe archive member")
            if (item.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError("Symlinks in source archive are not allowed")
        source.extractall(destination)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="runs/windows-alpha")
    parser.add_argument("--command-timeout", type=int, default=2700)
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("Run on the target Windows machine; non-Windows success is prohibited")
    if args.command_timeout < 1:
        parser.error("command-timeout must be positive")
    repo = Path(__file__).resolve().parents[1]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output = Path(args.output).resolve() / stamp
    output.mkdir(parents=True, exist_ok=False)
    report = {"status": "running", "started_utc": stamp, "platform": platform.platform(),
        "architecture": platform.machine(), "bootstrap_python": sys.version,
        "windows_version": platform.win32_ver(), "processor": platform.processor(),
        "logical_cpu_count": os.cpu_count(), "initial_free_disk_bytes": shutil.disk_usage(output).free,
        "steps": [], "known_limits": ["trusted handlers only", "not a model capability certification",
        "not a VM sandbox", "not full coordinator-hard-crash recovery"]}
    env = os.environ.copy()
    env.pop("PYTHONPATH", None); env.pop("PYTHONHOME", None)
    env["PYTHONNOUSERSITE"] = "1"
    def save():
        (output / "acceptance.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    def run(label, command, cwd):
        entry = {"label": label, "command": [str(x) for x in command]}
        report["steps"].append(entry); save()
        start = time.monotonic()
        try:
            result = subprocess.run(command, cwd=cwd, env=env, text=True, encoding="utf-8",
                errors="replace", stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                timeout=args.command_timeout)
            entry.update(exit_code=result.returncode, seconds=time.monotonic() - start)
            (output / (label + ".log")).write_text(result.stdout, encoding="utf-8")
            save()
            if result.returncode:
                raise RuntimeError(label + " failed; inspect its log")
            return result.stdout
        except subprocess.TimeoutExpired as error:
            entry.update(error="command_timeout", seconds=time.monotonic() - start); save()
            # This harness is not a supervisor for an abruptly killed acceptance process.
            # Investigate/reconcile leftover processes before rerunning.
            raise RuntimeError(label + " timed out; reconcile processes before retry") from error
    save()
    temp_package = None
    try:
        revision = run("git-revision", ["git", "rev-parse", "HEAD"], repo).strip()
        report["source_revision"] = revision
        dirty = run("git-clean", ["git", "status", "--porcelain", "--untracked-files=all"], repo)
        if dirty.strip():
            raise RuntimeError("Commit or remove untracked/modified files before validation")
        source_zip = output / "source.zip"
        run("source-archive", ["git", "archive", "--format=zip", "--output=" + str(source_zip), revision], repo)
        with tempfile.TemporaryDirectory(prefix="sam-windows-alpha-") as temporary:
            work = Path(temporary)
            checkout = work / "source"; checkout.mkdir()
            extract_source(source_zip, checkout)
            python = work / "venv/Scripts/python.exe"
            run("fresh-venv", [sys.executable, "-m", "venv", str(work / "venv")], work)
            wheels = output / "wheelhouse"; wheels.mkdir()
            run("build-wheels", [str(python), "-m", "pip", "wheel", ".[dev,api]", "-r",
                "requirements-artifacts.txt", "--wheel-dir", str(wheels)], checkout)
            run("install-from-wheels", [str(python), "-m", "pip", "install", "--no-index",
                "--find-links", str(wheels), "codeximmortal-sam[api]", "pytest", "reportlab", "pypdf"], work)
            inventory = run("environment", [str(python), "-I", "-c",
                "import json,platform,sys,sqlite3,importlib.metadata as m; print(json.dumps({'python':sys.version,'platform':platform.platform(),'sqlite':sqlite3.sqlite_version,'packages':{d.metadata['Name']:d.version for d in m.distributions()}},indent=2))"], work)
            report["environment"] = json.loads(inventory)
            frozen = run("freeze", [str(python), "-m", "pip", "freeze", "--all"], work)
            (output / "resolved-environment.txt").write_text(frozen, encoding="utf-8")
            run("pip-check", [str(python), "-m", "pip", "check"], work)
            run("installed-import", [str(python), "-I", "-c",
                "import sam,torch,reportlab,pypdf; from sam.runtime.coordinator import Coordinator; print(sam.__file__)"], work)
            run("api-shell", [str(python), "-I", "-c",
                "from fastapi.testclient import TestClient; from sam.api.app import create_app; "
                "response = TestClient(create_app()).get('/api/v1/health'); "
                "assert response.status_code == 200 and response.json()['status'] == 'ok', response.text; "
                "print(response.json())"], work)
            junit = output / "tests.xml"
            run("all-tests", [str(python), "-m", "pytest", "-q", "--junitxml=" + str(junit)], checkout)
            counts = junit_counts(junit); report["tests"] = counts; save()
            names = {case.get("name") for case in ET.parse(junit).getroot().iter("testcase")}
            required = {"test_causal", "test_exact_resume", "test_full_csv_sqlite_workflow",
                "test_cancel_execution_then_restart", "test_cancel_verification_then_restart",
                "test_timeout_kills_descendant_before_retry", "test_completed_task_not_reexecuted_after_restart",
                "test_health", "test_capabilities_report_honest_defaults", "test_cors_preflight_rejects_unknown_origin",
                "test_submit_execute_and_verify", "test_full_http_loop"}
            if not required <= names:
                raise RuntimeError("Required acceptance cases missing: " + str(sorted(required - names)))
            if any(counts[name] for name in ("failures", "errors", "skipped")):
                raise RuntimeError("Release gate requires zero failures, errors and skipped tests")
            commands = [
                ("tokenizer", ["train-tokenizer", "examples/manifest.json", "runs/alpha/tokenizer.json"]),
                ("training", ["train", "examples/manifest.json", "runs/alpha/tokenizer.json", "runs/alpha/pilot.pt", "--steps", "2"]),
                ("generation", ["generate", "runs/alpha/pilot.pt", "runs/alpha/tokenizer.json", "def ", "--count", "2"]),
            ]
            for label, command in commands:
                run(label, [str(python), "-m", "sam.cli", *command], checkout)
            demo = json.loads(run("csv-demo", [str(python), "examples/run_csv_report.py"], checkout))
            if demo.get("state") != "completed" or demo.get("result", {}).get("verification", {}).get("passed") is not True:
                raise RuntimeError("CSV demo did not complete with verification")
            report["csv_demo"] = demo
            candidate = demo["result"]["candidate"]["artifact_id"]
            artifacts = checkout / "runs/artifacts/staging" / candidate
            shutil.copytree(artifacts, output / "sample-artifacts")
        report.update(status="passed", completed_utc=datetime.now(timezone.utc).isoformat())
        save()
        sums = []
        for path in sorted(output.rglob("*")):
            if path.is_file():
                sums.append(hashlib.sha256(path.read_bytes()).hexdigest() + "  " + path.relative_to(output).as_posix())
        (output / "SHA256SUMS").write_text("\n".join(sums) + "\n", encoding="utf-8")
        package = output.parent / ("SAM-experimental-windows-" + revision[:12] + "-" + stamp + ".zip")
        temp_package = package.with_suffix(".zip.tmp")
        with zipfile.ZipFile(temp_package, "w", zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(output.rglob("*")):
                if path.is_file():
                    archive.write(path, path.relative_to(output))
        with zipfile.ZipFile(temp_package) as archive:
            if archive.testzip() is not None:
                raise RuntimeError("Release archive failed CRC validation")
        temp_package.replace(package)
        print(json.dumps({"status": "passed", "package": str(package), "evidence": str(output)}, indent=2))
        return 0
    except Exception as error:
        if temp_package is not None and temp_package.exists():
            temp_package.unlink()
        report.update(status="failed", error=str(error), completed_utc=datetime.now(timezone.utc).isoformat()); save()
        print(json.dumps({"status": "failed", "error": str(error), "evidence": str(output)}, indent=2))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
