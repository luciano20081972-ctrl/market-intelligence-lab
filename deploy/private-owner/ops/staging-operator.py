#!/usr/bin/env python3
"""Bounded direct-container cutover for an already provisioned private MIL staging site."""

from __future__ import annotations

import fcntl
import http.client
import json
import os
import re
import select
import signal
import socket
import stat
import subprocess
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlsplit

ROLES = ("api", "web")
REVISION = "f01800000001"
INTERRUPT_SIGNALS = (signal.SIGHUP, signal.SIGTERM, signal.SIGINT)
DOCKER = (
    "env",
    "-u",
    "DOCKER_HOST",
    "-u",
    "DOCKER_CONTEXT",
    "-u",
    "DOCKER_TLS",
    "-u",
    "DOCKER_TLS_VERIFY",
    "-u",
    "DOCKER_CERT_PATH",
    "docker",
    "--host=unix:///var/run/docker.sock",
)
SOCKET = "/var/run/docker.sock"
SHA = re.compile(r"[a-f0-9]{40}")
IMAGE = re.compile(r"sha256:[a-f0-9]{64}")
NAME = re.compile(r"(?:mil-|control-mil-stage-)[a-z0-9][a-z0-9_.-]{0,90}")
PATH = re.compile(r"/[A-Za-z0-9_./-]+")
VERDICTS = {
    "application_failure",
    "startup_delay",
    "authentication_denial",
    "response_parsing",
    "incorrect_release",
    "operator_verification",
    "legacy_previous_health",
}


class Failure(Exception):
    """A fixed, safe diagnostic code."""


def require(condition: Any, code: str) -> None:
    if not condition:
        raise Failure(code)


def capture(args: tuple[str, ...], timeout: int = 8) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Failure("operator_command_unavailable") from exc


def docker(*args: str, timeout: int = 8) -> str:
    result = capture((*DOCKER, *args), timeout)
    require(result.returncode == 0, f"docker_{args[0]}_failed")
    return result.stdout.strip()


def container(name: str) -> dict[str, Any] | None:
    engine = EngineConnection("localhost", timeout=8)
    try:
        engine.request("GET", f"/containers/{name}/json")
        response = engine.getresponse()
        if response.status == 404:
            return None
        require(response.status == 200, "docker_inspect_failed")
        data = response.read(1_048_577)
        require(len(data) <= 1_048_576, "docker_inspect_size_invalid")
        return json.loads(data)
    finally:
        engine.close()


def environment(config: dict[str, Any]) -> dict[str, str]:
    items = [item.split("=", 1) for item in config.get("Env") or []]
    require(all(len(item) == 2 for item in items), "container_environment_invalid")
    result = dict(items)
    require(len(result) == len(items), "container_environment_invalid")
    return result


def emit(event: str, **values: Any) -> None:
    try:
        print(json.dumps({"event": event, **values}, separators=(",", ":")), flush=True)
    except (BrokenPipeError, OSError) as exc:
        raise Failure("operator_verification") from exc


def decision(timeout: int) -> str:
    if not select.select([sys.stdin], [], [], timeout)[0]:
        return "operator_verification"
    value = sys.stdin.readline(64).strip()
    return value if value == "accept" or value in VERDICTS else "operator_verification"


def protected_profile(filename: str) -> dict[str, Any]:
    path = Path(filename)
    require(PATH.fullmatch(filename) and path == path.resolve(), "profile_path_invalid")
    parent = path.parent.stat()
    require(
        parent.st_uid == os.geteuid() and not parent.st_mode & 0o022, "profile_parent_not_protected"
    )
    with path.open("rb") as handle:
        metadata = os.fstat(handle.fileno())
        require(
            stat.S_ISREG(metadata.st_mode)
            and metadata.st_uid == os.geteuid()
            and not metadata.st_mode & 0o077
            and metadata.st_size <= 16384,
            "profile_permissions_invalid",
        )
        return json.load(handle)


