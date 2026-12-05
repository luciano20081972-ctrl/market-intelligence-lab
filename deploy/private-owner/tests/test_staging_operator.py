"""Control-plane negative tests for staging, with subprocesses replaced at the Docker boundary."""

from __future__ import annotations

import importlib.util
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import call, patch

TARGET = Path(__file__).resolve().parents[1] / "ops/staging-operator.py"
SPEC = importlib.util.spec_from_file_location("staging_operator", TARGET)
assert SPEC is not None and SPEC.loader is not None
operator = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(operator)

PROFILE = {
    "environment": "staging",
    "origin": "https://mil-stage.example.ts.net:8443",
    "revision": "f01800000001",
    "api_socket_dir": "/disposable/api",
    "edge_socket_dir": "/disposable/edge",
    "previous": {
        "git_sha": "1" * 40,
        "api": "mil-prev-api",
        "web": "mil-prev-web",
        "api_image": "sha256:" + "a" * 64,
        "web_image": "sha256:" + "a" * 64,
    },
    "candidate": {
        "git_sha": "2" * 40,
        "api": "mil-next-api",
        "web": "mil-next-web",
        "api_image": "sha256:" + "b" * 64,
        "web_image": "sha256:" + "b" * 64,
    },
}
ACTIVE = {"State": {"Running": True}}
STOPPED = {"State": {"Running": False}}


