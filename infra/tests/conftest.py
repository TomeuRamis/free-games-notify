import shutil

# The CDK library runs on a Node.js runtime (jsii): skip these tests without Node.
HAS_NODE = shutil.which("node") is not None
collect_ignore_glob = [] if HAS_NODE else ["test_*.py"]


def pytest_report_header() -> str | None:
    return None if HAS_NODE else "infra tests skipped: Node.js not found on PATH"