def validate(profile: dict[str, Any]) -> None:
    require(profile["environment"] == "staging" and profile["revision"] == REVISION, "staging_only")
    uri = urlsplit(profile["origin"])
    require(
        uri.scheme == "https"
        and uri.hostname
        and uri.hostname.endswith(".ts.net")
        and uri.netloc == uri.hostname + (f":{uri.port}" if uri.port else "")
        and not (uri.path or uri.query or uri.fragment),
        "origin_invalid",
    )
    names = []
    for section in ("previous", "candidate"):
        release = profile[section]
        require(SHA.fullmatch(release["git_sha"]), "release_sha_invalid")
        for role in ROLES:
            require(
                NAME.fullmatch(release[role]) and IMAGE.fullmatch(release[f"{role}_image"]),
                "container_identity_invalid",
            )
            names.append(release[role])
    require(len(set(names)) == 4, "container_names_overlap")
    for field in ("api_socket_dir", "edge_socket_dir"):
        value = profile[field]
        path = Path(value)
        require(
            PATH.fullmatch(value) and value != "/" and str(path.resolve()) == value,
            "socket_path_invalid",
        )
        require(
            path.is_dir() and stat.S_IMODE(path.stat().st_mode) == 0o700,
            "socket_directory_not_private",
        )
    api_dir, edge_dir = (Path(profile[field]) for field in ("api_socket_dir", "edge_socket_dir"))
    require(
        api_dir != edge_dir and api_dir not in edge_dir.parents and edge_dir not in api_dir.parents,
        "socket_directories_overlap",
    )


def verify_serve(profile: dict[str, Any]) -> None:
    result = capture(("tailscale", "serve", "status", "--json"))
    require(result.returncode == 0, "tailscale_status_unavailable")
    settings = json.loads(result.stdout)
    require(isinstance(settings, dict), "private_serve_configuration_invalid")
    origin = urlsplit(profile["origin"])
    host = f"{origin.hostname}:{origin.port or 443}"
    handlers = settings.get("Web", {}).get(host, {}).get("Handlers", {})
    target = f"unix:{profile['edge_socket_dir']}/web.sock"
    uses = [
        (hostport, path)
        for hostport, site in settings.get("Web", {}).items()
        for path, handler in site.get("Handlers", {}).items()
        if handler.get("Proxy") == target
    ]
    require(
        set(handlers) == {"/"}
        and uses == [(host, "/")]
        and settings.get("AllowFunnel", {}).get(host) is not True,
        "private_serve_configuration_invalid",
    )


def verify_image(image_id: str, revision: str, check_revision: bool) -> None:
    image = json.loads(docker("image", "inspect", image_id))[0]
    require(image["Id"] == image_id, "image_id_mismatch")
    if check_revision:
        labels = image["Config"].get("Labels") or {}
        require(
            labels.get("org.opencontainers.image.revision") == revision, "image_revision_mismatch"
        )


def binds(info: dict[str, Any]) -> dict[str, tuple[str, str, bool]]:
    return {
        mount["Destination"]: (mount["Type"], mount["Source"], mount["RW"])
        for mount in info.get("Mounts", [])
    }


