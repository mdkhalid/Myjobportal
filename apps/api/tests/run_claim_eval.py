import sys

from app.modules.generation.eval import run_claim_eval


def main() -> int:
    report = run_claim_eval()
    for case in report["cases"]:
        status = "PASS" if case["passed"] else "FAIL"
        print(
            f"[{status}] {case['category']}/{case['name']} "
            f"shipped={case['shipped']} unsupported={case['unsupported_inventions']}"
        )
    print(
        f"cases={len(report['cases'])} unsupported_total={report['unsupported_total']}"
    )
    if not report["passed"]:
        print("claim eval gate FAILED", file=sys.stderr)
        return 1
    print("claim eval gate ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
