"""Disposable Docker rehearsal of the direct-container operator, without app builds."""

from __future__ import annotations

import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OPERATOR = ROOT / "deploy/private-owner/ops/staging-operator.py"
ORIGIN = "https://mil-operator.example.ts.net:8443"
REVISION = "f01800000001"
PREVIOUS = "1" * 40
CANDIDATE = "2" * 40
LEGACY_PREVIOUS = os.environ.get("MIL_TEST_LEGACY_PREVIOUS") == "1"
DOCKER = (shutil.which("docker") or "/usr/bin/docker", "--host=unix:///var/run/docker.sock")


def docker(*arguments: str) -> str:
    result = subprocess.run(
        [*DOCKER, *arguments],
        check=True,
        capture_output=True,
        text=True,
        timeout=90,
    )
    return result.stdout.strip()


def cfg() -> str:
    return """pid /tmp/nginx.pid;
error_log /dev/stderr;
events {}
http {
  access_log off;
  client_body_temp_path /tmp/client;
  proxy_temp_path /tmp/proxy;
  fastcgi_temp_path /tmp/fastcgi;
  uwsgi_temp_path /tmp/uwsgi;
  scgi_temp_path /tmp/scgi;
  include /tmp/site.conf;
}
"""


def api() -> str:
    manifest = json.dumps(
        {
            "git_sha": "@SHA@",
            "alembic_revision": REVISION,
            "environment": "staging",
            "application_version": "fixture",
            "frontend_version": "fixture",
        }
    )
    return """server {
  listen unix:/run/mil-api/api.sock;
  default_type application/json;
  location = /health/ready { return 200 '{"readiness":"ready"}'; }
  location = /health {
    if ($http_tailscale_user_login != 'fixture@example.invalid') { return 401 '{}'; }
    return 200 '{"status":"healthy","database":"healthy","version":"fixture"}';
  }
  location = /health/deployment {
    if ($http_tailscale_user_login != 'fixture@example.invalid') { return 401 '{}'; }
    return 200 '@MANIFEST@';
  }
}
""".replace("@MANIFEST@", manifest)


def seeds(work: Path, prefix: str, base: str) -> dict[str, object]:
    for name in ("api", "edge"):
        (work / name).mkdir(mode=0o700)
    fixture = work / "fixture"
    fixture.mkdir()
    fixture.chmod(0o755)
    (fixture / "nginx.conf").write_text(cfg())
    (fixture / "api.conf").write_text(api())
    (fixture / "legacy-api.conf").write_text(
        api()
        .replace("location = /health {", "location = /health {\n    default_type text/html;")
        .replace(
            '{"status":"healthy","database":"healthy","version":"fixture"}',
            "<!doctype html><html><title>Market Intelligence Lab</title>"
            '<div id="root"></div></html>',
        )
    )
    (fixture / "web.conf").write_text((ROOT / "apps/web/nginx.tailnet-owner.conf").read_text())
    (fixture / "python").write_text(
        "#!/bin/sh\nexec curl --fail --silent --noproxy '*' "
        "--unix-socket /run/mil-api/api.sock http://localhost/health/ready\n"
    )
    (fixture / "python").chmod(0o755)
    for item in fixture.glob("*.conf"):
        item.chmod(0o444)
    # Rootless Docker maps the fixture files into the same runtime identity used on the VM.
    docker(
        "run",
        "--rm",
        "--network",
        "none",
        "--user",
        "0",
        "--mount",
        f"type=bind,src={work},dst=/stage",
        "--entrypoint",
        "sh",
        base,
        "-ec",
        "chown 10001:10001 /stage/api /stage/edge",
    )
    images = {}
    context = work / "image"
    context.mkdir()
    loaded = os.environ.get("MIL_TEST_LOADED_FIXTURE_PREFIX")
    for stage, sha in (("previous", PREVIOUS), ("candidate", CANDIDATE)):
        tag = f"{loaded or prefix}-{stage}:fixture"
        if not loaded:
            (context / "Dockerfile").write_text(
                f"FROM {base}\nLABEL org.opencontainers.image.revision={sha}\n"
            )
            docker("build", "--pull=false", "-t", tag, str(context))
        images[stage] = docker("image", "inspect", "--format", "{{.Id}}", tag)
    private = f"{prefix}-network"
    docker("network", "create", "--internal", private)
    profile: dict[str, object] = {
        "environment": "staging",
        "revision": REVISION,
        "origin": ORIGIN,
        "api_socket_dir": str(work / "api"),
        "edge_socket_dir": str(work / "edge"),
    }
    for stage, sha in (("previous", PREVIOUS), ("candidate", CANDIDATE)):
        profile[stage] = {
            "git_sha": sha,
            "api": f"{prefix}-{stage}-api",
            "web": f"{prefix}-{stage}-web",
            "api_image": images[stage],
            "web_image": images[stage],
        }
    for role in ("api", "web"):
        flags = (
            ["--mount", f"type=bind,src={work / 'api'},dst=/run/mil-api", "--network", private]
            if role == "api"
            else [
                "--mount",
                f"type=bind,src={work / 'api'},dst=/run/mil-api,readonly",
                "--network",
                "none",
                "--mount",
                f"type=bind,src={work / 'edge'},dst=/run/mil-edge",
            ]
        )
        settings = {
            "MIL_GIT_SHA": PREVIOUS,
            "MIL_ENVIRONMENT": "staging",
            "MIL_EXPECTED_SCHEMA_REVISION": REVISION,
            "MIL_AUTH_MODE": "tailnet-owner",
            "MIL_SEED_DEMO_DATA": "false",
            "MIL_AUTH_ALLOWED_ORIGINS": json.dumps([ORIGIN]),
            "MIL_CORS_ORIGINS": json.dumps([ORIGIN]),
            "MIL_TRUSTED_HOSTS": json.dumps(
                ["localhost", "mil-internal", "mil-operator.example.ts.net"]
            ),
            "PATH": "/fixture:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
            "NO_PROXY": "*",
        }
        env = [part for key, val in settings.items() for part in ("-e", f"{key}={val}")]
        if role == "api":
            start = (
                "rm -f /run/mil-api/api.sock; "
                "config=/fixture/api.conf; "
                + (
                    f'if [ "$MIL_GIT_SHA" = "{PREVIOUS}" ]; then '
                    "config=/fixture/legacy-api.conf; fi; "
                    if LEGACY_PREVIOUS
                    else ""
                )
                + 'sed "s/@SHA@/$MIL_GIT_SHA/g" "$config" >/tmp/site.conf; '
            )
        else:
            start = "rm -f /run/mil-edge/web.sock; cp /fixture/web.conf /tmp/site.conf; "
        docker(
            "create",
            "--name",
            f"{prefix}-previous-{role}",
            "--read-only",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges:true",
            "--user",
            "10001:10001",
            "--memory",
            "96m",
            "--cpus",
            "0.4",
            "--pids-limit",
            "32",
            "--tmpfs",
            "/tmp:uid=10001,gid=10001,mode=0700",  # noqa: S108 - isolated private container tmpfs
            "--entrypoint",
            "sh",
            "--mount",
            f"type=bind,src={fixture},dst=/fixture,readonly",
            *flags,
            *env,
            images["previous"],
            "-ec",
            start + "exec nginx -c /fixture/nginx.conf -g 'daemon off;'",
        )
        docker("start", f"{prefix}-previous-{role}")
    return profile