def verify_layout(info: dict[str, Any], role: str, profile: dict[str, Any]) -> None:
    config, host = info["Config"], info["HostConfig"]
    require(
        not host.get("Privileged")
        and not host.get("AutoRemove")
        and host["ReadonlyRootfs"]
        and "ALL" in (host.get("CapDrop") or [])
        and not host.get("CapAdd")
        and "no-new-privileges:true" in (host.get("SecurityOpt") or [])
        and not host.get("PortBindings")
        and not host.get("PublishAllPorts")
        and host.get("PidMode") not in {"host"}
        and host.get("IpcMode") not in {"host"}
        and not host.get("ContainerIDFile")
        and not host.get("VolumesFrom")
        and not host.get("Links")
        and not host.get("Devices")
        and not (config.get("Labels") or {}).get("com.docker.compose.project"),
        "container_security_profile_invalid",
    )
    require(
        all(source != SOCKET for _, source, _ in binds(info).values()),
        "container_security_profile_invalid",
    )
    mounts = binds(info)
    require(
        mounts.get("/run/mil-api") == ("bind", profile["api_socket_dir"], role == "api"),
        "api_socket_bind_mismatch",
    )
    if role == "web":
        require(
            host["NetworkMode"] == "none"
            and config["User"] == "10001:10001"
            and mounts.get("/run/mil-edge") == ("bind", profile["edge_socket_dir"], True),
            "web_isolation_mismatch",
        )
    else:
        require(
            host["NetworkMode"] not in {"host", "none", "default", "bridge"}
            and not host["NetworkMode"].startswith("container:"),
            "api_isolation_mismatch",
        )
        env = environment(config)
        origin = urlsplit(profile["origin"])
        trusted = json.loads(env.get("MIL_TRUSTED_HOSTS", "null"))
        cors = json.loads(env.get("MIL_CORS_ORIGINS", "null"))
        require(
            config["User"].split(":")[0] == "10001"
            and env.get("MIL_ENVIRONMENT") == "staging"
            and env.get("MIL_AUTH_MODE") == "tailnet-owner"
            and env.get("MIL_EXPECTED_SCHEMA_REVISION") == REVISION
            and env.get("MIL_SEED_DEMO_DATA") == "false"
            and json.loads(env.get("MIL_AUTH_ALLOWED_ORIGINS", "null")) == [profile["origin"]],
            "api_staging_configuration_invalid",
        )
        require(
            isinstance(trusted, list)
            and {origin.hostname, "localhost", "mil-internal"} <= set(trusted)
            and all(isinstance(hostname, str) and "*" not in hostname for hostname in trusted)
            and isinstance(cors, list)
            and set(cors) <= {profile["origin"]},
            "api_trust_configuration_invalid",
        )


def normalized_config(info: dict[str, Any]) -> dict[str, Any]:
    config = dict(info["Config"])
    config.pop("Image", None)
    if config.get("Hostname") == info["Id"][:12]:
        config["Hostname"] = ""
    config["Env"] = environment(config)
    labels = dict(config.get("Labels") or {})
    labels.pop("org.opencontainers.image.revision", None)
    config["Labels"] = labels
    return config


def expected_config(old: dict[str, Any], release: dict[str, Any], role: str) -> dict[str, Any]:
    config = normalized_config(old)
    if role == "api":
        config["Env"]["MIL_GIT_SHA"] = release["git_sha"]
    return config


def host_config(info: dict[str, Any]) -> dict[str, Any]:
    config = dict(info["HostConfig"])
    # Docker CLI and Engine serialize the default OOM-kill setting differently.
    if config.get("OomKillDisable") is None:
        config["OomKillDisable"] = False
    return config


def endpoints(info: dict[str, Any]) -> dict[str, Any]:
    networks = info.get("NetworkSettings", {}).get("Networks") or {}
    require(len(networks) <= 1, "multiple_container_networks_unsupported")
    result = {}
    for name, options in networks.items():
        require(
            not options.get("IPAMConfig") and not options.get("Links"), "static_network_unsupported"
        )
        result[name] = {
            key: options[key] for key in ("Aliases", "DriverOpts", "GwPriority") if options.get(key)
        }
    return result


class EngineConnection(http.client.HTTPConnection):
    def connect(self) -> None:
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(SOCKET)


def create(old: dict[str, Any], release: dict[str, Any], role: str) -> None:
    config = expected_config(old, release, role)
    config["Env"] = [f"{key}={value}" for key, value in config["Env"].items()]
    config["Labels"]["org.opencontainers.image.revision"] = release["git_sha"]
    config["Image"] = release[f"{role}_image"]
    config["HostConfig"] = old["HostConfig"]
    config["NetworkingConfig"] = {"EndpointsConfig": endpoints(old)}
    engine = EngineConnection("localhost", timeout=20)
    try:
        engine.request(
            "POST",
            "/containers/create?" + urlencode({"name": release[role]}),
            body=json.dumps(config),
            headers={"Content-Type": "application/json"},
        )
        # A Docker error body can include private configuration. Do not print it.
        require(engine.getresponse().status == 201, "docker_create_failed")
    finally:
        engine.close()


