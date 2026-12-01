"""Run the example Daniel consumer against the bundled JSON files."""

from __future__ import annotations

import json
from pathlib import Path

from market_contract.consumer import UnsuitableData, require_usable_bars
from market_contract.contract import ExportRequest, SessionWindow

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def main() -> None:
    input_data = json.loads((FIXTURES / "mil-input.json").read_bytes())
    request = ExportRequest.model_validate(input_data["request"])
    sessions = [SessionWindow.model_validate(item) for item in input_data["sessions"]]
    for file, allow_synthetic in (
        ("valid-verified-synthetic.json", True),
        ("valid-verified-synthetic.json", False),
        ("valid-unavailable.json", True),
        ("invalid-price-type.json", True),
    ):
        try:
            bars = require_usable_bars(
                (FIXTURES / file).read_bytes(),
                expected_request=request,
                expected_sessions=sessions,
                decision_time=request.as_of,
                allow_synthetic=allow_synthetic,
            )
            print(f"{file}: accepted {len(bars)} fixture bars")
        except UnsuitableData as exc:
            print(f"{file}: rejected ({exc})")


if __name__ == "__main__":
    main()
