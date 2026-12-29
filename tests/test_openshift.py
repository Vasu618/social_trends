"""Check the rendered OpenShift resources offline without accessing a cluster."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from deploy.openshift.manifest import backend


def render(*args):
    path = Path(__file__).resolve().parents[1] / "deploy/openshift/manifest.py"
    result = subprocess.check_output([sys.executable, path, *args])
    items = json.loads(result)["items"]
    return {item["kind"]: item["spec"] for item in items}


def test_private_build_and_aggregate_api_only():
    resources = render("build")
    assert set(resources) == {"ImageStream", "BuildConfig"}
    assert resources["BuildConfig"]["source"] == {"type": "Binary", "binary": {}}
    resources = render("backend", "--image", "current-bsky:latest")
    assert set(resources) == {"PersistentVolumeClaim", "Deployment", "Service", "Route"}
    assert resources["Route"]["tls"] == {
        "termination": "edge",
        "insecureEdgeTerminationPolicy": "Redirect",
    }
    assert resources["Route"]["port"]["targetPort"] == "http"
    assert resources["Service"]["ports"] == [
        {"name": "http", "port": 8000, "targetPort": "http"}
    ]
    deployment = resources["Deployment"]
    assert deployment["replicas"] == 1 and deployment["strategy"]["type"] == "Recreate"
    pod = deployment["template"]["spec"]
    assert not pod["automountServiceAccountToken"]
    mounts = set()
    for container in pod["containers"]:
        security = container["securityContext"]
        assert security["runAsNonRoot"] and not security["allowPrivilegeEscalation"]
        assert security["capabilities"] == {"drop": ["ALL"]}
        for mount in container.get("volumeMounts", []):
            assert mount["subPath"] == container["name"]
            mounts.add(mount["subPath"])
        env = {v["name"]: v for v in container["env"]}
        if "POSTGRES_PASSWORD" in env:
            assert "secretKeyRef" in env["POSTGRES_PASSWORD"]["valueFrom"]
        if container["name"] == "api":
            assert env["WEB_ORIGINS"]["value"] == ""
    assert mounts == {"collector", "postgres", "kafka", "mlflow"}


def test_production_origin_is_exact():
    for invalid in ("*", "http://example.org", "https://example.org/path"):
        with pytest.raises(ValueError):
            backend("current-bsky:latest", invalid, 24)
    origin = "https://example.org"
    items = render("backend", "--image", "current-bsky:latest", "--origin", origin)
    containers = items["Deployment"]["template"]["spec"]["containers"]
    api = next(c for c in containers if c["name"] == "api")
    assert {"name": "WEB_ORIGINS", "value": origin} in api["env"]
