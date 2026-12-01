# CONTROL FINAL REPORT — MIL-DANIEL-INTEGRATION-01-FIX-01

| Item | Evidence |
|---|---|
| Repository | `luciano20081972-ctrl/market-intelligence-lab` |
| Base | `main` at `26cfcd49a83a143f1f605058f731318aed76d3f7` |
| Review branch | `control/mil-daniel-integration-01-fix-01` |
| Implementation revision | The Git commit containing this report |
| Input ZIP SHA-256 | `55d77564b75cb39335433f470251189f31dfa54dcac41159ebb97ec1d37ab422` |

**OBSERVED.** Changing only the bundled example’s dataset from SYNTHETIC to REAL, keeping provider `synthetic`, and supplying a matching expected REAL request with fixture mode off made the original consumer return two bars. The change was limited to a disposable fixture.

**TESTED.** The corrected wire validator rejects that request. The consumer also rejects the payload when the matching expected request is constructed without validation. Other regressions cover reserved source IDs, provider/source and dataset-class mismatches, unknown identities, missing provenance, invalid dataset labels, all non-VERIFIED states, and explicit fixture acceptance and rejection.

**VERIFIED in the isolated workspace.** The 25 pre-existing contract checks and 15 new tests passed. The existing MIL regression subset returned 50 passed. Ruff and MyPy passed. Commands and sanitized outputs accompany the package. Tests used the archived MIL baseline, disposable fixtures, and mock transports.

**Compatibility and security.** Wire version 1.0.0 keeps its field layout. The schema and semantic validators tighten invalid combinations. The consumer requires an independently supplied policy for REAL, with no real identities in its default policy. A matching binding and checksum still require an authenticated source and transport. The review package is isolated from MIL application code and deployment. The proposed new files contain synthetic fixtures and sanitized logs only.

**UNKNOWN.** Real-provider eligibility, producer authentication and authorization, integration against Daniel's frozen specification, and Control acceptance. GitHub publication and draft PR status are established through the remote branch and pull request metadata.

**Next gate.** Independently review the synthetic-only acceptance regressions. The third integration gate is a candidate for recovery. A move from 40% to 60% requires Control acceptance. Leave integration with any live source to a separately authorized milestone.
