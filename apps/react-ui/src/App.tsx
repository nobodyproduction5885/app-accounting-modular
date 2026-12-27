import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { api, bootstrap, clearSession, getAccessToken, login } from "./api";
import { BudgetView } from "./BudgetView";
import { DashboardView } from "./DashboardView";
import { InvoicesBillsView } from "./InvoicesBillsView";
import { ReconcileView } from "./ReconcileView";
import { SettingsView } from "./SettingsView";
import { TransactionsView } from "./TransactionsView";
import type {
  Account,
  BalanceSheet,
  IncomeStatement,
  Transaction,
  Workspace,
  WorkspaceModule,
  WorkspaceProfile
} from "./types";

type View = "home" | "transactions" | "accounts" | "reports" | "budget" | "reconcile" | "invoices" | "close" | "integrations" | "settings";

const moduleForView: Partial<Record<View, string>> = {
  transactions: "BOOKKEEPING",
  accounts: "BOOKKEEPING",
  reports: "REPORTING",
  budget: "BUDGETING",
  reconcile: "RECONCILIATION",
  invoices: "AR_AP",
  close: "CLOSE",
  integrations: "INTEGRATIONS",
};

const navLabels: Record<View, string> = {
  home: "Home",
  transactions: "Transactions",
  accounts: "Accounts",
  reports: "Reports",
  budget: "Budget",
  reconcile: "Reconcile",
  invoices: "Invoices / Bills",
  close: "Close",
  integrations: "Integrations",
  settings: "Settings"
};

function money(value: string | number | undefined, currency = "USD"): string {
  const numeric = Number(value ?? 0);
  return new Intl.NumberFormat(undefined, { style: "currency", currency }).format(Number.isFinite(numeric) ? numeric : 0);
}

function SignIn({ onReady }: { onReady: () => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [bootstrapMode, setBootstrapMode] = useState(false);
  const [workspaceName, setWorkspaceName] = useState("My Books");
  const [profile, setProfile] = useState<WorkspaceProfile>("PERSONAL");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      if (bootstrapMode) {
        await bootstrap({
          email,
          password,
          workspace: {
            name: workspaceName,
            profile,
            base_currency: "USD",
            fiscal_year_start_month: 1,
            timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC",
            locale: navigator.language || "en-US",
            create_starter_accounts: true
          }
        });
      }
      await login(email, password);
      onReady();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to continue.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="auth-shell">
      <section className="auth-card">
        <p className="eyebrow">Modular Accounting</p>
        <h1>{bootstrapMode ? "Create your first workspace" : "Welcome back"}</h1>
        <p className="muted">
          {bootstrapMode
            ? "First-time setup creates the owner, a workspace, and a starter chart of accounts."
            : "Sign in to your accounting workspace."}
        </p>
        <form onSubmit={submit} className="stack">
          {bootstrapMode && (
            <>
              <label>
                Workspace name
                <input value={workspaceName} onChange={(e) => setWorkspaceName(e.target.value)} required />
              </label>
              <label>
                Workspace type
                <select value={profile} onChange={(e) => setProfile(e.target.value as WorkspaceProfile)}>
                  <option value="PERSONAL">Personal</option>
                  <option value="BUSINESS">Business</option>
                  <option value="ORGANIZATION">Organization</option>
                </select>
              </label>
            </>
          )}
          <label>
            Email
            <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" required />
          </label>
          <label>
            Password
            <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete={bootstrapMode ? "new-password" : "current-password"} minLength={bootstrapMode ? 12 : undefined} required />
          </label>
          {error && <div className="error" role="alert">{error}</div>}
          <button className="primary" disabled={busy}>{busy ? "Working…" : bootstrapMode ? "Create workspace" : "Sign in"}</button>
        </form>
        <button className="link-button" onClick={() => { setBootstrapMode(!bootstrapMode); setError(""); }}>
          {bootstrapMode ? "I already have an account" : "First-time setup"}
        </button>
      </section>
    </main>
  );
}

function EmptyWorkspace({ onCreated }: { onCreated: (workspace: Workspace) => void }) {
  const [name, setName] = useState("My Books");
  const [profile, setProfile] = useState<WorkspaceProfile>("BUSINESS");
  const [error, setError] = useState("");

  async function create(event: FormEvent) {
    event.preventDefault();
    try {
      const created = await api.createWorkspace({
        name,
        profile,
        base_currency: "USD",
        fiscal_year_start_month: 1,
        timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC",
        locale: navigator.language || "en-US",
        create_starter_accounts: true
      });
      onCreated(created);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not create workspace.");
    }
  }

  return (
    <section className="panel narrow-panel">
      <h2>Create a workspace</h2>
      <p className="muted">Choose the simplest profile that fits. You can enable more modules later.</p>
      <form className="stack" onSubmit={create}>
        <label>Workspace name<input value={name} onChange={(e) => setName(e.target.value)} /></label>
        <label>Profile<select value={profile} onChange={(e) => setProfile(e.target.value as WorkspaceProfile)}>
          <option value="PERSONAL">Personal</option>
          <option value="BUSINESS">Business</option>
          <option value="ORGANIZATION">Organization</option>
        </select></label>
        {error && <div className="error">{error}</div>}
        <button className="primary">Create workspace</button>
      </form>
    </section>
  );
}

