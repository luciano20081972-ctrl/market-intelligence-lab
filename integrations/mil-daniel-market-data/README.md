# MIL–Daniel market data contract 1.0.0

This corrective review package implements a read-only daily stock-data boundary against MIL v0.15.0 source models. It runs on synthetic fixtures. The adapter projects already-authorized rows, and the example Daniel consumer imports only the wire contract.

The consumer defaults to fixture-only source eligibility. It requires explicit fixture mode to accept the bundled synthetic source. REAL inputs require a caller-owned provider and source policy, with source and transport authentication handled outside this kit.

## Run locally

Use Python 3.12 and a local environment with the pinned requirements. A fresh installation of those requirements uses the Python package index. The commands after installation run offline.

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
sha256sum -c SHA256SUMS
python -m unittest discover -s tests -v
python -m market_contract.demo
```

Check archive hashes before changing or regenerating files. The plain test run skips the MIL model smoke when a baseline is absent. To run that smoke, point `MIL_BASELINE_ROOT` and `PYTHONPATH` at an archived copy of MIL commit `26cfcd49a83a143f1f605058f731318aed76d3f7` and use an interpreter with the MIL dependencies installed.

```bash
MIL_BASELINE_ROOT=/absolute/path/to/mil-main-snapshot \
PYTHONPATH=/absolute/path/to/mil-main-snapshot \
python -m unittest discover -s tests -v
```

Regenerate the schema and examples with `python generate_assets.py`. Run the tests again to check the schema and examples. See [contract semantics](docs/CONTRACT.md), [source reconciliation](docs/BASELINE.md), [integration and rollback](docs/INTEGRATION.md), and the [final assessment](CONTROL-FINAL-REPORT.md).