def observe(name: str, sha: str) -> None:
    for endpoint in ("/health", "/health/deployment"):
        output = docker(
            "exec",
            name,
            "curl",
            "--fail",
            "--silent",
            "--show-error",
            "--max-time",
            "4",
            "--noproxy",
            "*",
            "--unix-socket",
            "/run/mil-edge/web.sock",
            "--header",
            "Tailscale-User-Login: fixture@example.invalid",
            "--write-out",
            "\n%{content_type}",
            f"http://localhost{endpoint}",
        )
        output, _, content_type = output.rpartition("\n")
        if LEGACY_PREVIOUS and sha == PREVIOUS and endpoint == "/health":
            assert content_type == "text/html"
            assert "<title>Market Intelligence Lab</title>" in output
            continue
        assert content_type == "application/json"
        value = json.loads(output)
        if endpoint == "/health":
            assert value == {"status": "healthy", "database": "healthy", "version": "fixture"}
        else:
            assert value["git_sha"] == sha and value["alembic_revision"] == REVISION
            assert value["environment"] == "staging"


def invoke(
    work: Path, profile: dict, verdict: str | None, expected: str, result: int
) -> list[dict]:
    args = ["apply", str(work / "profile.json"), CANDIDATE, "disposable-ci-fixture"]
    previous_verdict = "legacy_previous_health" if LEGACY_PREVIOUS else "accept"
    if LEGACY_PREVIOUS:
        args.append("--legacy-previous-health")
    env = {**os.environ, "PATH": f"{work / 'bin'}:{os.environ['PATH']}"}
    with subprocess.Popen(
        [sys.executable, str(OPERATOR), *args],
        env=env,
        text=True,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ) as process:
        assert (
            process.stdout is not None and process.stdin is not None and process.stderr is not None
        )
        messages = []
        for line in process.stdout:
            message = json.loads(line)
            messages.append(message)
            event = message["event"]
            if event == "plan":
                if message["action"] == "replace":
                    observe(profile["previous"]["web"], PREVIOUS)
                    process.stdin.write(f"{previous_verdict}\n")
                else:
                    process.stdin.write("accept\n")
            elif event == "candidate_ready":
                observe(profile["candidate"]["web"], CANDIDATE)
                if verdict is None:
                    process.stdin.close()
                else:
                    process.stdin.write(f"{verdict}\n")
            elif event == "rollback_ready":
                observe(profile["previous"]["web"], PREVIOUS)
                if not process.stdin.closed:
                    process.stdin.write(f"{previous_verdict}\n")
            if not process.stdin.closed:
                process.stdin.flush()
        error = process.stderr.read().strip()
        assert process.wait(timeout=20) == result, (messages, error)
        assert messages[-1].get("outcome") == expected, (messages, error)
        return messages


