import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { api } from "./api";
import type {
  Account,
  FinancialAccount,
  Reconciliation,
  StatementImport,
  StatementImportLine,
  Transaction,
  Workspace
} from "./types";

function parseStatementCsv(text: string): Array<{
  date: string;
  description: string;
  amount: string;
  external_ref: string | null;
}> {
  const lines = text.trim().split(/\r?\n/).filter(Boolean);
  if (lines.length < 2) throw new Error("Statement CSV needs a header and at least one data row.");
  const headers = lines[0].split(",").map((value) => value.trim().toLowerCase());
  const required = ["date", "description", "amount"];
  for (const name of required) {
    if (!headers.includes(name)) throw new Error(`Missing required column: ${name}`);
  }
  return lines.slice(1).map((line, index) => {
    const values = line.split(",").map((value) => value.trim());
    const record = Object.fromEntries(headers.map((header, position) => [header, values[position] ?? ""]));
    if (!record.date || !record.description || !record.amount) {
      throw new Error(`Statement row ${index + 2} is incomplete.`);
    }
    if (!Number.isFinite(Number(record.amount))) {
      throw new Error(`Statement row ${index + 2} has an invalid amount.`);
    }
    return {
      date: record.date,
      description: record.description,
      amount: record.amount,
      external_ref: record.external_ref || null
    };
  });
}

function LineAction({
  workspace,
  financial,
  line,
  accounts,
  transactions,
  onResolved
}: {
  workspace: Workspace;
  financial: FinancialAccount;
  line: StatementImportLine;
  accounts: Account[];
  transactions: Transaction[];
  onResolved: () => Promise<void>;
}) {
  const [counterAccount, setCounterAccount] = useState<number | "">("");
  const [transactionId, setTransactionId] = useState<number | "">("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  if (line.status !== "UNMATCHED") {
    return <span className="pill">{line.status.toLowerCase()}</span>;
  }

  async function resolve(payload: object) {
    setBusy(true);
    setError("");
    try {
      await api.resolveStatementLine(workspace.id, financial.id, line.id, payload);
      await onResolved();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not resolve statement line.");
    } finally {
      setBusy(false);
    }
  }

  const counterOptions = accounts.filter(
    (account) => account.id !== financial.ledger_account_id && account.is_active
  );

  return (
    <div className="line-actions">
      <select
        aria-label={`Counter account for ${line.description}`}
        value={counterAccount}
        onChange={(event) => setCounterAccount(Number(event.target.value) || "")}
      >
        <option value="">Create using category…</option>
        {counterOptions.map((account) => (
          <option key={account.id} value={account.id}>
            {account.code ? `${account.code} · ` : ""}{account.name}
          </option>
        ))}
      </select>
      <button
        type="button"
        disabled={busy || !counterAccount}
        onClick={() => void resolve({ counter_account_id: counterAccount })}
      >
        Create
      </button>
      <select
        aria-label={`Existing transaction for ${line.description}`}
        value={transactionId}
        onChange={(event) => setTransactionId(Number(event.target.value) || "")}
      >
        <option value="">Match existing…</option>
        {transactions.map((transaction) => (
          <option key={transaction.id} value={transaction.id}>
            {transaction.date} · {transaction.description}
          </option>
        ))}
      </select>
      <button
        type="button"
        disabled={busy || !transactionId}
        onClick={() => void resolve({ transaction_id: transactionId })}
      >
        Match
      </button>
      <button type="button" disabled={busy} onClick={() => void resolve({ ignore: true })}>
        Ignore
      </button>
      {error && <small className="error">{error}</small>}
    </div>
  );
}

