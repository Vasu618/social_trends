"""Render an isolated, single-replica sandbox backend. No credentials in the output."""

import argparse
import json
import re
from pathlib import Path

APP = "current-bsky"
LABELS = {"app.kubernetes.io/name": APP}
LOOP = "127.0.0.1"
RESTRICTED = {
    "allowPrivilegeEscalation": False,
    "runAsNonRoot": True,
    "capabilities": {"drop": ["ALL"]},
}
PG_SECRET = {"secretKeyRef": {"name": APP, "key": "POSTGRES_PASSWORD"}}
DATABASE = {"PGHOST": LOOP, "PGPORT": "5432", "POSTGRES_PASSWORD": PG_SECRET}
STREAM = {"KAFKA_BOOTSTRAP": LOOP + ":9092", "RETENTION_HOURS": "2"}


def resource(kind, spec, version="v1"):
    return {
        "apiVersion": version,
        "kind": kind,
        "metadata": {"name": APP, "labels": LABELS},
        "spec": spec,
    }


def build():
    return [
        resource("ImageStream", {}, "image.openshift.io/v1"),
        resource("BuildConfig", {
            "source": {"type": "Binary", "binary": {}},
            "strategy": {"type": "Docker", "dockerStrategy": {"dockerfilePath": "Dockerfile"}},
            "output": {"to": {"kind": "ImageStreamTag", "name": APP + ":latest"}},
            "resources": {"requests": {"cpu": "150m", "memory": "512Mi"},
                          "limits": {"cpu": "1", "memory": "2Gi"}},
            "successfulBuildsHistoryLimit": 2, "failedBuildsHistoryLimit": 2,
        }, "build.openshift.io/v1"),
    ]


def container(name, image, cpu, memory, env, command=None, mount=None):
    settings = {"HOME": "/tmp", "USER": "current", **env}
    item = {
        "name": name, "image": image,
        "securityContext": RESTRICTED,
        "env": [{"name": k, "valueFrom" if isinstance(v, dict) else "value": v}
                for k, v in settings.items()],
        "resources": {
            "requests": {"cpu": f"{cpu}m", "memory": f"{memory // 3}Mi"},
            "limits": {"cpu": "1", "memory": f"{memory}Mi"},
        },
    }
    if command:
        item["command"] = command
    if mount:
        item["volumeMounts"] = [{"name": "state", "mountPath": mount, "subPath": name}]
    return item


def worker(name, image, cpu, memory, env, command, ports, mount=None):
    # A restarting broker or database can leave its port closed for several seconds.
    wait = """import os,socket,sys,time
for port in PORTS:
    for attempt in range(120):
        try:
            with socket.create_connection(('127.0.0.1',port),2):
                break
        except OSError:
            time.sleep(1)
    else:
        raise SystemExit(f'Local port {port} did not open')
os.execvp(sys.argv[1], sys.argv[1:])
""".replace("PORTS", repr(ports))
    return container(name, image, cpu, memory, env, ["python", "-c", wait, *command], mount)


def backend(image, origin, storage):
    # Before Vercel assigns the production domain, deny cross-origin browser access.
    if origin and not re.fullmatch(r"https://[a-z0-9][.a-z0-9-]*[a-z0-9]", origin):
        raise ValueError("Expected the exact HTTPS frontend origin")
    postgres = container("postgres", "docker.io/library/postgres:18", 200, 1536, {
        "POSTGRES_USER": "trends", "POSTGRES_DB": "trends",
        "POSTGRES_PASSWORD": PG_SECRET, "PGDATA": "/var/lib/postgresql/db",
    }, mount="/var/lib/postgresql")
    postgres["args"] = ["postgres", "-c", "listen_addresses=" + LOOP]
    broker_script = Path(__file__).with_name("broker.sh").read_text()
    kafka = container("kafka", "docker.io/apache/kafka:4.1.1", 100, 1152, {},
                      ["/bin/sh", "-ec", broker_script], "/state")
    mlflow = container("mlflow", image, 100, 2304,
        {"MLFLOW_SERVER_ENABLE_JOB_EXECUTION": "false"},
        ["mlflow", "server", "--backend-store-uri", "sqlite:////var/lib/mlflow/tracking.db",
         "--artifacts-destination", "/var/lib/mlflow/artifacts", "--host", LOOP,
         "--port", "5000", "--workers", "1", "--allowed-hosts", LOOP + ":5000"],
        "/var/lib/mlflow")
    mlflow["workingDir"] = "/tmp"
    api = worker("api", image, 150, 1024, {**DATABASE, **STREAM, "WEB_ORIGINS": origin},
                 ["uvicorn", "pulse.api:app", "--host", "0.0.0.0", "--port", "8000",
                  "--no-access-log"], [5432, 9092])
    api.update(ports=[{"name": "http", "containerPort": 8000}],
               readinessProbe={"httpGet": {"path": "/api/health", "port": "http"},
                               "periodSeconds": 10, "timeoutSeconds": 5})
    containers = [
        postgres, kafka, mlflow,
        worker("collector", image, 80, 384, STREAM,
               ["python", "-m", "pulse.stream"], [9092], "/var/lib/current"),
        worker("processor", image, 150, 512, {**DATABASE, **STREAM},
               ["python", "-m", "pulse.processor"], [5432, 9092]),
        worker("analytics", image, 300, 1536, DATABASE,
               ["python", "-m", "pulse.analytics"], [5432]),
        worker("training", image, 100, 1024,
               {**DATABASE, "MLFLOW_TRACKING_URI": "http://" + LOOP + ":5000"},
               ["python", "-m", "pulse.training"], [5432, 5000]),
        api,
    ]
    pod = {
        "automountServiceAccountToken": False,
        "enableServiceLinks": False,
        "securityContext": {"seccompProfile": {"type": "RuntimeDefault"}},
        "terminationGracePeriodSeconds": 50,
        "containers": containers,
        "volumes": [{"name": "state", "persistentVolumeClaim": {"claimName": APP}}],
    }
    route = resource("Route", {
        "to": {"kind": "Service", "name": APP},
        "port": {"targetPort": "http"},
        "tls": {"termination": "edge", "insecureEdgeTerminationPolicy": "Redirect"},
    }, "route.openshift.io/v1")
    route["metadata"]["annotations"] = {"haproxy.router.openshift.io/timeout": "50s"}
    return [
        resource("PersistentVolumeClaim", {
            "accessModes": ["ReadWriteOnce"],
            "resources": {"requests": {"storage": f"{storage}Gi"}},
        }),
        resource("Deployment", {
            "replicas": 1,
            "strategy": {"type": "Recreate"},
            "selector": {"matchLabels": LABELS},
            "template": {"metadata": {"labels": LABELS}, "spec": pod},
        }, "apps/v1"),
        resource("Service", {"selector": LABELS, "ports": [
            {"name": "http", "port": 8000, "targetPort": "http"}]}),
        route,
    ]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("build", "backend"))
    parser.add_argument("--image")
    parser.add_argument("--origin", default="", help="Exact Vercel origin once assigned")
    parser.add_argument("--storage", type=int, default=24)
    args = parser.parse_args()
    if args.action == "backend" and not (args.image and args.storage > 0):
        parser.error("Backend requires --image and positive storage")
    items = build() if args.action == "build" else backend(args.image, args.origin, args.storage)
    print(json.dumps({"apiVersion": "v1", "kind": "List", "items": items}, indent=2))
