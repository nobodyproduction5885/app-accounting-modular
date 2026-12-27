import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { api } from "./api";
import type { Account, Budget, BudgetDetail, BudgetReport, Workspace } from "./types";

function amount(value: string, currency: string): string {
  return new Intl.NumberFormat(undefined, { style: "currency", currency }).format(Number(value || 0));
}

export function BudgetView({ workspace, accounts }: { workspace: Workspace; accounts: Account[] }) {
  const [budgets, setBudgets] = useState<Budget[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [detail, setDetail] = useState<BudgetDetail | null>(null);
  const [report, setReport] = useState<BudgetReport | null>(null);
  const [name, setName] = useState("Annual budget");
  const [startDate, setStartDate] = useState(`${new Date().getFullYear()}-01-01`);
  const [endDate, setEndDate] = useState(`${new Date().getFullYear()}-12-31`);
  const [lineAccountId, setLineAccountId] = useState<number | "">("");
  const [linePeriod, setLinePeriod] = useState(startDate);
  const [lineAmount, setLineAmount] = useState("");
  const [draftLines, setDraftLines] = useState<Array<{ account_id: number; period_start: string; amount: string }>>([]);
  const [error, setError] = useState("");

  const selected = useMemo(() => budgets.find((item) => item.id === selectedId) ?? null, [budgets, selectedId]);

  const loadBudgets = useCallback(async () => {
    const rows = await api.budgets(workspace.id);
    setBudgets(rows);
    setSelectedId((current) => current && rows.some((item) => item.id === current) ? current : rows[0]?.id ?? null);
  }, [workspace.id]);

  const loadDetail = useCallback(async () => {
    if (!selectedId) {
      setDetail(null);
      setReport(null);
      return;
    }
    const [nextDetail, nextReport] = await Promise.all([
      api.budget(workspace.id, selectedId),
      api.budgetReport(workspace.id, selectedId)
    ]);
    setDetail(nextDetail);
    setReport(nextReport);
    setDraftLines(nextDetail.lines.map((line) => ({
      account_id: line.account_id,
      period_start: line.period_start,
      amount: line.amount
    })));
  }, [workspace.id, selectedId]);

  useEffect(() => { void loadBudgets().catch((reason) => setError(reason instanceof Error ? reason.message : "Could not load budgets.")); }, [loadBudgets]);
  useEffect(() => { void loadDetail().catch((reason) => setError(reason instanceof Error ? reason.message : "Could not load budget.")); }, [loadDetail]);

  async function create(event: FormEvent) {
    event.preventDefault();
    setError("");
    try {
      const created = await api.createBudget(workspace.id, {
        name,
        start_date: startDate,
        end_date: endDate,
        currency: workspace.base_currency
      });
      await loadBudgets();
      setSelectedId(created.id);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not create budget.");
    }
  }

  function addLine(event: FormEvent) {
    event.preventDefault();
    if (!lineAccountId || !lineAmount) return;
    const key = `${lineAccountId}:${linePeriod}`;
    const next = draftLines.filter((line) => `${line.account_id}:${line.period_start}` !== key);
    next.push({ account_id: lineAccountId, period_start: linePeriod, amount: lineAmount });
    next.sort((left, right) => left.period_start.localeCompare(right.period_start) || left.account_id - right.account_id);
    setDraftLines(next);
    setLineAmount("");
  }

  async function saveLines() {
    if (!selectedId) return;
    setError("");
    try {
      await api.replaceBudgetLines(workspace.id, selectedId, draftLines);
      await loadDetail();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save budget lines.");
    }
  }

  async function refreshReport() {
    if (!selectedId) return;
    try {
      setReport(await api.budgetReport(workspace.id, selectedId, true));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not refresh budget report.");
    }
  }

  return (
    <div className="stack">
      {error && <div className="error" role="alert">{error}</div>}
      <section className="grid-two">
        <div className="panel">
          <h2>Budgets</h2>
          {budgets.length ? (
            <label>
              Budget
              <select value={selectedId ?? ""} onChange={(event) => setSelectedId(Number(event.target.value) || null)}>
                {budgets.map((budget) => <option key={budget.id} value={budget.id}>{budget.name}</option>)}
              </select>
            </label>
          ) : <p className="empty">Create your first budget.</p>}
        </div>
        <div className="panel">
          <h2>New budget</h2>
          <form className="form-grid" onSubmit={create}>
            <label>Name<input value={name} onChange={(event) => setName(event.target.value)} /></label>
            <label>Start<input type="date" value={startDate} onChange={(event) => { setStartDate(event.target.value); setLinePeriod(event.target.value); }} /></label>
            <label>End<input type="date" value={endDate} onChange={(event) => setEndDate(event.target.value)} /></label>
            <div className="span-all"><button className="primary">Create budget</button></div>
          </form>
        </div>
      </section>

      {selected && detail && (
        <section className="grid-two">
          <div className="panel">
            <h2>Plan lines</h2>
            <form className="form-grid" onSubmit={addLine}>
              <label>
                Account
                <select value={lineAccountId} onChange={(event) => setLineAccountId(Number(event.target.value) || "")}>
                  <option value="">Choose…</option>
                  {accounts.filter((account) => account.is_active).map((account) => (
                    <option key={account.id} value={account.id}>{account.code ? `${account.code} · ` : ""}{account.name}</option>
                  ))}
                </select>
              </label>
              <label>Period<input type="date" value={linePeriod} onChange={(event) => setLinePeriod(event.target.value)} /></label>
              <label>Amount<input inputMode="decimal" value={lineAmount} onChange={(event) => setLineAmount(event.target.value)} /></label>
              <div className="span-all button-row"><button>Add / replace line</button><button type="button" className="primary" onClick={() => void saveLines()}>Save all lines</button></div>
            </form>
            <div className="table-wrap">
              <table><thead><tr><th>Period</th><th>Account</th><th>Amount</th><th /></tr></thead>
                <tbody>{draftLines.map((line) => {
                  const account = accounts.find((item) => item.id === line.account_id);
                  return <tr key={`${line.account_id}:${line.period_start}`}><td>{line.period_start}</td><td>{account?.name ?? line.account_id}</td><td>{amount(line.amount, selected.currency)}</td><td><button onClick={() => setDraftLines(draftLines.filter((item) => item !== line))}>Remove</button></td></tr>;
                })}</tbody>
              </table>
            </div>
          </div>

          <div className="panel">
            <div className="section-heading"><h2>Budget vs actual</h2><button onClick={() => void refreshReport()}>Refresh</button></div>
            {report ? <>
              <div className="metric-grid compact">
                <div className="metric"><span>Budget</span><strong>{amount(report.total_budget, report.currency)}</strong></div>
                <div className="metric"><span>Actual</span><strong>{amount(report.total_actual, report.currency)}</strong></div>
                <div className="metric"><span>Variance</span><strong>{amount(report.total_variance, report.currency)}</strong></div>
              </div>
              <div className="table-wrap"><table><thead><tr><th>Period</th><th>Account</th><th>Budget</th><th>Actual</th><th>Variance</th></tr></thead>
                <tbody>{report.lines.map((line) => <tr key={`${line.account_id}:${line.period_start}`}><td>{line.period_start}</td><td>{line.account_name}</td><td>{amount(line.budget_amount, report.currency)}</td><td>{amount(line.actual_amount, report.currency)}</td><td>{amount(line.variance, report.currency)}</td></tr>)}</tbody>
              </table></div>
            </> : <p className="empty">Add budget lines to see variance reporting.</p>}
          </div>
        </section>
      )}
    </div>
  );
}
