# Verification commands

Run from `integrations/mil-daniel-market-data/` with Python 3.12 and the pinned kit requirements. The MIL model smoke uses an environment with MIL's dependencies, including SQLAlchemy 2.0.58. Logs use path placeholders to omit machine-local details.

```bash
sha256sum -c SHA256SUMS
python generate_assets.py
MIL_BASELINE_ROOT="$mil_snapshot" PYTHONPATH="$mil_snapshot" \
  python -m unittest discover -s tests -v
python -m market_contract.demo
ruff check --no-cache --select E,F,I --line-length 100 .
MYPYPATH="$mil_snapshot" python -m mypy --follow-imports=silent --no-incremental market_contract
```

Use an archive extracted from `git archive 26cfcd49a83a143f1f605058f731318aed76d3f7` as `mil_snapshot`. With that variable omitted, the pure contract suite can run without the optional MIL model smoke. The recorded run supplied the snapshot and skipped no contract tests.

To reproduce the selected MIL regression suite, run from the archived MIL tree with `mil_python_bin` pointing to the existing MIL environment and `test_dir` pointing to writable scratch storage.

```bash
env -i PATH="$mil_python_bin:$PATH" PYTHONPATH="$mil_snapshot" LANG=C.UTF-8 \
  MIL_ENVIRONMENT=test MIL_DATABASE_URL="sqlite:///$test_dir/mil-regression.db" \
  MIL_REFERENCE_NETWORK_ENABLED=false MIL_SCHEDULER_ENABLED=false \
  MIL_RAW_OBJECT_STORE_ROOT="$test_dir/raw" MIL_BACKUP_ROOT="$test_dir/backups" \
  HTTP_PROXY=http://127.0.0.1:1 HTTPS_PROXY=http://127.0.0.1:1 \
  python -m pytest -q --basetemp "$test_dir/pytest" \
    tests/test_market_data_platform.py tests/test_bar_identity.py \
    tests/test_provider_failure_atomicity.py tests/test_world_data.py \
    tests/test_v015_provider_provenance.py
```

The original synthetic-only reproduction was run on the checksum-verified input ZIP. Its sanitized output is in `original-reproduction.txt`. The equivalent corrected regression is `test_exact_relabel_regression_at_both_boundaries` in `tests/test_source_policy.py`.

The repository-wide lint check was run from the review worktree root with
`ruff check --no-cache .`. The original valid JSON examples matched the input ZIP byte for byte.