function AccountsView({ workspace, accounts, refresh }: { workspace: Workspace; accounts: Account[]; refresh: () => Promise<void> }) {
  const [name, setName] = useState("");
  const [code, setCode] = useState("");
  const [type, setType] = useState<Account["type"]>("EXPENSE");
  const [error, setError] = useState("");

  async function create(event: FormEvent) {
    event.preventDefault();
    setError("");
    try {
      await api.createAccount(workspace.id, { name, code: code || null, type, currency: workspace.base_currency });
      setName("");
      setCode("");
      await refresh();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not create account.");
    }
  }

  async function setActive(account: Account, isActive: boolean) {
    setError("");
    try {
      await api.updateAccount(workspace.id, account.id, { is_active: isActive });
      await refresh();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not update account.");
    }
  }

  return <div className="grid-two">
    <section className="panel">
      <div className="section-heading">
        <div><p className="eyebrow">Chart of accounts</p><h2>Accounts</h2></div>
        <span className="pill">{accounts.filter((account) => account.is_active).length} active</span>
      </div>
      <div className="table-wrap">
        <table>
          <thead><tr><th>Code</th><th>Name</th><th>Type</th><th>Currency</th><th>Status</th><th /></tr></thead>
          <tbody>{accounts.map((account) => (
            <tr key={account.id}>
              <td>{account.code ?? "—"}</td>
              <td>{account.name}</td>
              <td>{account.type}</td>
              <td>{account.currency}</td>
              <td>{account.is_active ? "Active" : "Inactive"}</td>
              <td>
                <button type="button" onClick={() => void setActive(account, !account.is_active)}>
                  {account.is_active ? "Deactivate" : "Reactivate"}
                </button>
              </td>
            </tr>
          ))}</tbody>
        </table>
      </div>
    </section>
    <section className="panel">
      <h2>Add account</h2>
      <form className="stack" onSubmit={create}>
        <label>Name<input value={name} onChange={(event) => setName(event.target.value)} required /></label>
        <label>Code<input value={code} onChange={(event) => setCode(event.target.value)} /></label>
        <label>Type<select value={type} onChange={(event) => setType(event.target.value as Account["type"])}>
          {["ASSET", "LIABILITY", "EQUITY", "REVENUE", "EXPENSE"].map((value) => <option key={value}>{value}</option>)}
        </select></label>
        {error && <div className="error">{error}</div>}
        <button className="primary">Add account</button>
      </form>
    </section>
  </div>;
}

function ReportsView({ workspace }: { workspace: Workspace }) {
  const [income, setIncome] = useState<IncomeStatement | null>(null);
  const [balance, setBalance] = useState<BalanceSheet | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    Promise.all([api.incomeStatement(workspace.id), api.balanceSheet(workspace.id)])
      .then(([nextIncome, nextBalance]) => { setIncome(nextIncome); setBalance(nextBalance); })
      .catch((reason) => setError(reason instanceof Error ? reason.message : "Reports unavailable."));
  }, [workspace.id]);

  if (error) return <div className="error">{error}</div>;
  if (!income || !balance) return <p>Loading reports…</p>;

  const netWorth = Number(balance.total_assets) - Number(balance.total_liabilities);

  return <div className="stack">
    <section className="metric-grid">
      <div className="metric"><span>Revenue</span><strong>{money(income.total_revenue, income.currency)}</strong></div>
      <div className="metric"><span>Expenses</span><strong>{money(income.total_expenses, income.currency)}</strong></div>
      <div className="metric"><span>Net income</span><strong>{money(income.net_income, income.currency)}</strong></div>
      <div className="metric">
        <span>{workspace.profile === "PERSONAL" ? "Net worth" : "Assets"}</span>
        <strong>{workspace.profile === "PERSONAL" ? money(netWorth, balance.currency) : money(balance.total_assets, balance.currency)}</strong>
      </div>
    </section>

    <section className="panel">
      <div className="section-heading"><div><p className="eyebrow">Exports</p><h2>Download reports</h2></div></div>
      <div className="button-row">
        {[
          ["income-statement", "Profit & loss"],
          ["balance-sheet", "Balance sheet"],
          ["trial-balance", "Trial balance"],
          ["general-ledger", "General ledger"],
          ["cash-activity", "Cash activity"]
        ].map(([kind, label]) => (
          <button
            key={kind}
            type="button"
            onClick={() => void api.downloadReport(workspace.id, kind as "income-statement" | "balance-sheet" | "trial-balance" | "general-ledger" | "cash-activity")}
          >
            {label} CSV
          </button>
        ))}
      </div>
    </section>

    <section className="grid-two">
      <div className="panel"><h2>Profit & loss</h2>{[...income.revenue, ...income.expenses].map((line) => <div className="report-line" key={line.account_id}><span>{line.account_name}</span><strong>{money(line.amount, income.currency)}</strong></div>)}</div>
      <div className="panel"><h2>Balance sheet</h2>{[...balance.assets, ...balance.liabilities, ...balance.equity].map((line) => <div className="report-line" key={line.account_id}><span>{line.account_name}</span><strong>{money(line.amount, balance.currency)}</strong></div>)}<div className="report-line total"><span>Current earnings</span><strong>{money(balance.current_earnings, balance.currency)}</strong></div></div>
    </section>
  </div>;
}

