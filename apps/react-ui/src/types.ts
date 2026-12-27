export type WorkspaceProfile = "PERSONAL" | "BUSINESS" | "ORGANIZATION";
export type AccountType = "ASSET" | "LIABILITY" | "EQUITY" | "REVENUE" | "EXPENSE";

export interface Workspace {
  id: number;
  name: string;
  profile: WorkspaceProfile;
  base_currency: string;
  fiscal_year_start_month: number;
  timezone: string;
  locale: string;
}

export interface WorkspaceModule {
  module: string;
  enabled: boolean;
  source: "profile" | "override";
  dependencies: string[];
}

export interface Account {
  id: number;
  name: string;
  type: AccountType;
  code: string | null;
  currency: string;
  is_active: boolean;
}

export interface Posting {
  account_id: number;
  account_code: string | null;
  account_name: string;
  debit: string;
  credit: string;
  currency: string;
}

export interface Transaction {
  id: number;
  date: string;
  description: string;
  source_reference: string | null;
  postings: Posting[];
}

export interface StatementLine {
  account_id: number;
  account_code: string | null;
  account_name: string;
  account_type: AccountType;
  amount: string;
}

export interface IncomeStatement {
  statement: "income_statement";
  start_date: string | null;
  end_date: string | null;
  currency: string;
  revenue: StatementLine[];
  expenses: StatementLine[];
  total_revenue: string;
  total_expenses: string;
  net_income: string;
}

export interface BalanceSheet {
  statement: "balance_sheet";
  as_of: string | null;
  currency: string;
  assets: StatementLine[];
  liabilities: StatementLine[];
  equity: StatementLine[];
  total_assets: string;
  total_liabilities: string;
  total_equity: string;
  current_earnings: string;
  equation_difference: string;
}

export interface FinancialAccount {
  id: number;
  name: string;
  type: "BANK" | "CREDIT_CARD" | "CASH" | "LOAN" | "OTHER";
  ledger_account_id: number;
  currency: string;
  institution_name: string | null;
  last_four: string | null;
  is_active: boolean;
}


export interface StatementImportLine {
  id: number;
  date: string;
  description: string;
  amount: string;
  external_ref: string | null;
  status: "UNMATCHED" | "MATCHED" | "CREATED" | "IGNORED";
  matched_transaction_id: number | null;
}

export interface StatementImport {
  id: number;
  financial_account_id: number;
  source_reference: string | null;
  fingerprint: string;
  statement_start: string | null;
  statement_end: string;
  ending_balance: string;
  status: "OPEN" | "RECONCILED";
  lines: StatementImportLine[];
}

export interface Reconciliation {
  id: number;
  financial_account_id: number;
  statement_import_id: number;
  statement_ending_balance: string;
  ledger_ending_balance: string;
  difference: string;
  status: "DRAFT" | "COMPLETE";
}

export interface TrialBalanceLine {
  account_id: number;
  account_code: string | null;
  account_name: string;
  account_type: AccountType;
  currency: string;
  debit: string;
  credit: string;
  balance: string;
}

export interface TrialBalance {
  rows: TrialBalanceLine[];
  total_debit: string;
  total_credit: string;
}

export interface CashActivity {
  currency: string;
  current_cash: string;
  activity: Array<{ period: string; net_change: string }>;
}


export interface TransactionImportRow {
  row_number: number;
  date: string;
  description: string;
  account_code: string;
  account_name: string | null;
  account_type: AccountType | null;
  currency: string | null;
  debit: string;
  credit: string;
  source_reference: string | null;
}

export interface TransactionImportPreview {
  rows: TransactionImportRow[];
  transaction_count: number;
  account_codes: string[];
  errors: string[];
}


export interface Budget {
  id: number;
  name: string;
  start_date: string;
  end_date: string;
  currency: string;
}

export interface BudgetLine {
  id: number;
  account_id: number;
  account_code: string | null;
  account_name: string;
  period_start: string;
  amount: string;
}

export interface BudgetDetail extends Budget {
  lines: BudgetLine[];
}

export interface BudgetReport {
  budget_id: number;
  currency: string;
  total_budget: string;
  total_actual: string;
  total_variance: string;
  lines: Array<{
    account_id: number;
    account_code: string | null;
    account_name: string;
    period_start: string;
    budget_amount: string;
    actual_amount: string;
    variance: string;
  }>;
}


export type ContactRole = "CUSTOMER" | "VENDOR" | "BOTH";
export type BusinessDocumentType = "INVOICE" | "BILL";
export type BusinessDocumentStatus = "DRAFT" | "OPEN" | "PARTIALLY_PAID" | "PAID" | "VOID";

export interface ArApSettings {
  organization_id: number;
  receivable_account_id: number | null;
  payable_account_id: number | null;
  default_cash_account_id: number | null;
}

export interface Contact {
  id: number;
  name: string;
  role: ContactRole;
  email: string | null;
  is_active: boolean;
}

export interface BusinessDocumentLine {
  id: number;
  description: string;
  quantity: string;
  unit_amount: string;
  account_id: number;
  line_total: string;
}

export interface BusinessDocumentPayment {
  id: number;
  transaction_id: number;
  amount: string;
  source_reference: string;
  applied_at: string;
}

export interface BusinessDocument {
  id: number;
  document_type: BusinessDocumentType;
  document_number: string;
  contact_id: number;
  contact_name: string;
  issue_date: string;
  due_date: string | null;
  currency: string;
  status: BusinessDocumentStatus;
  subtotal: string;
  balance_due: string;
  posted_transaction_id: number | null;
  lines: BusinessDocumentLine[];
  payments: BusinessDocumentPayment[];
}

export interface AgingReport {
  document_type: BusinessDocumentType;
  as_of: string;
  currency: string;
  total_due: string;
  current: string;
  days_1_30: string;
  days_31_60: string;
  days_61_90: string;
  days_91_plus: string;
  items: Array<{
    document_id: number;
    document_number: string;
    contact_id: number;
    contact_name: string;
    due_date: string | null;
    balance_due: string;
    days_overdue: number;
    bucket: string;
  }>;
}


export interface CategorizationRule {
  id: number;
  name: string;
  kind: "EXPENSE" | "INCOME";
  contains_text: string;
  account_id: number;
  priority: number;
  is_active: boolean;
}

export interface CategorizationSuggestion {
  matched: boolean;
  rule: CategorizationRule | null;
}
