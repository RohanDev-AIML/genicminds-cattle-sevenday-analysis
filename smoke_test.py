"""Exercise a running API using only the standard library (Python 3.10+)."""
import json
import sys
from pathlib import Path
from urllib.request import Request, urlopen

base = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://localhost:8000"
payload = Path(__file__).with_name("sample_request.json").read_bytes()

def request(path, data=None):
    with urlopen(Request(base + path, data=data, headers={"Content-Type": "application/json"}), timeout=120) as r:
        return r.headers, r.read()

_, body = request("/health")
assert json.loads(body)["status"] == "ok"
_, body = request("/v1/cattle/analysis", payload)
r = json.loads(body)
assert r["schema_version"] == "2.0" and r["calculation_version"] == "2.1"
assert len(r["charts"]) == 15 and len(r["calendar"]["counts"]) == 7
assert all(len(row) == 48 for row in r["calendar"]["counts"])
assert r["quality"]["audit"]["unique_timestamps"] == 312
assert r["quality"]["empty_buckets"] == 24
Path("response.json").write_bytes(body)
headers, pdf = request("/v1/cattle/analysis/pdf?analysis_id=" + r["analysis_id"], b"")
assert headers.get_content_type() == "application/pdf" and pdf.startswith(b"%PDF")
assert headers["X-Analysis-ID"] == r["analysis_id"]
Path("report.pdf").write_bytes(pdf)
headers, pdf = request("/v1/cattle/analysis/pdf", payload)
assert headers.get_content_type() == "application/pdf" and pdf.startswith(b"%PDF")
Path("report_raw.pdf").write_bytes(pdf)
print("PASS: health, JSON, snapshot PDF, raw-request PDF.")