function Placeholder({ title }: { title: string }) {
  return <section className="panel"><h2>{title}</h2><p className="muted">This module is enabled, but its redesigned React workflow is still being moved from the existing backend/control surfaces.</p></section>;
}

export function App() {
  const [authenticated, setAuthenticated] = useState(Boolean(getAccessToken()));
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [workspaceId, setWorkspaceId] = useState<number | null>(null);
  const [modules, setModules] = useState<WorkspaceModule[]>([]);
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [view, setView] = useState<View>("home");
  const [error, setError] = useState("");

  const workspace = useMemo(() => workspaces.find(item => item.id === workspaceId) ?? null, [workspaces, workspaceId]);
  const enabled = useMemo(() => new Set(modules.filter(item => item.enabled).map(item => item.module)), [modules]);

  const loadWorkspaces = useCallback(async () => {
    try {
      const rows = await api.workspaces();
      setWorkspaces(rows);
      setWorkspaceId(current => current && rows.some(row => row.id === current) ? current : rows[0]?.id ?? null);
      setError("");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load workspaces.");
    }
  }, []);

  const loadWorkspaceData = useCallback(async () => {
    if (!workspaceId) return;
    try {
      const [nextModules, nextAccounts] = await Promise.all([api.modules(workspaceId), api.accounts(workspaceId, true)]);
      setModules(nextModules); setAccounts(nextAccounts);
      setError("");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load workspace.");
    }
  }, [workspaceId]);

  useEffect(() => { if (authenticated) void loadWorkspaces(); }, [authenticated, loadWorkspaces]);
  useEffect(() => { void loadWorkspaceData(); }, [loadWorkspaceData]);

  if (!authenticated) return <SignIn onReady={() => setAuthenticated(true)} />;

  function logout() { clearSession(); setAuthenticated(false); setWorkspaces([]); setWorkspaceId(null); }

  if (workspaces.length === 0 && !error) return <div className="app-shell"><main className="content"><EmptyWorkspace onCreated={(created) => { setWorkspaces([created]); setWorkspaceId(created.id); }} /></main></div>;

  const visibleViews = (Object.keys(navLabels) as View[]).filter(candidate => {
    const module = moduleForView[candidate];
    return !module || enabled.has(module);
  });

  return <div className="app-shell">
    <aside className="sidebar">
      <div className="brand"><div className="brand-mark">M</div><div><strong>Modular Accounting</strong><span>Practical books, scalable controls</span></div></div>
      <label className="workspace-picker"><span>Workspace</span><select value={workspaceId ?? ""} onChange={(e) => { setWorkspaceId(Number(e.target.value)); setView("home"); }}>{workspaces.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
      <nav aria-label="Primary">{visibleViews.map(item => <button key={item} className={view === item ? "active" : ""} onClick={() => setView(item)}>{navLabels[item]}</button>)}</nav>
      <button className="logout" onClick={logout}>Sign out</button>
    </aside>
    <main className="content">
      <header className="topbar"><div><p className="eyebrow">{workspace?.profile.toLowerCase()}</p><h1>{navLabels[view]}</h1></div><div className="status-dot"><span /> Connected</div></header>
      {error && <div className="error" role="alert">{error}</div>}
      {workspace && view === "home" && <DashboardView workspace={workspace} enabledModules={enabled} />}
      {workspace && view === "accounts" && <AccountsView workspace={workspace} accounts={accounts} refresh={loadWorkspaceData} />}
      {workspace && view === "transactions" && <TransactionsView workspace={workspace} accounts={accounts} />}
      {workspace && view === "reports" && <ReportsView workspace={workspace} />}
      {workspace && view === "budget" && <BudgetView workspace={workspace} accounts={accounts} />}
      {workspace && view === "reconcile" && <ReconcileView workspace={workspace} accounts={accounts} />}
      {workspace && view === "invoices" && <InvoicesBillsView workspace={workspace} accounts={accounts} />}
      {workspace && view === "settings" && (
        <SettingsView
          workspace={workspace}
          modules={modules}
          accounts={accounts}
          onWorkspaceChanged={loadWorkspaces}
          onModulesChanged={loadWorkspaceData}
        />
      )}
      {workspace && ["close", "integrations"].includes(view) && <Placeholder title={navLabels[view]} />}
    </main>
  </div>;
}