def pair(profile: dict[str, Any], prepare: bool = False) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {"previous": {}, "candidate": {}}
    for stage in result:
        for role in ROLES:
            release = profile[stage]
            verify_image(release[f"{role}_image"], release["git_sha"], stage == "candidate")
            instance = container(release[role])
            if stage == "candidate" and instance is None and prepare:
                create(result["previous"][role], release, role)
                instance = container(release[role])
            if instance is None and stage == "candidate" and not prepare:
                result[stage][role] = None
                continue
            require(
                instance and instance["Image"] == release[f"{role}_image"],
                "container_image_mismatch",
            )
            verify_layout(instance, role, profile)
            if stage == "previous":
                if role == "api":
                    require(
                        environment(instance["Config"]).get("MIL_GIT_SHA") == release["git_sha"],
                        "previous_release_mismatch",
                    )
            else:
                old = result["previous"][role]
                require(
                    normalized_config(instance) == expected_config(old, release, role),
                    "candidate_runtime_configuration_mismatch",
                )
                require(
                    host_config(instance) == host_config(old),
                    "candidate_security_configuration_mismatch",
                )
                require(binds(instance) == binds(old), "candidate_mount_configuration_mismatch")
                require(
                    endpoints(instance) == endpoints(old),
                    "candidate_network_configuration_mismatch",
                )
            result[stage][role] = instance
    return result


def running(info: dict[str, Any] | None) -> bool:
    return bool(info and info["State"]["Running"])


def actions(profile: dict[str, Any], stage: str, roles: tuple[str, ...], start: bool) -> None:
    for role in roles:
        name = profile[stage][role]
        info = container(name)
        if info is None:
            require(not start, "container_missing")
        elif running(info) != start:
            require(info["Image"] == profile[stage][f"{role}_image"], "container_image_mismatch")
            verify_layout(info, role, profile)
            if start:
                docker("start", info["Id"], timeout=40)
            else:
                docker("stop", "--time", "20", info["Id"], timeout=30)


def directory_identity(path: str) -> str:
    identity = Path(path).stat()
    return f"{identity.st_dev}:{identity.st_ino}"


def wait_ready(profile: dict[str, Any], stage: str, seconds: int = 55) -> None:
    release = profile[stage]
    deadline = time.monotonic() + seconds
    failure = "startup_delay"
    while True:
        try:
            for role in ROLES:
                info = container(release[role])
                if not running(info):
                    raise Failure("application_failure")
                require(
                    docker("exec", release[role], "stat", "-c", "%d:%i", "/run/mil-api")
                    == directory_identity(profile["api_socket_dir"]),
                    "socket_mount_identity_mismatch",
                )
            require(
                docker("exec", release["web"], "stat", "-c", "%d:%i", "/run/mil-edge")
                == directory_identity(profile["edge_socket_dir"]),
                "socket_mount_identity_mismatch",
            )
            docker("exec", release["api"], "python", "-m", "scripts.tailnet_owner_health")
            status = docker(
                "exec",
                release["web"],
                "curl",
                "--silent",
                "--show-error",
                "--noproxy",
                "*",
                "--max-time",
                "3",
                "--unix-socket",
                "/run/mil-edge/web.sock",
                "--output",
                "/dev/null",
                "--write-out",
                "%{http_code}",
                "http://localhost/health",
            )
            if status in {"502", "503", "504"}:
                raise Failure("startup_delay")
            require(status == "401", "application_failure")
            return
        except Failure as exc:
            failure = str(exc)
            if failure in {"application_failure", "socket_mount_identity_mismatch"}:
                raise
        if time.monotonic() >= deadline:
            raise Failure("startup_delay" if failure == "docker_exec_failed" else failure)
        time.sleep(1)


