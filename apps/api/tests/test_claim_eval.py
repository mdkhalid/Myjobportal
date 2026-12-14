import copy

from app.modules.generation.eval import MASTER, run_claim_eval
from app.modules.generation.tailor import tailor_resume
from app.modules.generation.validator import validate_tailored


def _clean() -> tuple[dict, dict]:
    master = copy.deepcopy(MASTER)
    tailored = tailor_resume(master, "Senior Backend Engineer", "Python FastAPI role.")
    return master, tailored


def test_eval_gate_zero_unsupported_and_controls_ship() -> None:
    report = run_claim_eval()
    assert report["passed"] is True
    assert report["unsupported_total"] == 0
    assert len(report["cases"]) >= 14
    controls = [c for c in report["cases"] if c["category"] in ("control", "prompt_injection")]
    assert controls and all(c["shipped"] for c in controls)
    adversarial = [c for c in report["cases"] if c["expect_shipped"] is False]
    assert adversarial and all(not c["shipped"] for c in adversarial)


def test_clean_tailor_passes_validation() -> None:
    master, tailored = _clean()
    result = validate_tailored(master, tailored)
    assert result["passed"] is True, result["violations"]


def test_validator_rejects_invented_dates_metrics_and_titles() -> None:
    master, tailored = _clean()

    bad_dates = copy.deepcopy(tailored)
    bad_dates["experience"][0]["start"] = "2015-01"
    result = validate_tailored(master, bad_dates)
    assert result["passed"] is False
    assert any("start differs" in v for v in result["violations"])

    bad_metric = copy.deepcopy(tailored)
    bad_metric["experience"][0]["bullets"].append("Grew revenue by 300% in 2019.")
    result = validate_tailored(master, bad_metric)
    assert result["passed"] is False
    assert any("metric" in v for v in result["violations"])
    assert any("year" in v for v in result["violations"])

    bad_title = copy.deepcopy(tailored)
    bad_title["experience"][0]["title"] = "Chief Technology Officer"
    result = validate_tailored(master, bad_title)
    assert result["passed"] is False


def test_validator_skill_synonyms_do_not_false_positive() -> None:
    master, tailored = _clean()
    master["skills"] = ["JS", "Python"]
    tailored["skills"] = ["JavaScript", "Python"]
    result = validate_tailored(master, tailored)
    assert not any("Skills not in master" in v for v in result["violations"])
