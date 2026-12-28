"""Golden parse eval runner (deterministic baseline).

Exit 0 when the deterministic parser meets targets OR when below target but
the report prints (baseline tracking mode). ``--strict`` exits 1 below
target — use in CI once the LLM path is keyed and meets the gate.
"""

import sys

from app.modules.resumes.parse_eval import run_parse_eval


def main() -> int:
    report = run_parse_eval()
    print(f"parser={report['parser']} cases={report['cases']}")
    print(
        f"overall={report['overall_accuracy']} "
        f"experience_skills={report['experience_skills_accuracy']} "
        f"passed={report['passed']}"
    )
    for field, value in report["per_field"].items():
        print(f"  {field}: {value}")
    for case in report["per_case"]:
        missed = [name for name, ok in case["fields"].items() if not ok]
        print(f"  case {case['name']}: accuracy={case['accuracy']} missed={missed}")
    if "--strict" in sys.argv and not report["passed"]:
        print("parse eval gate FAILED (strict)", file=sys.stderr)
        return 1
    print("parse eval ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