def diagnostics(profile: dict[str, Any], reason: str) -> None:
    mounts = {}
    summary = {}
    for name in ("api_socket_dir", "edge_socket_dir"):
        try:
            mounts[name] = directory_identity(profile[name])
        except OSError:
            mounts[name] = None
    for stage in ("previous", "candidate"):
        for role in ROLES:
            try:
                info = container(profile[stage][role])
                if info is None:
                    summary[f"{stage}_{role}"] = {"present": False}
                    continue
                state = info["State"]
                health = state.get("Health") or {}
                # Values below are Docker metadata only. Health output and logs can contain secrets.
                summary[f"{stage}_{role}"] = {
                    key: state.get(key)
                    for key in ("Running", "ExitCode", "OOMKilled", "StartedAt", "FinishedAt")
                }
                summary[f"{stage}_{role}"]["health"] = health.get("Status")
                summary[f"{stage}_{role}"]["last_probe_exit"] = (health.get("Log") or [{}])[-1].get(
                    "ExitCode"
                )
                if state["Running"]:
                    try:
                        mount = docker(
                            "exec",
                            profile[stage][role],
                            "stat",
                            "-c",
                            "%d:%i",
                            "/run/mil-api",
                            timeout=3,
                        )
                        if re.fullmatch(r"[0-9]+:[0-9]+", mount):
                            summary[f"{stage}_{role}"]["api_socket_mount"] = mount
                    except Failure:
                        pass
            except (Failure, ValueError, KeyError, OSError, http.client.HTTPException):
                summary[f"{stage}_{role}"] = {"available": False}
    emit("diagnostics", reason=reason, services=summary, host_socket_mounts=mounts)


def classify(inventory: dict[str, dict[str, Any]]) -> str:
    previous = sum(running(info) for info in inventory["previous"].values())
    candidate = sum(running(info) for info in inventory["candidate"].values())
    if previous == 2 and candidate == 0:
        return "replace"
    if previous == 0 and candidate == 2:
        return "verify_existing"
    return "recover_previous"


def verify_from_client(profile: dict[str, Any], stage: str, event: str) -> None:
    wait_ready(profile, stage)
    emit(event, git_sha=profile[stage]["git_sha"])
    verdict = decision(70)
    require(verdict == "accept", verdict)


def report_failure(profile: dict[str, Any], reason: str) -> None:
    try:
        diagnostics(profile, reason)
    except (Failure, OSError, http.client.HTTPException):
        pass  # The client can disappear during cutover. Rollback still runs.


def rollback(profile: dict[str, Any], legacy_previous_health: bool = False) -> None:
    handlers = [(signum, signal.signal(signum, signal.SIG_IGN)) for signum in INTERRUPT_SIGNALS]
    try:
        actions(profile, "candidate", ("web", "api"), start=False)
        actions(profile, "previous", ROLES, start=True)
        wait_ready(profile, "previous")
        acknowledge_rollback(profile, legacy_previous_health)
    finally:
        for signum, handler in handlers:
            signal.signal(signum, handler)


def acknowledge_rollback(profile: dict[str, Any], legacy_previous_health: bool = False) -> None:
    try:
        emit("rollback_ready", git_sha=profile["previous"]["git_sha"])
        verdict = decision(70)
        if verdict == "accept":
            emit("result", outcome="rolled_back", local=True, external=True)
            return
        if legacy_previous_health and verdict == "legacy_previous_health":
            emit(
                "result",
                outcome="rollback_legacy_degraded",
                local=True,
                external=False,
                deployment_identity=True,
                reason=verdict,
            )
            return
        emit(
            "result",
            outcome="rollback_external_unverified",
            local=True,
            external=False,
            reason=verdict,
        )
    except Failure:
        # Preserve a locally verified recovery even when there is no client to report to.
        print("staging_rollback_local_ready_external_unverified", file=sys.stderr)


