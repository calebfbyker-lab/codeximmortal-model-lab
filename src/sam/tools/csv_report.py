"""Trusted CSV generator and independently recomputing verifier."""
import csv
from decimal import Decimal
import hashlib
import io
import json
from pathlib import Path
import re
import uuid

LIMIT = 1048576
NAMES = ("summary.json", "summary.csv", "report.pdf")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def base():
    root = Path.cwd() / "runs/artifacts"
    for path in (root.parent, root, root / "inputs", root / "staging"):
        if path.is_symlink():
            raise ValueError("Artifact directory symlink")
    root.mkdir(parents=True, exist_ok=True)
    return root


def read_file(path, limit=LIMIT):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise ValueError("Invalid artifact")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Artifact too large")
    return data


def import_csv(path):
    """Application-only upload import; never register arbitrary host paths as agent inputs."""
    data = read_file(Path(path))
    key = digest(data)
    destination = base() / "inputs" / (key + ".csv")
    destination.parent.mkdir(exist_ok=True)
    if destination.exists() or destination.is_symlink():
        if read_file(destination) != data:
            raise ValueError("Existing source mismatch")
    else:
        with destination.open("xb") as stream:
            stream.write(data)
    return key


def source(request):
    if not isinstance(request, dict) or set(request) != {"operation", "input_id"} or request["operation"] != "csv_report":
        raise ValueError("Invalid request")
    key = request["input_id"]
    if not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{64}", key):
        raise ValueError("Invalid source ID")
    data = read_file(base() / "inputs" / (key + ".csv"))
    if digest(data) != key:
        raise ValueError("Source digest mismatch")
    return data


def folder(key):
    if not isinstance(key, str) or str(uuid.UUID(key)) != key or uuid.UUID(key).version != 4:
        raise ValueError("Invalid output ID")
    path = base() / "staging" / key
    if path.is_symlink():
        raise ValueError("Output symlink")
    return path