def run(work: Path, prefix: str, base: str) -> None:
    profile = seeds(work, prefix, base)
    document = work / "profile.json"
    document.write_text(json.dumps(profile))
    document.chmod(0o600)
    (work / "bin").mkdir()
    command = work / "bin/tailscale"
    command.write_text('#!/bin/sh\ncat "' + str(work / "serve.json") + '"\n')
    command.chmod(0o755)
    (work / "serve.json").write_text(
        json.dumps(
            {
                "Web": {
                    "mil-operator.example.ts.net:8443": {
                        "Handlers": {"/": {"Proxy": f"unix:{work}/edge/web.sock"}}
                    }
                },
                "AllowFunnel": {},
            }
        )
    )
    env = {**os.environ, "PATH": f"{work / 'bin'}:{os.environ['PATH']}"}
    plan_args = [sys.executable, str(OPERATOR), "plan", str(document)]
    if LEGACY_PREVIOUS:
        plan_args.append("--legacy-previous-health")
    result = subprocess.run(
        plan_args,
        env=env,
        capture_output=True,
        text=True,
        timeout=35,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    plan = json.loads(result.stdout)
    assert plan["action"] == "replace" and plan["local_readiness"] == "ready", plan
    assert plan["legacy_previous_health"] == LEGACY_PREVIOUS
    assert plan["previous_containers"]["api"].startswith("control-mil-stage-")
    assert not (work / ".mil-staging-ingress.lock").exists()
    assert "-candidate-" not in docker(
        "ps", "-a", "--format", "{{.Names}}", "--filter", f"name={prefix}"
    )

    restored = "rollback_legacy_degraded" if LEGACY_PREVIOUS else "rolled_back"
    messages = invoke(work, profile, "incorrect_release", restored, 1)
    assert [line["event"] for line in messages] == [
        "plan",
        "candidate_ready",
        "diagnostics",
        "rollback_ready",
        "result",
    ]
    assert messages[2]["reason"] == "incorrect_release"
    assert messages[-1]["local"] is True and messages[-1]["external"] is not LEGACY_PREVIOUS
    if LEGACY_PREVIOUS:
        assert messages[-1]["deployment_identity"] is True
    disconnected = invoke(work, profile, None, "rollback_external_unverified", 1)
    assert disconnected[-1]["local"] is True and disconnected[-1]["external"] is False
    candidate = profile["candidate"]
    identities = [
        docker("inspect", "--format", "{{.Id}}", candidate[role]) for role in ("api", "web")
    ]
    invoke(work, profile, "accept", "applied", 0)
    assert identities == [
        docker("inspect", "--format", "{{.Id}}", candidate[role]) for role in ("api", "web")
    ]
    invoke(work, profile, "accept", "already_applied", 0)
    docker("stop", "-t", "2", candidate["web"])
    recovered = invoke(work, profile, "accept", restored, 1)
    assert recovered[0]["action"] == "recover_previous"
    if LEGACY_PREVIOUS:
        print("Direct Docker legacy plan, strict candidate and degraded rollback checks passed.")
    else:
        print("Direct Docker plan, replacement, verified rollback, retry and recovery passed.")


def main() -> None:
    if sys.platform != "linux" or "MIL_TEST_DOCKER_IMAGE" not in os.environ:
        raise SystemExit(
            "Pass an existing Nginx Alpine fixture image through MIL_TEST_DOCKER_IMAGE"
        )
    base = os.environ["MIL_TEST_DOCKER_IMAGE"]
    prefix = f"control-mil-stage-{secrets.token_hex(4)}"
    with tempfile.TemporaryDirectory(prefix=prefix + "-") as directory:
        work = Path(directory)
        try:
            run(work, prefix, base)
        except Exception:
            for role in ("api", "web"):
                try:
                    old, new = (
                        json.loads(docker("inspect", f"{prefix}-{stage}-{role}"))[0]["HostConfig"]
                        for stage in ("previous", "candidate")
                    )
                    print(
                        f"Fixture {role} HostConfig differs in:",
                        [key for key in old.keys() | new.keys() if old.get(key) != new.get(key)],
                    )
                except subprocess.CalledProcessError:
                    pass
            for stage in ("previous", "candidate"):
                for role in ("api", "web"):
                    subprocess.run(
                        [*DOCKER, "logs", "--tail", "8", f"{prefix}-{stage}-{role}"], check=False
                    )
            raise
        finally:
            for stage in ("previous", "candidate"):
                for role in ("web", "api"):
                    subprocess.run(
                        [
                            *DOCKER,
                            "rm",
                            "-f",
                            f"{prefix}-{stage}-{role}",
                        ],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        check=False,
                    )
            docker(
                "run",
                "--rm",
                "--network",
                "none",
                "--user",
                "0",
                "--entrypoint",
                "sh",
                "--mount",
                f"type=bind,src={work},dst=/stage",
                base,
                "-ec",
                "rm -rf /stage/api /stage/edge",
            )
            subprocess.run(
                [
                    *DOCKER,
                    "network",
                    "rm",
                    f"{prefix}-network",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )


if __name__ == "__main__":
    main()
