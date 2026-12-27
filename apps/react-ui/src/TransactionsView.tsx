import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { api } from "./api";
import { TransactionImportPanel } from "./TransactionImportPanel";
import type { Account, Transaction, Workspace } from "./types";

type EntryMode = "expense" | "income" | "transfer" | "journal";
type SplitLine = { id: number; accountId: number | ""; amount: string };

function money(value: string, currency: string): string {
  return new Intl.NumberFormat(undefined, { style: "currency", currency }).format(Number(value || 0));
}

function decimalSum(values: string[]): string {
  const scaled = values.reduce((sum, value) => {
    const numeric = Number(value || 0);
    return sum + (Number.isFinite(numeric) ? Math.round(numeric * 10000) : 0);
  }, 0);
  return (scaled / 10000).toFixed(4);
}

export function TransactionsView({
  workspace,
  accounts
}: {
  workspace: Workspace;
  accounts: Account[];
}) {
  const [transactions, setTransactions] = useState<Transaction[]>([]);
  const [mode, setMode] = useState<EntryMode>("expense");
  const [date, setDate] = useState(new Date().toISOString().slice(0, 10));
  const [description, setDescription] = useState("");
  const [amount, setAmount] = useState("");
  const [reference, setReference] = useState("");
  const [firstAccount, setFirstAccount] = useState<number | "">("");
  const [secondAccount, setSecondAccount] = useState<number | "">("");
  const [splitEnabled, setSplitEnabled] = useState(false);
  const [splitLines, setSplitLines] = useState<SplitLine[]>([
    { id: 1, accountId: "", amount: "" },
    { id: 2, accountId: "", amount: "" }
  ]);
  const [nextSplitId, setNextSplitId] = useState(3);
  const [rememberCategory, setRememberCategory] = useState(false);
  const [rulePhrase, setRulePhrase] = useState("");
  const [suggestion, setSuggestion] = useState("");
  const [error, setError] = useState("");

  const active = useMemo(() => accounts.filter((account) => account.is_active), [accounts]);
  const assetOrLiability = active.filter((account) => account.type === "ASSET" || account.type === "LIABILITY");
  const expenses = active.filter((account) => account.type === "EXPENSE");
  const income = active.filter((account) => account.type === "REVENUE");

  const load = useCallback(async () => setTransactions(await api.transactions(workspace.id)), [workspace.id]);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    setFirstAccount("");
    setSecondAccount("");
    setSplitEnabled(false);
    setSplitLines([{ id: 1, accountId: "", amount: "" }, { id: 2, accountId: "", amount: "" }]);
    setNextSplitId(3);
    setRememberCategory(false);
    setSuggestion("");
  }, [mode]);

  function accountOptions(items: Account[]) {
    return items.map((account) => (
      <option key={account.id} value={account.id}>
        {account.code ? `${account.code} · ` : ""}{account.name}
      </option>
    ));
  }

  function updateSplit(id: number, update: Partial<SplitLine>) {
    setSplitLines((current) => current.map((line) => line.id === id ? { ...line, ...update } : line));
  }

  function addSplit() {
    setSplitLines((current) => [...current, { id: nextSplitId, accountId: "", amount: "" }]);
    setNextSplitId((value) => value + 1);
  }

  async function suggestCategory() {
    if (!description.trim() || splitEnabled || !["expense", "income"].includes(mode)) {
      setSuggestion("");
      return;
    }
    try {
      const result = await api.suggestCategorization(
        workspace.id,
        description,
        mode === "expense" ? "EXPENSE" : "INCOME"
      );
      if (result.matched && result.rule) {
        setFirstAccount(result.rule.account_id);
        setSuggestion(`Suggested from rule: ${result.rule.name}`);
      } else {
        setSuggestion("");
      }
    } catch {
      setSuggestion("");
    }
  }

  async function create(event: FormEvent) {
    event.preventDefault();
    setError("");

    let postings: Array<{ account_id: number; debit: string; credit: string; currency: string }> = [];
    let resolvedAmount = amount.trim();

    if (splitEnabled && (mode === "expense" || mode === "income")) {
      if (!secondAccount) {
        setError(mode === "expense" ? "Choose where this was paid from." : "Choose where the money was received.");
        return;
      }
      const usable = splitLines.filter((line) => line.accountId && Number(line.amount) > 0);
      if (usable.length < 2) {
        setError("A split transaction needs at least two category lines with positive amounts.");
        return;
      }
      if (new Set(usable.map((line) => line.accountId)).size !== usable.length) {
        setError("Use each split category once; combine duplicate categories into one line.");
        return;
      }
      resolvedAmount = decimalSum(usable.map((line) => line.amount));
      if (Number(resolvedAmount) <= 0) {
        setError("Split total must be positive.");
        return;
      }
      if (mode === "expense") {
        postings = [
          ...usable.map((line) => ({
            account_id: Number(line.accountId),
            debit: line.amount,
            credit: "0",
            currency: workspace.base_currency
          })),
          {
            account_id: Number(secondAccount),
            debit: "0",
            credit: resolvedAmount,
            currency: workspace.base_currency
          }
        ];
      } else {
        postings = [
          {
            account_id: Number(secondAccount),
            debit: resolvedAmount,
            credit: "0",
            currency: workspace.base_currency
          },
          ...usable.map((line) => ({
            account_id: Number(line.accountId),
            debit: "0",
            credit: line.amount,
            currency: workspace.base_currency
          }))
        ];
      }
    } else {
      if (!firstAccount || !secondAccount || firstAccount === secondAccount) {
        setError("Choose two different accounts.");
        return;
      }
      if (!resolvedAmount || !Number.isFinite(Number(resolvedAmount)) || Number(resolvedAmount) <= 0) {
        setError("Enter a positive amount.");
        return;
      }

      let debitAccount = firstAccount;
      let creditAccount = secondAccount;
      if (mode === "income" || mode === "transfer") {
        debitAccount = secondAccount;
        creditAccount = firstAccount;
      }
      postings = [
        { account_id: Number(debitAccount), debit: resolvedAmount, credit: "0", currency: workspace.base_currency },
        { account_id: Number(creditAccount), debit: "0", credit: resolvedAmount, currency: workspace.base_currency }
      ];
    }

    try {
      await api.createTransaction(workspace.id, {
        date,
        description,
        source_reference: reference || null,
        postings
      });
      setDescription("");
      setAmount("");
      setReference("");
      if (
        rememberCategory &&
        !splitEnabled &&
        (mode === "expense" || mode === "income") &&
        firstAccount
      ) {
        const phrase = (rulePhrase.trim() || description.trim()).toLowerCase();
        if (phrase) {
          try {
            await api.createCategorizationRule(workspace.id, {
              name: `${mode === "expense" ? "Expense" : "Income"}: ${phrase}`,
              kind: mode === "expense" ? "EXPENSE" : "INCOME",
              contains_text: phrase,
              account_id: firstAccount,
              priority: 100
            });
          } catch {
            // The transaction already posted successfully. A duplicate/invalid advisory rule must not undo it.
          }
        }
      }
      setSplitLines([{ id: 1, accountId: "", amount: "" }, { id: 2, accountId: "", amount: "" }]);
      setRememberCategory(false);
      setRulePhrase("");
      setSuggestion("");
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not post transaction.");
    }
  }

  const labels = {
    expense: {
      first: workspace.profile === "PERSONAL" ? "Spending category" : "Expense account",
      second: "Paid from / charged to",
      firstOptions: expenses,
      secondOptions: assetOrLiability
    },
    income: {
      first: workspace.profile === "PERSONAL" ? "Income category" : "Revenue account",
      second: "Money received into",
      firstOptions: income,
      secondOptions: assetOrLiability.filter((account) => account.type === "ASSET")
    },
    transfer: {
      first: "Move money from",
      second: "Move money to / pay down",
      firstOptions: assetOrLiability,
      secondOptions: assetOrLiability
    },
    journal: {
      first: "Debit account",
      second: "Credit account",
      firstOptions: active,
      secondOptions: active
    }
  }[mode];

  const canSplit = mode === "expense" || mode === "income";
  const splitCategoryOptions = mode === "expense" ? expenses : income;
  const splitTotal = decimalSum(splitLines.map((line) => line.amount));

  return (
    <div className="stack">
      <section className="panel">
        <div className="section-heading">
          <div><p className="eyebrow">Everyday bookkeeping</p><h2>Add activity</h2></div>
        </div>

        <div className="mode-switcher" role="group" aria-label="Transaction type">
          {(["expense", "income", "transfer", "journal"] as EntryMode[]).map((value) => (
            <button
              type="button"
              key={value}
              className={mode === value ? "active" : ""}
              onClick={() => setMode(value)}
            >
              {value === "journal" ? "Journal" : value[0].toUpperCase() + value.slice(1)}
            </button>
          ))}
        </div>

        <p className="muted">
          {mode === "expense" && "Record money spent or charged to a card."}
          {mode === "income" && "Record money earned and where it was received."}
          {mode === "transfer" && "Move value between bank, cash, card, or loan accounts without creating income or expense."}
          {mode === "journal" && "Advanced double-entry mode for accountants and adjustments."}
        </p>

        {canSplit && (
          <label className="inline-check">
            <input
              type="checkbox"
              checked={splitEnabled}
              onChange={(event) => setSplitEnabled(event.target.checked)}
            />
            Split across multiple {mode === "expense" ? "spending categories" : "income categories"}
          </label>
        )}

        <form className="form-grid" onSubmit={create}>
          <label>Date<input type="date" value={date} onChange={(event) => setDate(event.target.value)} /></label>
          <label>
            Description
            <input
              value={description}
              onChange={(event) => {
                setDescription(event.target.value);
                if (!rulePhrase) setRulePhrase(event.target.value);
              }}
              onBlur={() => void suggestCategory()}
              required
            />
            {suggestion && <span className="suggestion">{suggestion}</span>}
          </label>

          {!splitEnabled && (
            <label>
              {labels.first}
              <select value={firstAccount} onChange={(event) => setFirstAccount(Number(event.target.value) || "")} required>
                <option value="">Choose…</option>{accountOptions(labels.firstOptions)}
              </select>
            </label>
          )}

          <label>
            {labels.second}
            <select value={secondAccount} onChange={(event) => setSecondAccount(Number(event.target.value) || "")} required>
              <option value="">Choose…</option>{accountOptions(labels.secondOptions)}
            </select>
          </label>

          {!splitEnabled && (
            <label>Amount<input inputMode="decimal" value={amount} onChange={(event) => setAmount(event.target.value)} placeholder="0.00" required /></label>
          )}

          <label>Reference <span className="muted">(optional, prevents duplicate posting)</span><input value={reference} onChange={(event) => setReference(event.target.value)} /></label>

          {canSplit && !splitEnabled && (
            <div className="span-all remember-rule">
              <label className="inline-check">
                <input
                  type="checkbox"
                  checked={rememberCategory}
                  onChange={(event) => setRememberCategory(event.target.checked)}
                />
                Remember this category for similar descriptions
              </label>
              {rememberCategory && (
                <label>
                  Match descriptions containing
                  <input
                    value={rulePhrase}
                    onChange={(event) => setRulePhrase(event.target.value)}
                    placeholder={description || "merchant or keyword"}
                  />
                </label>
              )}
            </div>
          )}

          {splitEnabled && (
            <div className="span-all split-editor">
              <div className="section-heading">
                <h3>Split lines</h3>
                <strong>Total {money(splitTotal, workspace.base_currency)}</strong>
              </div>
              {splitLines.map((line) => (
                <div className="split-line" key={line.id}>
                  <select
                    aria-label="Split category"
                    value={line.accountId}
                    onChange={(event) => updateSplit(line.id, { accountId: Number(event.target.value) || "" })}
                  >
                    <option value="">Choose category…</option>
                    {accountOptions(splitCategoryOptions)}
                  </select>
                  <input
                    aria-label="Split amount"
                    inputMode="decimal"
                    value={line.amount}
                    onChange={(event) => updateSplit(line.id, { amount: event.target.value })}
                    placeholder="0.00"
                  />
                  <button
                    type="button"
                    disabled={splitLines.length <= 2}
                    onClick={() => setSplitLines((current) => current.filter((item) => item.id !== line.id))}
                  >
                    Remove
                  </button>
                </div>
              ))}
              <button type="button" onClick={addSplit}>Add another category</button>
            </div>
          )}

          {error && <div className="error span-all">{error}</div>}
          <div className="span-all"><button className="primary">Post {mode}</button></div>
        </form>
      </section>

      <section className="panel">
        <div className="section-heading"><div><p className="eyebrow">Posted ledger</p><h2>Transactions</h2></div></div>
        {transactions.length === 0 ? <p className="empty">No posted transactions yet.</p> :
          <div className="transaction-list">{transactions.map((transaction) => (
            <article key={transaction.id} className="transaction-row">
              <div><strong>{transaction.description}</strong><div className="muted small">{transaction.date}{transaction.source_reference ? ` · ${transaction.source_reference}` : ""}</div></div>
              <div className="tx-lines">{transaction.postings.map((posting, index) => (
                <span key={index}>
                  {posting.account_name}: {Number(posting.debit) !== 0 ? "Dr " : "Cr "}
                  {money(Number(posting.debit) !== 0 ? posting.debit : posting.credit, posting.currency)}
                </span>
              ))}</div>
            </article>
          ))}</div>}
      </section>

      <TransactionImportPanel workspace={workspace} onCommitted={load} />
    </div>
  );
}