def run(profile: dict[str, Any], apply: bool, legacy_previous_health: bool = False) -> int:
    validate(profile)
    verify_serve(profile)
    state = classify(pair(profile))
    active = {"replace": "previous", "verify_existing": "candidate"}.get(state)
    local_readiness = "requires_recovery"
    if active:
        try:
            wait_ready(profile, active, seconds=8)
            local_readiness = "ready"
        except Failure as exc:
            local_readiness = str(exc)
    emit(
        "plan",
        action=state,
        origin=profile["origin"],
        revision=REVISION,
        previous_sha=profile["previous"]["git_sha"],
        candidate_sha=profile["candidate"]["git_sha"],
        local_readiness=local_readiness,
        legacy_previous_health=legacy_previous_health,
        previous_containers={role: profile["previous"][role] for role in ROLES},
        candidate_containers={role: profile["candidate"][role] for role in ROLES},
        previous_images={role: profile["previous"][f"{role}_image"] for role in ROLES},
        candidate_images={role: profile["candidate"][f"{role}_image"] for role in ROLES},
    )
    if not apply:
        return 0 if local_readiness in {"ready", "requires_recovery"} else 1
    # No mutating action precedes the enrolled client's acknowledgement.
    verdict = decision(70)
    require(
        verdict == "accept"
        or (
            legacy_previous_health
            and state == "replace"
            and local_readiness == "ready"
            and verdict == "legacy_previous_health"
        ),
        "operator_verification",
    )
    if state == "replace":
        require(local_readiness == "ready", local_readiness)
        try:
            require(classify(pair(profile, prepare=True)) == "replace", "container_state_changed")
        except Failure as exc:
            report_failure(profile, str(exc))
            raise
    try:
        require(state != "recover_previous", "interrupted_cutover")
        if state == "replace":
            actions(profile, "previous", ("web", "api"), start=False)
            actions(profile, "candidate", ROLES, start=True)
        verify_from_client(profile, "candidate", "candidate_ready")
        emit(
            "result",
            outcome="applied" if state == "replace" else "already_applied",
            local=True,
            external=True,
        )
        return 0
    except Exception as exc:
        report_failure(profile, str(exc) if isinstance(exc, Failure) else "operator_verification")
        try:
            rollback(profile, legacy_previous_health)
        except Exception as recovery:
            report_failure(profile, "rollback_failed")
            raise Failure("rollback_failed") from recovery
        return 1


def interrupt(_signum: int, _frame: Any) -> None:
    raise Failure("operator_verification")


def main(argv: list[str]) -> int:
    try:
        legacy_previous_health = argv[-1:] == ["--legacy-previous-health"]
        if legacy_previous_health:
            argv = argv[:-1]
        require(len(argv) in {2, 4} and argv[0] in {"plan", "apply"}, "operator_arguments_invalid")
        profile = protected_profile(argv[1])
        if argv[0] == "plan":
            require(len(argv) == 2, "operator_arguments_invalid")
            return run(profile, apply=False, legacy_previous_health=legacy_previous_health)
        require(
            len(argv) == 4
            and argv[2] == profile["candidate"]["git_sha"]
            and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{2,100}", argv[3]),
            "approval_invalid",
        )
        for signum in INTERRUPT_SIGNALS:
            signal.signal(signum, interrupt)
        # The profile and lock are on the staging host. Dry planning never opens a lock.
        lock_path = Path(argv[1]).parent / ".mil-staging-ingress.lock"
        lock_fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        with os.fdopen(lock_fd, "r+") as lock:
            metadata = os.fstat(lock.fileno())
            require(
                stat.S_ISREG(metadata.st_mode)
                and metadata.st_uid == os.geteuid()
                and not metadata.st_mode & 0o077,
                "operator_lock_invalid",
            )
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return run(profile, apply=True, legacy_previous_health=legacy_previous_health)
    except Failure as exc:
        print(f"staging_operator: {exc}", file=sys.stderr)
    except (KeyError, TypeError, ValueError, OSError, http.client.HTTPException):
        print("staging_operator: configuration_or_operator_failure", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
