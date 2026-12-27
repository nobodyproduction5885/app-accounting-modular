import { FormEvent, useEffect, useState } from "react";
import { api } from "./api";
import type { Account, CategorizationRule, Workspace, WorkspaceModule, WorkspaceProfile } from "./types";

const labels: Record<string, string> = {
  CORE: "Core accounting",
  BOOKKEEPING: "Bookkeeping",
  REPORTING: "Reports",
  BUDGETING: "Budgeting",
  RECONCILIATION: "Reconciliation",
  AR_AP: "Invoices & bills",
  CLOSE: "Period close & approvals",
  ANALYTICS: "Forecasting & analytics",
  INTEGRATIONS: "Integrations & providers",
  ADMINISTRATION: "Advanced administration"
};

export function SettingsView({
  workspace,
  modules,
  onWorkspaceChanged,
  onModulesChanged,
  accounts
}: {
  workspace: Workspace;
  modules: WorkspaceModule[];
  accounts: Account[];
  onWorkspaceChanged: () => Promise<void>;
  onModulesChanged: () => Promise<void>;
}) {
  const [name, setName] = useState(workspace.name);
  const [profile, setProfile] = useState<WorkspaceProfile>(workspace.profile);
  const [currency, setCurrency] = useState(workspace.base_currency);
  const [fiscalMonth, setFiscalMonth] = useState(workspace.fiscal_year_start_month);
  const [timezone, setTimezone] = useState(workspace.timezone);
  const [locale, setLocale] = useState(workspace.locale);
  const [rules, setRules] = useState<CategorizationRule[]>([]);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    void api.categorizationRules(workspace.id, true).then(setRules).catch(() => setRules([]));
  }, [workspace.id]);

  async function save(event: FormEvent) {
    event.preventDefault();
    setError("");
    setMessage("");
    try {
      await api.updateWorkspace(workspace.id, {
        name,
        profile,
        base_currency: currency,
        fiscal_year_start_month: fiscalMonth,
        timezone,
        locale
      });
      setMessage("Workspace settings saved.");
      await Promise.all([onWorkspaceChanged(), onModulesChanged()]);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save workspace settings.");
    }
  }

  async function toggle(item: WorkspaceModule) {
    setError("");
    setMessage("");
    try {
      await api.updateModule(workspace.id, item.module, !item.enabled);
      await onModulesChanged();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not update module.");
    }
  }

  return (
    <div className="grid-two">
      <section className="panel">
        <h2>Workspace</h2>
        <form className="stack" onSubmit={save}>
          <label>Name<input value={name} onChange={(event) => setName(event.target.value)} /></label>
          <label>
            Profile
            <select value={profile} onChange={(event) => setProfile(event.target.value as WorkspaceProfile)}>
              <option value="PERSONAL">Personal</option>
              <option value="BUSINESS">Business</option>
              <option value="ORGANIZATION">Organization</option>
            </select>
          </label>
          <label>
            Base currency
            <input value={currency} maxLength={3} onChange={(event) => setCurrency(event.target.value.toUpperCase())} />
          </label>
          <label>
            Fiscal year starts
            <select value={fiscalMonth} onChange={(event) => setFiscalMonth(Number(event.target.value))}>
              {Array.from({ length: 12 }, (_, index) => index + 1).map((month) => (
                <option key={month} value={month}>Month {month}</option>
              ))}
            </select>
          </label>
          <label>Timezone<input value={timezone} onChange={(event) => setTimezone(event.target.value)} /></label>
          <label>Locale<input value={locale} onChange={(event) => setLocale(event.target.value)} /></label>
          {error && <div className="error">{error}</div>}
          {message && <div className="success-box">{message}</div>}
          <button className="primary">Save workspace</button>
        </form>
      </section>

      <section className="panel">
        <h2>Modules</h2>
        <p className="muted">Profiles provide defaults. Explicit switches override those defaults when dependencies allow it.</p>
        <div className="module-list">
          {modules.map((item) => (
            <div className="module-row" key={item.module}>
              <div>
                <strong>{labels[item.module] ?? item.module}</strong>
                <small>
                  {item.source === "profile" ? "Profile default" : "Explicit override"}
                  {item.dependencies.length ? ` · needs ${item.dependencies.join(", ")}` : ""}
                </small>
              </div>
              <button
                type="button"
                disabled={item.module === "CORE"}
                className={item.enabled ? "toggle enabled" : "toggle"}
                onClick={() => void toggle(item)}
                aria-pressed={item.enabled}
              >
                {item.enabled ? "On" : "Off"}
              </button>
            </div>
          ))}
        </div>
      </section>

      <section className="panel span-two">
        <h2>Categorization rules</h2>
        <p className="muted">
          Rules only suggest a category while you enter a transaction. They never post money automatically.
        </p>
        {rules.length === 0 ? (
          <p className="empty">No saved rules yet. Use “Remember this category” while entering income or expenses.</p>
        ) : (
          <div className="module-list">
            {rules.map((rule) => {
              const account = accounts.find((item) => item.id === rule.account_id);
              return (
                <div className="module-row" key={rule.id}>
                  <div>
                    <strong>{rule.name}</strong>
                    <small>
                      {rule.kind.toLowerCase()} · contains “{rule.contains_text}” · {account?.name ?? `account #${rule.account_id}`} · priority {rule.priority}
                    </small>
                  </div>
                  <button
                    type="button"
                    className={rule.is_active ? "toggle enabled" : "toggle"}
                    aria-pressed={rule.is_active}
                    onClick={() => void api.updateCategorizationRule(workspace.id, rule.id, { is_active: !rule.is_active })
                      .then((updated) => setRules((current) => current.map((item) => item.id === updated.id ? updated : item)))
                      .catch((reason) => setError(reason instanceof Error ? reason.message : "Could not update rule."))}
                  >
                    {rule.is_active ? "On" : "Off"}
                  </button>
                </div>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
