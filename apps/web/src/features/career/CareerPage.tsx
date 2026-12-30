import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";

import { api } from "../../lib/api";

function formatMoney(value: number | null | undefined, currency: string): string {
  if (value === null || value === undefined) return "—";
  return `${Math.round(value).toLocaleString()} ${currency}`;
}

export function CareerPage() {
  const [currency, setCurrency] = useState("USD");
  const [titleFilter, setTitleFilter] = useState("");
  const [prepJobId, setPrepJobId] = useState("");

  const roadmapQuery = useQuery({
    queryKey: ["career-roadmap"],
    queryFn: () => api.getSkillRoadmap(),
  });
  const salaryQuery = useQuery({
    queryKey: ["career-salary", currency, titleFilter],
    queryFn: () =>
      api.getSalaryInsights({
        currency,
        title_contains: titleFilter.trim() || undefined,
      }),
  });
  const planQuery = useQuery({
    queryKey: ["career-plan", currency],
    queryFn: () => api.getCareerPlan({ currency }),
  });
  const prepQuery = useQuery({
    queryKey: ["career-prep", prepJobId],
    queryFn: () => api.getInterviewPrep(prepJobId),
    enabled: Boolean(prepJobId),
  });

  const roadmap = roadmapQuery.data;
  const salary = salaryQuery.data;
  const plan = planQuery.data;
  const prep = prepQuery.data;

  return (
    <section className="page">
      <header className="page-head">
        <h1>Career</h1>
        <p className="muted">
          Skill roadmap, market salary signals, interview prep, and a weekly plan — all
          grounded in your matches and confirmed facts.
        </p>
      </header>

      <div className="card">
        <h2>Skill roadmap</h2>
        {roadmapQuery.isLoading ? <p className="muted">Loading roadmap…</p> : null}
        {roadmapQuery.isError ? (
          <p className="error">Could not load the skill roadmap. Run matching first, then retry.</p>
        ) : null}
        {roadmap && roadmap.items.length === 0 ? (
          <p className="muted">
            No skill gaps in your current top matches ({roadmap.matches_considered} considered).
            Run matching to build a roadmap.
          </p>
        ) : null}
        {roadmap && roadmap.items.length > 0 ? (
          <>
            <p className="muted">
              Prioritized from {roadmap.total_gap_mentions} gap mentions across{" "}
              {roadmap.matches_considered} matches · {roadmap.generated_by}
            </p>
            <ol className="roadmap-list">
              {roadmap.items.map((item) => (
                <li key={item.skill} className="card">
                  <strong>
                    #{item.priority} {item.skill}
                  </strong>{" "}
                  <span className="chip">{Math.round(item.share * 100)}% of gaps</span>
                  <p className="muted">{item.why}</p>
                  <ul>
                    {item.actions.map((action) => (
                      <li key={action}>{action}</li>
                    ))}
                  </ul>
                </li>
              ))}
            </ol>
          </>
        ) : null}
      </div>

      <div className="card">
        <h2>Salary insights</h2>
        <div className="filters">
          <label>
            Currency
            <input value={currency} onChange={(e) => setCurrency(e.target.value.toUpperCase())} />
          </label>
          <label>
            Title contains
            <input
              value={titleFilter}
              onChange={(e) => setTitleFilter(e.target.value)}
              placeholder="e.g. Backend"
            />
          </label>
        </div>
        {salaryQuery.isLoading ? <p className="muted">Loading salary signals…</p> : null}
        {salaryQuery.isError ? <p className="error">Could not load salary insights.</p> : null}
        {salary ? (
          <>
            <p className="muted">
              Sample n={salary.sample_size} · last {salary.window_days} days · sources:{" "}
              {salary.sources.length ? salary.sources.join(", ") : "none reported"}
            </p>
            {salary.warnings.map((warning) => (
              <p key={warning} className="chip warn">
                {warning}
              </p>
            ))}
            <div className="breakdown">
              <span className="chip">min {formatMoney(salary.band.min, salary.currency)}</span>
              <span className="chip">p25 {formatMoney(salary.percentiles.p25, salary.currency)}</span>
              <span className="chip">median {formatMoney(salary.band.median, salary.currency)}</span>
              <span className="chip">p75 {formatMoney(salary.percentiles.p75, salary.currency)}</span>
              <span className="chip">p90 {formatMoney(salary.percentiles.p90, salary.currency)}</span>
              <span className="chip">max {formatMoney(salary.band.max, salary.currency)}</span>
            </div>
            {salary.sample_size === 0 ? (
              <p className="muted">
                No posted salaries in this window/currency yet — ranges appear as jobs with
                salary data are ingested.
              </p>
            ) : null}
          </>
        ) : null}
      </div>

      <div className="card">
        <h2>Weekly career plan</h2>
        {planQuery.isLoading ? <p className="muted">Building your plan…</p> : null}
        {planQuery.isError ? <p className="error">Could not build your weekly plan.</p> : null}
        {plan ? (
          <>
            <p>{plan.summary}</p>
            <p className="muted">{plan.generated_by}</p>
            <ol className="roadmap-list">
              {plan.days.map((day) => (
                <li key={day.day}>
                  <strong>Day {day.day}</strong> <span className="chip">{day.kind}</span> {day.title}
                </li>
              ))}
            </ol>
          </>
        ) : null}
      </div>

      <div className="card">
        <h2>Interview prep</h2>
        <p className="muted">
          Paste a job ID (from Jobs or Matches) to generate questions grounded in your
          confirmed facts.
        </p>
        <label>
          Job ID
          <input
            value={prepJobId}
            onChange={(e) => setPrepJobId(e.target.value.trim())}
            placeholder="job uuid"
          />
        </label>
        {prepJobId ? (
          <p className="muted">
            <Link to={`/app/jobs/${prepJobId}`}>Open this job</Link>
          </p>
        ) : null}
        {prepQuery.isLoading ? <p className="muted">Preparing questions…</p> : null}
        {prepQuery.isError ? <p className="error">Could not load interview prep for that job.</p> : null}
        {prep ? (
          <>
            <p className="muted">
              {prep.job_title} · {prep.generated_by}
            </p>
            <ol className="roadmap-list">
              {prep.questions.map((item, index) => (
                <li key={`${item.kind}-${index}`} className="card">
                  <span className="chip">{item.kind}</span>{" "}
                  {item.skill ? <span className="chip">{item.skill}</span> : null}
                  <p>
                    <strong>{item.question}</strong>
                  </p>
                  <p className="muted">{item.why}</p>
                  {item.star ? (
                    <ul>
                      <li>
                        <strong>Situation:</strong> {item.star.situation}
                      </li>
                      <li>
                        <strong>Task:</strong> {item.star.task}
                      </li>
                      <li>
                        <strong>Action:</strong> {item.star.action}
                      </li>
                      <li>
                        <strong>Result:</strong> {item.star.result}
                      </li>
                    </ul>
                  ) : null}
                </li>
              ))}
            </ol>
          </>
        ) : null}
      </div>
    </section>
  );
}
