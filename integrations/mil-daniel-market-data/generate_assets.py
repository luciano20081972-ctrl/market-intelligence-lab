"""Regenerate checked-in schema and examples from fixed synthetic inputs."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from market_contract.contract import MarketExport

sys.path.insert(0, str(Path(__file__).resolve().parent / "tests"))
from helpers import ROOT, make_fixture  # noqa: E402


def write(path: str, value: dict) -> None:
    (ROOT / path).write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main() -> None:
    fixture = make_fixture()
    schema = MarketExport.model_json_schema(mode="serialization")
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    write("schemas/market-export-v1.schema.json", schema)
    valid = fixture.export().model_dump(mode="json")
    write("fixtures/valid-verified-synthetic.json", valid)
    write("fixtures/valid-unavailable.json", fixture.export(rows=[]).model_dump(mode="json"))
    degraded = fixture.export(rows=fixture.rows[:1]).model_dump(mode="json")
    write("fixtures/valid-degraded.json", degraded)
    unknown = fixture.export(calendar_complete=False).model_dump(mode="json")
    write("fixtures/valid-unknown.json", unknown)
    stale = fixture.request.model_copy(update={"max_retrieval_age_seconds": 539})
    write("fixtures/valid-stale.json", fixture.export(request=stale).model_dump(mode="json"))
    write("fixtures/invalid-version.json", valid | {"schema_version": "2.0.0"})
    relabeled = valid | {"request": valid["request"] | {"dataset": "REAL"}}
    write("fixtures/invalid-synthetic-relabeled-real.json", relabeled)
    invalid = fixture.export().model_dump(mode="json")
    invalid["observations"][0]["bar"]["prices"]["open"] = 100
    write("fixtures/invalid-price-type.json", invalid)


if __name__ == "__main__":
    main()