export function ReconcileView({
  workspace,
  accounts
}: {
  workspace: Workspace;
  accounts: Account[];
}) {
  const [financialAccounts, setFinancialAccounts] = useState<FinancialAccount[]>([]);
  const [selectedFinancialId, setSelectedFinancialId] = useState<number | null>(null);
  const [statements, setStatements] = useState<StatementImport[]>([]);
  const [selectedStatementId, setSelectedStatementId] = useState<number | null>(null);
  const [transactions, setTransactions] = useState<Transaction[]>([]);
  const [name, setName] = useState("");
  const [ledgerAccountId, setLedgerAccountId] = useState<number | "">("");
  const [type, setType] = useState<FinancialAccount["type"]>("BANK");
  const [statementEnd, setStatementEnd] = useState(new Date().toISOString().slice(0, 10));
  const [endingBalance, setEndingBalance] = useState("");
  const [csvText, setCsvText] = useState("date,description,amount,external_ref\n");
  const [result, setResult] = useState<Reconciliation | null>(null);
  const [error, setError] = useState("");

  const selectedFinancial = useMemo(
    () => financialAccounts.find((item) => item.id === selectedFinancialId) ?? null,
    [financialAccounts, selectedFinancialId]
  );
  const selectedStatement = useMemo(
    () => statements.find((item) => item.id === selectedStatementId) ?? null,
    [statements, selectedStatementId]
  );

  const loadFinancial = useCallback(async () => {
    const rows = await api.financialAccounts(workspace.id);
    setFinancialAccounts(rows);
    setSelectedFinancialId((current) =>
      current && rows.some((item) => item.id === current) ? current : rows[0]?.id ?? null
    );
  }, [workspace.id]);

  const loadStatements = useCallback(async () => {
    if (!selectedFinancialId) {
      setStatements([]);
      setSelectedStatementId(null);
      return;
    }
    const rows = await api.statements(workspace.id, selectedFinancialId);
    setStatements(rows);
    setSelectedStatementId((current) =>
      current && rows.some((item) => item.id === current) ? current : rows[0]?.id ?? null
    );
  }, [workspace.id, selectedFinancialId]);

  useEffect(() => {
    void Promise.all([loadFinancial(), api.transactions(workspace.id).then(setTransactions)]).catch((reason) =>
      setError(reason instanceof Error ? reason.message : "Could not load reconciliation.")
    );
  }, [loadFinancial, workspace.id]);

  useEffect(() => {
    void loadStatements().catch((reason) =>
      setError(reason instanceof Error ? reason.message : "Could not load statements.")
    );
  }, [loadStatements]);

  async function createFinancialAccount(event: FormEvent) {
    event.preventDefault();
    if (!ledgerAccountId) return;
    setError("");
    try {
      const created = await api.createFinancialAccount(workspace.id, {
        name,
        type,
        ledger_account_id: ledgerAccountId,
        currency: workspace.base_currency
      });
      setName("");
      setLedgerAccountId("");
      await loadFinancial();
      setSelectedFinancialId(created.id);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not create financial account.");
    }
  }

  async function importStatement(event: FormEvent) {
    event.preventDefault();
    if (!selectedFinancial) return;
    setError("");
    setResult(null);
    try {
      const lines = parseStatementCsv(csvText);
      const created = await api.importStatement(workspace.id, selectedFinancial.id, {
        statement_end: statementEnd,
        ending_balance: endingBalance,
        lines
      });
      await loadStatements();
      setSelectedStatementId(created.id);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not import statement.");
    }
  }

  async function refreshSelectedStatement() {
    await loadStatements();
  }

  async function reconcile() {
    if (!selectedFinancial || !selectedStatement) return;
    setError("");
    try {
      const next = await api.reconcileStatement(
        workspace.id,
        selectedFinancial.id,
        selectedStatement.id
      );
      setResult(next);
      await loadStatements();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Statement is not ready to reconcile.");
    }
  }

  return (
    <div className="stack">
      {error && <div className="error" role="alert">{error}</div>}
      <section className="grid-two">
        <div className="panel">
          <div className="section-heading">
            <div><p className="eyebrow">Bank, card, cash & loans</p><h2>Financial accounts</h2></div>
          </div>
          {financialAccounts.length === 0 ? (
            <p className="empty">Map a real-world account to its general-ledger account.</p>
          ) : (
            <div className="stack">
              <label>
                Work on
                <select
                  value={selectedFinancialId ?? ""}
                  onChange={(event) => {
                    setSelectedFinancialId(Number(event.target.value) || null);
                    setResult(null);
                  }}
                >
                  {financialAccounts.map((item) => (
                    <option key={item.id} value={item.id}>{item.name} · {item.type.replace("_", " ")}</option>
                  ))}
                </select>
              </label>
              {selectedFinancial && (
                <p className="muted small">
                  Linked ledger account #{selectedFinancial.ledger_account_id} · {selectedFinancial.currency}
                </p>
              )}
            </div>
          )}
        </div>

        <div className="panel">
          <h2>Add financial account</h2>
          <form className="stack" onSubmit={createFinancialAccount}>
            <label>Name<input value={name} onChange={(event) => setName(event.target.value)} required /></label>
            <label>
              Type
              <select value={type} onChange={(event) => setType(event.target.value as FinancialAccount["type"])}>
                {["BANK", "CREDIT_CARD", "CASH", "LOAN", "OTHER"].map((value) => (
                  <option key={value}>{value}</option>
                ))}
              </select>
            </label>
            <label>
              Ledger account
              <select
                value={ledgerAccountId}
                onChange={(event) => setLedgerAccountId(Number(event.target.value) || "")}
                required
              >
                <option value="">Choose…</option>
                {accounts.filter((account) => account.is_active).map((account) => (
                  <option key={account.id} value={account.id}>
                    {account.code ? `${account.code} · ` : ""}{account.name}
                  </option>
                ))}
              </select>
            </label>
            <button className="primary">Add financial account</button>
          </form>
        </div>
      </section>

      {selectedFinancial && (
        <section className="grid-two">
          <div className="panel">
            <h2>Import statement</h2>
            <p className="muted">
              Amounts use signed account position: bank/cash inflows positive; card/loan debt increases negative.
            </p>
            <form className="stack" onSubmit={importStatement}>
              <label>
                Statement ending date
                <input type="date" value={statementEnd} onChange={(event) => setStatementEnd(event.target.value)} />
              </label>
              <label>
                Ending balance
                <input
                  inputMode="decimal"
                  value={endingBalance}
                  onChange={(event) => setEndingBalance(event.target.value)}
                  placeholder="0.00"
                  required
                />
              </label>
              <label>
                CSV
                <textarea
                  rows={8}
                  value={csvText}
                  onChange={(event) => setCsvText(event.target.value)}
                  spellCheck={false}
                />
              </label>
              <button className="primary">Import statement</button>
            </form>
          </div>

          <div className="panel">
            <h2>Statements</h2>
            {statements.length === 0 ? (
              <p className="empty">No statements imported for this account.</p>
            ) : (
              <label>
                Statement
                <select
                  value={selectedStatementId ?? ""}
                  onChange={(event) => {
                    setSelectedStatementId(Number(event.target.value) || null);
                    setResult(null);
                  }}
                >
                  {statements.map((statement) => (
                    <option key={statement.id} value={statement.id}>
                      {statement.statement_end} · {statement.ending_balance} · {statement.status}
                    </option>
                  ))}
                </select>
              </label>
            )}
            {selectedStatement && (
              <>
                <p className="muted small">
                  {selectedStatement.lines.filter((line) => line.status === "UNMATCHED").length} unresolved of{" "}
                  {selectedStatement.lines.length}
                </p>
                <button
                  className="primary"
                  disabled={selectedStatement.lines.some((line) => line.status === "UNMATCHED")}
                  onClick={() => void reconcile()}
                >
                  Reconcile ending balance
                </button>
                {result && (
                  <div className={result.status === "COMPLETE" ? "success-box" : "warning-box"}>
                    Ledger {result.ledger_ending_balance} · Statement {result.statement_ending_balance} ·
                    Difference {result.difference} · {result.status}
                  </div>
                )}
              </>
            )}
          </div>
        </section>
      )}

      {selectedFinancial && selectedStatement && (
        <section className="panel">
          <h2>Statement lines</h2>
          <div className="statement-lines">
            {selectedStatement.lines.map((line) => (
              <article key={line.id} className="statement-line">
                <div>
                  <strong>{line.description}</strong>
                  <div className="muted small">{line.date} · {line.amount}</div>
                </div>
                <LineAction
                  workspace={workspace}
                  financial={selectedFinancial}
                  line={line}
                  accounts={accounts}
                  transactions={transactions}
                  onResolved={refreshSelectedStatement}
                />
              </article>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
