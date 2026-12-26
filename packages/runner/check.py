"""Run the synthetic release gate locally, with no provider calls."""

import sys

from packages.domain.gate import gate
from packages.domain.runs import compare


def main(candidate):
    if candidate not in {"broken", "fixed"}:
        return 2
    report = compare(
        {"cases": [{"id": i, "expected": "defer"} for i in range(120)]}, candidate
    )
    result = gate(report["trials"], candidate)
    print(result)
    return {"pass": 0, "fail": 1, "inconclusive": 2}[result["decision"]]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) == 2 else ""))
