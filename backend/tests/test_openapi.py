import json
import subprocess
import sys


def test_openapi_module_prints_the_schema() -> None:
    out = subprocess.run(
        [sys.executable, "-m", "testoriumz.openapi"], capture_output=True, text=True, check=True
    ).stdout
    schema = json.loads(out)
    assert {"/api/health", "/api/jobs/{job_id}", "/api/jobs/demo"} <= set(schema["paths"])
