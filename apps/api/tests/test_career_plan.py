from app.modules.career.agent import build_weekly_plan


def test_build_weekly_plan_is_bounded_and_grounded() -> None:
    plan = build_weekly_plan(
        roadmap_skills=["kubernetes", "kafka"],
        top_match_titles=["Senior Backend Engineer"],
        median_salary=150000.0,
        currency="USD",
    )

    assert len(plan.days) == 7
    assert [day.day for day in plan.days] == [1, 2, 3, 4, 5, 6, 7]
    titles = " ".join(day.title for day in plan.days)
    assert "kubernetes" in titles
    assert "Senior Backend Engineer" in titles
    assert "150,000 USD" in titles
    assert "kubernetes" in plan.summary


def test_build_weekly_plan_with_no_signals_still_sane() -> None:
    plan = build_weekly_plan(
        roadmap_skills=[],
        top_match_titles=[],
        median_salary=None,
        currency="USD",
    )
    assert len(plan.days) == 7
    assert all(day.title for day in plan.days)
    assert "profile completeness" in plan.summary