class OperatorTests(unittest.TestCase):
    def test_profile_accepts_control_staging_names_and_rejects_other_control_names(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("api", "edge"):
                (root / name).mkdir(mode=0o700)
            profile = {
                **PROFILE,
                "api_socket_dir": str(root / "api"),
                "edge_socket_dir": str(root / "edge"),
                "previous": {
                    **PROFILE["previous"],
                    "api": "control-mil-stage-api",
                    "web": "control-mil-stage-web",
                },
                "candidate": {
                    **PROFILE["candidate"],
                    "api": "control-mil-stage-candidate-api",
                    "web": "control-mil-stage-candidate-web",
                },
            }
            operator.validate(profile)
            for invalid in ("control-mil-prod-api", "control-mil-stage-", "control-mil-stage-/api"):
                with self.subTest(invalid=invalid):
                    profile["candidate"]["api"] = invalid
                    with self.assertRaisesRegex(operator.Failure, "container_identity_invalid"):
                        operator.validate(profile)

    def test_legacy_previous_requires_opt_in_and_local_readiness_before_cutover(self) -> None:
        state = {
            "previous": dict.fromkeys(operator.ROLES, ACTIVE),
            "candidate": dict.fromkeys(operator.ROLES),
        }
        for opt_in, ready in ((False, True), (True, False), (True, True)):
            with (
                self.subTest(opt_in=opt_in, ready=ready),
                patch.object(operator, "validate"),
                patch.object(operator, "verify_serve"),
                patch.object(operator, "pair", return_value=state) as pair,
                patch.object(
                    operator,
                    "wait_ready",
                    side_effect=None if ready else operator.Failure("startup_delay"),
                ),
                patch.object(operator, "emit"),
                patch.object(operator, "actions") as actions,
                patch.object(operator, "verify_from_client"),
                patch.object(operator, "decision", return_value="legacy_previous_health"),
            ):
                if opt_in and ready:
                    self.assertEqual(operator.run(PROFILE, True, opt_in), 0)
                    pair.assert_called_with(PROFILE, prepare=True)
                    self.assertEqual(actions.call_count, 2)
                else:
                    with self.assertRaisesRegex(operator.Failure, "operator_verification"):
                        operator.run(PROFILE, True, opt_in)
                    pair.assert_called_once_with(PROFILE)
                    actions.assert_not_called()

    def test_candidate_cannot_be_accepted_with_legacy_previous_verdict(self) -> None:
        with (
            patch.object(operator, "wait_ready"),
            patch.object(operator, "emit"),
            patch.object(operator, "decision", return_value="legacy_previous_health"),
        ):
            with self.assertRaisesRegex(operator.Failure, "legacy_previous_health"):
                operator.verify_from_client(PROFILE, "candidate", "candidate_ready")

    def test_legacy_rollback_reports_identity_but_not_external_health(self) -> None:
        with (
            patch.object(operator, "actions"),
            patch.object(operator, "wait_ready") as ready,
            patch.object(operator, "emit") as emit,
            patch.object(operator, "decision", return_value="legacy_previous_health"),
        ):
            operator.rollback(PROFILE, legacy_previous_health=True)
            ready.assert_called_once_with(PROFILE, "previous")
            emit.assert_called_with(
                "result",
                outcome="rollback_legacy_degraded",
                local=True,
                external=False,
                deployment_identity=True,
                reason="legacy_previous_health",
            )

    def test_engine_oom_default_normalization_preserves_explicit_override(self) -> None:
        absent = operator.host_config({"HostConfig": {"OomKillDisable": None, "Memory": 100}})
        disabled = operator.host_config({"HostConfig": {"OomKillDisable": False, "Memory": 100}})
        overridden = operator.host_config({"HostConfig": {"OomKillDisable": True, "Memory": 100}})
        changed_limit = operator.host_config(
            {"HostConfig": {"OomKillDisable": None, "Memory": 200}}
        )
        self.assertEqual(absent, disabled)
        self.assertNotEqual(absent, overridden)
        self.assertNotEqual(absent, changed_limit)

    def test_replaced_container_with_wrong_image_is_never_started(self) -> None:
        instance = {**STOPPED, "Image": PROFILE["previous"]["api_image"]}
        with (
            patch.object(operator, "container", return_value=instance),
            patch.object(operator, "docker") as docker,
        ):
            with self.assertRaisesRegex(operator.Failure, "container_image_mismatch"):
                operator.actions(PROFILE, "candidate", ("api",), start=True)
            docker.assert_not_called()

    def test_invalid_environment_fails_before_docker(self) -> None:
        with patch.object(operator, "docker") as docker:
            with self.assertRaisesRegex(operator.Failure, "staging_only"):
                operator.run({**PROFILE, "environment": "production"}, apply=True)
            docker.assert_not_called()

    def test_exact_candidate_image_provenance_required(self) -> None:
        image = PROFILE["candidate"]["api_image"]
        payload = [
            {"Id": image, "Config": {"Labels": {"org.opencontainers.image.revision": "1" * 40}}}
        ]
        with patch.object(operator, "docker", return_value=json.dumps(payload)):
            with self.assertRaisesRegex(operator.Failure, "image_revision_mismatch"):
                operator.verify_image(image, "2" * 40, True)

    def test_dead_process_is_application_failure(self) -> None:
        with patch.object(operator, "container", return_value=STOPPED):
            with self.assertRaisesRegex(operator.Failure, "application_failure"):
                operator.wait_ready(PROFILE, "candidate", seconds=0)

    def test_socket_inode_mismatch_fails_before_ingress_probe(self) -> None:
        with (
            patch.object(operator, "container", return_value=ACTIVE),
            patch.object(operator.Path, "stat") as info,
            patch.object(operator, "docker", return_value="5:6") as docker,
        ):
            info.return_value.st_dev, info.return_value.st_ino = 9, 10
            with self.assertRaisesRegex(operator.Failure, "socket_mount_identity_mismatch"):
                operator.wait_ready(PROFILE, "candidate", seconds=0)
            docker.assert_called_once_with(
                "exec", "mil-next-api", "stat", "-c", "%d:%i", "/run/mil-api"
            )

    def test_readiness_timeout_preserves_startup_classification(self) -> None:
        with (
            patch.object(operator, "container", return_value=ACTIVE),
            patch.object(operator.Path, "stat") as info,
            patch.object(
                operator,
                "docker",
                side_effect=["9:10"] * 3 + [operator.Failure("docker_exec_failed")],
            ),
        ):
            info.return_value.st_dev, info.return_value.st_ino = 9, 10
            with self.assertRaisesRegex(operator.Failure, "startup_delay"):
                operator.wait_ready(PROFILE, "candidate", seconds=0)

    def test_no_mutation_without_client_plan_acknowledgement(self) -> None:
        state = {
            "previous": dict.fromkeys(operator.ROLES, ACTIVE),
            "candidate": dict.fromkeys(operator.ROLES),
        }
        with (
            patch.object(operator, "validate"),
            patch.object(operator, "verify_serve"),
            patch.object(operator, "pair", return_value=state) as pair,
            patch.object(operator, "wait_ready"),
            patch.object(operator, "emit"),
            patch.object(operator, "actions") as actions,
            patch.object(operator, "decision", return_value="authentication_denial"),
        ):
            with self.assertRaisesRegex(operator.Failure, "operator_verification"):
                operator.run(PROFILE, apply=True)
            actions.assert_not_called()
            pair.assert_called_once_with(PROFILE)

    def test_diagnostics_are_bounded_and_never_expose_inspect_values(self) -> None:
        inspected = {
            "State": {
                "Running": False,
                "ExitCode": 137,
                "OOMKilled": False,
                "Error": "FIXTURE-DO-NOT-PRINT",
                "Health": {
                    "Status": "unhealthy",
                    "Log": [{"ExitCode": 0, "Output": "FIXTURE-DO-NOT-PRINT"}],
                },
            },
            "Config": {"Env": ["SECRET=FIXTURE-DO-NOT-PRINT"]},
        }
        output = io.StringIO()
        with patch.object(operator, "container", return_value=inspected), redirect_stdout(output):
            operator.diagnostics(PROFILE, "response_parsing")
        value = json.loads(output.getvalue())
        self.assertNotIn("FIXTURE-DO-NOT-PRINT", output.getvalue())
        self.assertEqual(value["services"]["candidate_web"]["last_probe_exit"], 0)
        self.assertEqual(value["services"]["candidate_api"]["ExitCode"], 137)

    def test_rollback_requires_both_local_and_external_readiness(self) -> None:
        with (
            patch.object(operator, "actions") as actions,
            patch.object(operator, "wait_ready") as ready,
            patch.object(operator, "emit") as emit,
            patch.object(operator, "decision", return_value="incorrect_release"),
        ):
            operator.rollback(PROFILE)
            self.assertEqual(
                actions.call_args_list,
                [
                    call(PROFILE, "candidate", ("web", "api"), start=False),
                    call(PROFILE, "previous", operator.ROLES, start=True),
                ],
            )
            ready.assert_called_once_with(PROFILE, "previous")
            emit.assert_called_with(
                "result",
                outcome="rollback_external_unverified",
                local=True,
                external=False,
                reason="incorrect_release",
            )

    def test_rollback_refuses_to_claim_recovery_if_local_probe_fails(self) -> None:
        with (
            patch.object(operator, "actions"),
            patch.object(
                operator, "wait_ready", side_effect=operator.Failure("application_failure")
            ),
            patch.object(operator, "emit") as emit,
        ):
            with self.assertRaisesRegex(operator.Failure, "application_failure"):
                operator.rollback(PROFILE)
            emit.assert_not_called()


if __name__ == "__main__":
    unittest.main()
