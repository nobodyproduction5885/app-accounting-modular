import type {
  Account,
  BalanceSheet,
  Budget,
  BudgetDetail,
  BudgetReport,
  AgingReport,
  ArApSettings,
  BusinessDocument,
  Contact,
  CashActivity,
  CategorizationRule,
  CategorizationSuggestion,
  FinancialAccount,
  IncomeStatement,
  Reconciliation,
  StatementImport,
  Transaction,
  TransactionImportPreview,
  TrialBalance,
  Workspace,
  WorkspaceModule
} from "./types";

const ACCESS_KEY = "modacct.access";
const REFRESH_KEY = "modacct.refresh";

export function getAccessToken(): string | null {
  return sessionStorage.getItem(ACCESS_KEY);
}

export function clearSession(): void {
  sessionStorage.removeItem(ACCESS_KEY);
  sessionStorage.removeItem(REFRESH_KEY);
}

async function download(path: string, filename: string): Promise<void> {
  const token = getAccessToken();
  if (!token) throw new Error("Sign in is required.");
  const response = await fetch(path, { headers: { Authorization: `Bearer ${token}` } });
  if (!response.ok) throw new Error(`${response.status} ${response.statusText}`);
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

async function request<T>(path: string, init: RequestInit = {}, authenticated = true): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (authenticated) {
    const token = getAccessToken();
    if (!token) throw new Error("Sign in is required.");
    headers.set("Authorization", `Bearer ${token}`);
  }

  const response = await fetch(path, { ...init, headers });
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`;
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body.detail === "string") detail = body.detail;
      else if (body.detail) detail = JSON.stringify(body.detail);
    } catch {
      // Preserve the HTTP status when the response is not JSON.
    }
    throw new Error(detail);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export async function login(email: string, password: string): Promise<void> {
  const body = new URLSearchParams({ username: email, password });
  const response = await fetch("/auth/token", {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body
  });
  if (!response.ok) throw new Error("Email or password was not accepted.");
  const payload = (await response.json()) as { access_token: string; refresh_token: string };
  sessionStorage.setItem(ACCESS_KEY, payload.access_token);
  sessionStorage.setItem(REFRESH_KEY, payload.refresh_token);
}

export async function bootstrap(payload: {
  email: string;
  password: string;
  name?: string;
  workspace: {
    name: string;
    profile: string;
    base_currency: string;
    fiscal_year_start_month: number;
    timezone: string;
    locale: string;
    create_starter_accounts: boolean;
  };
}): Promise<void> {
  await request("/api/v1/bootstrap", { method: "POST", body: JSON.stringify(payload) }, false);
}

export const api = {
  workspaces: () => request<Workspace[]>("/api/v1/workspaces"),
  createWorkspace: (payload: object) =>
    request<Workspace>("/api/v1/workspaces", { method: "POST", body: JSON.stringify(payload) }),
  updateWorkspace: (workspaceId: number, payload: object) =>
    request<Workspace>(`/api/v1/workspaces/${workspaceId}`, { method: "PATCH", body: JSON.stringify(payload) }),
  modules: (workspaceId: number) => request<WorkspaceModule[]>(`/api/v1/workspaces/${workspaceId}/modules`),
  updateModule: (workspaceId: number, module: string, enabled: boolean) =>
    request<WorkspaceModule[]>(`/api/v1/workspaces/${workspaceId}/modules`, {
      method: "PATCH",
      body: JSON.stringify({ module, enabled })
    }),

  accounts: (workspaceId: number, includeInactive = false) =>
    request<Account[]>(
      `/api/v1/workspaces/${workspaceId}/accounts?include_inactive=${includeInactive ? "true" : "false"}`
    ),
  createAccount: (workspaceId: number, payload: object) =>
    request<Account>(`/api/v1/workspaces/${workspaceId}/accounts`, {
      method: "POST",
      body: JSON.stringify(payload)
    }),
  updateAccount: (workspaceId: number, accountId: number, payload: object) =>
    request<Account>(`/api/v1/workspaces/${workspaceId}/accounts/${accountId}`, {
      method: "PATCH",
      body: JSON.stringify(payload)
    }),

  categorizationRules: (workspaceId: number, includeInactive = false) =>
    request<CategorizationRule[]>(
      `/api/v1/workspaces/${workspaceId}/categorization-rules?include_inactive=${includeInactive ? "true" : "false"}`
    ),
  createCategorizationRule: (workspaceId: number, payload: object) =>
    request<CategorizationRule>(`/api/v1/workspaces/${workspaceId}/categorization-rules`, {
      method: "POST",
      body: JSON.stringify(payload)
    }),
  updateCategorizationRule: (workspaceId: number, ruleId: number, payload: object) =>
    request<CategorizationRule>(
      `/api/v1/workspaces/${workspaceId}/categorization-rules/${ruleId}`,
      { method: "PATCH", body: JSON.stringify(payload) }
    ),
  suggestCategorization: (workspaceId: number, description: string, kind: "EXPENSE" | "INCOME") =>
    request<CategorizationSuggestion>(
      `/api/v1/workspaces/${workspaceId}/categorization-rules/suggest?description=${encodeURIComponent(description)}&kind=${kind}`
    ),

  transactions: (workspaceId: number) =>
    request<Transaction[]>(`/api/v1/workspaces/${workspaceId}/transactions?limit=100`),
  createTransaction: (workspaceId: number, payload: object) =>
    request<Transaction>(`/api/v1/workspaces/${workspaceId}/transactions`, {
      method: "POST",
      body: JSON.stringify(payload)
    }),
  previewTransactionImport: (workspaceId: number, csvText: string) =>
    request<TransactionImportPreview>(`/api/v1/workspaces/${workspaceId}/imports/transactions/preview`, {
      method: "POST",
      body: JSON.stringify({ csv_text: csvText })
    }),
  commitTransactionImport: (workspaceId: number, preview: TransactionImportPreview) =>
    request<Transaction[]>(`/api/v1/workspaces/${workspaceId}/imports/transactions/commit`, {
      method: "POST",
      body: JSON.stringify({ rows: preview.rows, source: "react-csv-import" })
    }),

  incomeStatement: (workspaceId: number) =>
    request<IncomeStatement>(`/api/v1/workspaces/${workspaceId}/reports/income-statement`),
  balanceSheet: (workspaceId: number) =>
    request<BalanceSheet>(`/api/v1/workspaces/${workspaceId}/reports/balance-sheet`),
  trialBalance: (workspaceId: number) =>
    request<TrialBalance>(`/api/v1/workspaces/${workspaceId}/reports/trial-balance`),
  cashActivity: (workspaceId: number) =>
    request<CashActivity>(`/api/v1/workspaces/${workspaceId}/reports/cash-activity`),
  downloadReport: (
    workspaceId: number,
    kind: "income-statement" | "balance-sheet" | "trial-balance" | "general-ledger" | "cash-activity"
  ) => download(
    `/api/v1/workspaces/${workspaceId}/reports/${kind}.csv`,
    `${kind}.csv`
  ),

  arApSettings: (workspaceId: number) =>
    request<ArApSettings | null>(`/api/v1/workspaces/${workspaceId}/ar-ap/settings`),
  updateArApSettings: (workspaceId: number, payload: object) =>
    request<ArApSettings>(`/api/v1/workspaces/${workspaceId}/ar-ap/settings`, {
      method: "PUT",
      body: JSON.stringify(payload)
    }),
  contacts: (workspaceId: number) =>
    request<Contact[]>(`/api/v1/workspaces/${workspaceId}/contacts`),
  createContact: (workspaceId: number, payload: object) =>
    request<Contact>(`/api/v1/workspaces/${workspaceId}/contacts`, {
      method: "POST",
      body: JSON.stringify(payload)
    }),
  documents: (workspaceId: number, documentType?: string) =>
    request<BusinessDocument[]>(
      `/api/v1/workspaces/${workspaceId}/documents${documentType ? `?document_type=${documentType}` : ""}`
    ),
  createDocument: (workspaceId: number, payload: object) =>
    request<BusinessDocument>(`/api/v1/workspaces/${workspaceId}/documents`, {
      method: "POST",
      body: JSON.stringify(payload)
    }),
  postDocument: (workspaceId: number, documentId: number) =>
    request<BusinessDocument>(`/api/v1/workspaces/${workspaceId}/documents/${documentId}/post`, {
      method: "POST"
    }),
  applyDocumentPayment: (workspaceId: number, documentId: number, payload: object) =>
    request<BusinessDocument["payments"][number]>(
      `/api/v1/workspaces/${workspaceId}/documents/${documentId}/payments`,
      { method: "POST", body: JSON.stringify(payload) }
    ),
  voidDocument: (workspaceId: number, documentId: number, payload: object) =>
    request<BusinessDocument>(`/api/v1/workspaces/${workspaceId}/documents/${documentId}/void`, {
      method: "POST",
      body: JSON.stringify(payload)
    }),
  aging: (workspaceId: number, documentType: "INVOICE" | "BILL") =>
    request<AgingReport>(
      `/api/v1/workspaces/${workspaceId}/aging?document_type=${documentType}`
    ),

  budgets: (workspaceId: number) =>
    request<Budget[]>(`/api/v1/workspaces/${workspaceId}/budgets`),
  createBudget: (workspaceId: number, payload: object) =>
    request<BudgetDetail>(`/api/v1/workspaces/${workspaceId}/budgets`, {
      method: "POST",
      body: JSON.stringify(payload)
    }),
  budget: (workspaceId: number, budgetId: number) =>
    request<BudgetDetail>(`/api/v1/workspaces/${workspaceId}/budgets/${budgetId}`),
  replaceBudgetLines: (workspaceId: number, budgetId: number, payload: object[]) =>
    request<BudgetDetail>(`/api/v1/workspaces/${workspaceId}/budgets/${budgetId}/lines`, {
      method: "PUT",
      body: JSON.stringify(payload)
    }),
  budgetReport: (workspaceId: number, budgetId: number, refresh = false) =>
    request<BudgetReport>(
      `/api/v1/workspaces/${workspaceId}/budgets/${budgetId}/report?refresh=${refresh ? "true" : "false"}`
    ),

  financialAccounts: (workspaceId: number) =>
    request<FinancialAccount[]>(`/api/v1/workspaces/${workspaceId}/financial-accounts`),
  createFinancialAccount: (workspaceId: number, payload: object) =>
    request<FinancialAccount>(`/api/v1/workspaces/${workspaceId}/financial-accounts`, {
      method: "POST",
      body: JSON.stringify(payload)
    }),
  statements: (workspaceId: number, financialAccountId: number) =>
    request<StatementImport[]>(
      `/api/v1/workspaces/${workspaceId}/financial-accounts/${financialAccountId}/statements`
    ),
  importStatement: (workspaceId: number, financialAccountId: number, payload: object) =>
    request<StatementImport>(
      `/api/v1/workspaces/${workspaceId}/financial-accounts/${financialAccountId}/statements`,
      { method: "POST", body: JSON.stringify(payload) }
    ),
  resolveStatementLine: (
    workspaceId: number,
    financialAccountId: number,
    lineId: number,
    payload: object
  ) =>
    request<StatementImport["lines"][number]>(
      `/api/v1/workspaces/${workspaceId}/financial-accounts/${financialAccountId}/lines/${lineId}/resolve`,
      { method: "POST", body: JSON.stringify(payload) }
    ),
  reconcileStatement: (workspaceId: number, financialAccountId: number, statementId: number) =>
    request<Reconciliation>(
      `/api/v1/workspaces/${workspaceId}/financial-accounts/${financialAccountId}/statements/${statementId}/reconcile`,
      { method: "POST" }
    )
};