def execute(request):
    table = csv.reader(io.StringIO(source(request).decode("utf-8-sig"), newline=""), strict=True)
    if next(table, None) != ["category", "amount"]:
        raise ValueError("Expected category,amount")
    values, grouped = [], {}
    for row in table:
        if len(row) != 2 or len(values) >= 20000:
            raise ValueError("Invalid row count/shape")
        label, text = row
        if not 1 <= len(label) <= 40 or any(not 32 <= ord(c) <= 126 for c in label):
            raise ValueError("Expected printable ASCII category")
        if not re.fullmatch(r"-?[0-9]{1,12}(?:\.[0-9]{1,2})?", text):
            raise ValueError("Invalid decimal amount")
        value = Decimal(text); values.append(value)
        count, total = grouped.get(label, (0, Decimal(0)))
        grouped[label] = (count + 1, total + value)
        if len(grouped) > 200:
            raise ValueError("Too many categories")
    if not values:
        raise ValueError("No data")
    money = lambda v: format(v, ".2f") if v else "0.00"
    summary = {"input_id": request["input_id"], "rows": len(values), "total": money(sum(values)),
        "minimum": money(min(values)), "maximum": money(max(values)),
        "groups": [{"category": k, "rows": n, "total": money(v)} for k, (n, v) in sorted(grouped.items())]}
    key = str(uuid.uuid4()); directory = folder(key); directory.mkdir(parents=True)
    (directory / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    with (directory / "summary.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream); writer.writerow(["category", "rows", "total"])
        for g in summary["groups"]:
            label = g["category"]
            if label.startswith("'") or label.lstrip().startswith(("=", "+", "-", "@")):
                label = "'" + label
            writer.writerow([label, g["rows"], g["total"]])
    from reportlab.pdfgen.canvas import Canvas
    pdf = Canvas(str(directory / "report.pdf"), pagesize=(595, 842))
    lines = ["SAM CSV Report", "Input: " + request["input_id"], "Rows: " + str(summary["rows"]),
             "Total: " + summary["total"], "Minimum: " + summary["minimum"], "Maximum: " + summary["maximum"]]
    lines += [f"{g['category']} | {g['rows']} | {g['total']}" for g in summary["groups"]]
    y = 800
    for line in lines:
        if y < 45:
            pdf.showPage(); y = 800
        pdf.setFont("Courier", 9); pdf.drawString(35, y, line); y -= 14
    pdf.save()
    manifest = {name: digest((directory / name).read_bytes()) for name in NAMES}
    (directory / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return {"input_id": request["input_id"], "artifact_id": key}


def verify(value):
    try:
        request, candidate = value["request"], value["candidate"]
        if not isinstance(candidate, dict) or set(candidate) != {"input_id", "artifact_id"} or candidate["input_id"] != request["input_id"]:
            raise ValueError("Candidate mismatch")
        rows = list(csv.reader(io.StringIO(source(request).decode("utf-8-sig"), newline=""), strict=True))
        if not rows or rows[0] != ["category", "amount"] or not 1 <= len(rows) - 1 <= 20000:
            raise ValueError("Bad source")
        numbers, counts, totals = [], {}, {}
        for row in rows[1:]:
            if len(row) != 2:
                raise ValueError("Bad row")
            label, text = row
            if not 1 <= len(label) <= 40 or any(ord(c) < 32 or ord(c) > 126 for c in label):
                raise ValueError("Bad category")
            if not re.fullmatch(r"-?[0-9]{1,12}(?:\.[0-9]{1,2})?", text):
                raise ValueError("Bad amount")
            unsigned = text.lstrip("-"); whole, _, fraction = unsigned.partition(".")
            cents = (int(whole) * 100 + int((fraction + "00")[:2])) * (-1 if text.startswith("-") else 1)
            numbers.append(cents); counts[label] = counts.get(label, 0) + 1; totals[label] = totals.get(label, 0) + cents
        if len(counts) > 200:
            raise ValueError("Too many categories")
        def money(cents):
            return ("-" if cents < 0 else "") + str(abs(cents) // 100) + "." + f"{abs(cents) % 100:02d}"
        expected = {"input_id": request["input_id"], "rows": len(numbers), "total": money(sum(numbers)),
            "minimum": money(min(numbers)), "maximum": money(max(numbers)),
            "groups": [{"category": k, "rows": counts[k], "total": money(totals[k])} for k in sorted(counts)]}
        directory = folder(candidate["artifact_id"])
        data = {name: read_file(directory / name, 2097152) for name in NAMES}
        if json.loads(read_file(directory / "manifest.json")) != {name: digest(data[name]) for name in NAMES}:
            raise ValueError("Manifest mismatch")
        if json.dumps(json.loads(data["summary.json"]), sort_keys=True, allow_nan=False) != json.dumps(expected, sort_keys=True):
            raise ValueError("Wrong summary")
        expected_csv = [["category", "rows", "total"]]
        for g in expected["groups"]:
            label = g["category"]
            if label.startswith("'") or label.lstrip()[:1] in ("=", "+", "-", "@"):
                label = "'" + label
            expected_csv.append([label, str(g["rows"]), g["total"]])
        if list(csv.reader(io.StringIO(data["summary.csv"].decode(), newline=""), strict=True)) != expected_csv:
            raise ValueError("Wrong CSV")
        from pypdf import PdfReader
        pdf = PdfReader(io.BytesIO(data["report.pdf"]), strict=True)
        if pdf.is_encrypted or not 1 <= len(pdf.pages) <= 6:
            raise ValueError("Bad PDF")
        if any(k in pdf.trailer["/Root"] for k in ("/OpenAction", "/AA", "/Names", "/AcroForm")):
            raise ValueError("Active PDF features")
        text = []
        for page in pdf.pages:
            if any(k in page for k in ("/Annots", "/AA")):
                raise ValueError("Active page features")
            text += [line for line in (page.extract_text() or "").splitlines() if line]
        expected_text = ["SAM CSV Report", "Input: " + request["input_id"], "Rows: " + str(len(numbers)),
            "Total: " + money(sum(numbers)), "Minimum: " + money(min(numbers)), "Maximum: " + money(max(numbers))]
        expected_text += [g["category"] + " | " + str(g["rows"]) + " | " + g["total"] for g in expected["groups"]]
        if text != expected_text:
            raise ValueError("Wrong PDF text")
        return {"passed": True, "artifact_id": candidate["artifact_id"], "checks": ["source_hash", "integer_cents", "json", "csv", "pdf_text", "output_hashes"]}
    except Exception as error:
        return {"passed": False, "error_type": type(error).__name__}
