import { useEffect, useState } from "react";
import { api } from "./api";
import type { AgingReport, BalanceSheet, CashActivity, IncomeStatement, Transaction, Workspace } from "./types";

function money(value: string | number | undefined, currency = "USD"): string {
  const numeric = Number(value ?? 0);
  return new Intl.NumberFormat(undefined, { style: "currency", currency }).format(
    Number.isFinite(numeric) ? numeric : 0
  );
}

export function DashboardView({
  workspace,
  enabledModules
}: {
  workspace: Workspace;
  enabledModules: Set<string>;
}) {
  const [income, setIncome] = useState<IncomeStatement | null>(null);
  const [balance, setBalance] = useState<BalanceSheet | null>(null);
  const [cash, setCash] = useState<CashActivity | null>(null);
  const [transactions, setTransactions] = useState<Transaction[]>([]);
  const [receivables, setReceivables] = useState<AgingReport | null>(null);
  const [payables, setPayables] = useState<AgingReport | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    const jobs: Promise<unknown>[] = [
      api.incomeStatement(workspace.id).then(setIncome),
      api.balanceSheet(workspace.id).then(setBalance),
      api.cashActivity(workspace.id).then(setCash),
      api.transactions(workspace.id).then((rows) => setTransactions(rows.slice(0, 5)))
    ];
    if (enabledModules.has("AR_AP")) {
      jobs.push(
        api.aging(workspace.id, "INVOICE").then(setReceivables),
        api.aging(workspace.id, "BILL").then(setPayables)
      );
    } else {
      setReceivables(null);
      setPayables(null);
    }
    Promise.all(jobs).catch((reason) =>
      setError(reason instanceof Error ? reason.message : "Dashboard data is unavailable.")
    );
  }, [workspace.id, enabledModules]);

  const overdueReceivables = receivables
    ? Number(receivables.days_1_30) +
      Number(receivables.days_31_60) +
      Number(receivables.days_61_90) +
      Number(receivables.days_91_plus)
    : 0;

  return (
    <div className="stack">
      <section className="hero panel">
        <p className="eyebrow">{workspace.profile.toLowerCase()} workspace</p>
        <h2>{workspace.name}</h2>
        <p>Everyday activity first. Advanced controls appear only when this workspace needs them.</p>
      </section>

      {error && <div className="error" role="alert">{error}</div>}

      <section className="metric-grid">
        <div className="metric"><span>Cash</span><strong>{cash ? money(cash.current_cash, cash.currency) : "—"}</strong></div>
        <div className="metric"><span>Net income</span><strong>{income ? money(income.net_income, income.currency) : "—"}</strong></div>
        <div className="metric"><span>Total assets</span><strong>{balance ? money(balance.total_assets, balance.currency) : "—"}</strong></div>
        <div className="metric">
          <span>{enabledModules.has("AR_AP") ? "Receivables due" : "Base currency"}</span>
          <strong>{enabledModules.has("AR_AP") && receivables ? money(receivables.total_due, receivables.currency) : workspace.base_currency}</strong>
        </div>
      </section>

      <section className="grid-two">
        <div className="panel">
          <div className="section-heading"><div><p className="eyebrow">Latest ledger activity</p><h2>Recent transactions</h2></div></div>
          {transactions.length === 0 ? <p className="empty">No posted transactions yet.</p> : transactions.map((transaction) => (
            <div className="report-line" key={transaction.id}>
              <span>{transaction.description}<small>{transaction.date}</small></span>
              <strong>{transaction.postings[0] ? money(Number(transaction.postings[0].debit) !== 0 ? transaction.postings[0].debit : transaction.postings[0].credit, transaction.postings[0].currency) : "—"}</strong>
            </div>
          ))}
        </div>

        <div className="panel">
          <div className="section-heading"><div><p className="eyebrow">Attention</p><h2>What needs review</h2></div></div>
          {enabledModules.has("AR_AP") ? (
            <>
              <div className="report-line"><span>Receivables overdue</span><strong>{receivables ? money(overdueReceivables, receivables.currency) : "—"}</strong></div>
              <div className="report-line"><span>Payables due</span><strong>{payables ? money(payables.total_due, payables.currency) : "—"}</strong></div>
            </>
          ) : (
            <p className="muted">No business receivables/payables module is enabled. Use Settings when the workspace needs it.</p>
          )}
          {cash && cash.activity.length > 0 && (
            <div className="report-line"><span>Latest cash period</span><strong>{money(cash.activity[cash.activity.length - 1].net_change, cash.currency)}</strong></div>
          )}
        </div>
      </section>
    </div>
  );
}
