import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { api } from "./api";
import type {
  Account,
  AgingReport,
  ArApSettings,
  BusinessDocument,
  BusinessDocumentType,
  Contact,
  ContactRole,
  Workspace
} from "./types";

function money(value: string, currency: string): string {
  return new Intl.NumberFormat(undefined, { style: "currency", currency }).format(Number(value || 0));
}

function DocumentActions({
  workspace,
  document,
  accounts,
  onChanged
}: {
  workspace: Workspace;
  document: BusinessDocument;
  accounts: Account[];
  onChanged: () => Promise<void>;
}) {
  const [amount, setAmount] = useState("");
  const [reference, setReference] = useState("");
  const [cashAccountId, setCashAccountId] = useState<number | "">("");
  const [error, setError] = useState("");

  async function run(action: () => Promise<unknown>) {
    setError("");
    try {
      await action();
      setAmount("");
      setReference("");
      await onChanged();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Document action failed.");
    }
  }

  const assetAccounts = accounts.filter((account) => account.is_active && account.type === "ASSET");

  return (
    <div className="document-actions">
      {document.status === "DRAFT" && (
        <button className="primary" onClick={() => void run(() => api.postDocument(workspace.id, document.id))}>
          Post
        </button>
      )}
      {(document.status === "OPEN" || document.status === "PARTIALLY_PAID") && (
        <div className="payment-form">
          <input
            aria-label="Payment amount"
            inputMode="decimal"
            value={amount}
            onChange={(event) => setAmount(event.target.value)}
            placeholder="Payment amount"
          />
          <input
            aria-label="Payment reference"
            value={reference}
            onChange={(event) => setReference(event.target.value)}
            placeholder="Reference"
          />
          <select
            aria-label="Payment cash account"
            value={cashAccountId}
            onChange={(event) => setCashAccountId(Number(event.target.value) || "")}
          >
            <option value="">Default cash account</option>
            {assetAccounts.map((account) => (
              <option key={account.id} value={account.id}>{account.code ? `${account.code} · ` : ""}{account.name}</option>
            ))}
          </select>
          <button
            className="primary"
            disabled={!amount || !reference}
            onClick={() => void run(() =>
              api.applyDocumentPayment(workspace.id, document.id, {
                date: new Date().toISOString().slice(0, 10),
                amount,
                source_reference: reference,
                cash_account_id: cashAccountId || null
              })
            )}
          >
            Apply payment
          </button>
        </div>
      )}
      {(document.status === "DRAFT" || document.status === "OPEN") && (
        <button
          onClick={() => void run(() =>
            api.voidDocument(workspace.id, document.id, { date: new Date().toISOString().slice(0, 10) })
          )}
        >
          Void
        </button>
      )}
      {error && <small className="error">{error}</small>}
    </div>
  );
}

export function InvoicesBillsView({
  workspace,
  accounts
}: {
  workspace: Workspace;
  accounts: Account[];
}) {
  const [settings, setSettings] = useState<ArApSettings | null>(null);
  const [contacts, setContacts] = useState<Contact[]>([]);
  const [documents, setDocuments] = useState<BusinessDocument[]>([]);
  const [invoiceAging, setInvoiceAging] = useState<AgingReport | null>(null);
  const [billAging, setBillAging] = useState<AgingReport | null>(null);
  const [contactName, setContactName] = useState("");
  const [contactRole, setContactRole] = useState<ContactRole>("BOTH");
  const [contactEmail, setContactEmail] = useState("");
  const [documentType, setDocumentType] = useState<BusinessDocumentType>("INVOICE");
  const [documentNumber, setDocumentNumber] = useState("");
  const [contactId, setContactId] = useState<number | "">("");
  const [issueDate, setIssueDate] = useState(new Date().toISOString().slice(0, 10));
  const [dueDate, setDueDate] = useState("");
  const [lineDescription, setLineDescription] = useState("");
  const [lineQuantity, setLineQuantity] = useState("1");
  const [lineUnitAmount, setLineUnitAmount] = useState("");
  const [lineAccountId, setLineAccountId] = useState<number | "">("");
  const [draftLines, setDraftLines] = useState<Array<{
    description: string;
    quantity: string;
    unit_amount: string;
    account_id: number;
  }>>([]);
  const [error, setError] = useState("");

  const allowedLineAccounts = useMemo(
    () => accounts.filter((account) =>
      account.is_active &&
      (documentType === "INVOICE"
        ? account.type === "REVENUE"
        : account.type === "EXPENSE" || account.type === "ASSET")
    ),
    [accounts, documentType]
  );

  const allowedContacts = useMemo(
    () => contacts.filter((contact) =>
      documentType === "INVOICE"
        ? contact.role === "CUSTOMER" || contact.role === "BOTH"
        : contact.role === "VENDOR" || contact.role === "BOTH"
    ),
    [contacts, documentType]
  );

  const load = useCallback(async () => {
    const [nextSettings, nextContacts, nextDocuments, nextInvoiceAging, nextBillAging] = await Promise.all([
      api.arApSettings(workspace.id),
      api.contacts(workspace.id),
      api.documents(workspace.id),
      api.aging(workspace.id, "INVOICE"),
      api.aging(workspace.id, "BILL")
    ]);
    setSettings(nextSettings);
    setContacts(nextContacts);
    setDocuments(nextDocuments);
    setInvoiceAging(nextInvoiceAging);
    setBillAging(nextBillAging);
  }, [workspace.id]);

  useEffect(() => {
    void load().catch((reason) => setError(reason instanceof Error ? reason.message : "Could not load invoices and bills."));
  }, [load]);

  async function createContact(event: FormEvent) {
    event.preventDefault();
    setError("");
    try {
      const created = await api.createContact(workspace.id, {
        name: contactName,
        role: contactRole,
        email: contactEmail || null
      });
      setContactName("");
      setContactEmail("");
      await load();
      setContactId(created.id);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not create contact.");
    }
  }

  function addLine() {
    if (!lineAccountId || !lineDescription || !lineUnitAmount) return;
    setDraftLines((current) => [...current, {
      description: lineDescription,
      quantity: lineQuantity,
      unit_amount: lineUnitAmount,
      account_id: lineAccountId
    }]);
    setLineDescription("");
    setLineUnitAmount("");
    setLineQuantity("1");
  }

  async function createDocument(event: FormEvent) {
    event.preventDefault();
    if (!contactId || draftLines.length === 0) return;
    setError("");
    try {
      await api.createDocument(workspace.id, {
        document_type: documentType,
        document_number: documentNumber,
        contact_id: contactId,
        issue_date: issueDate,
        due_date: dueDate || null,
        currency: workspace.base_currency,
        lines: draftLines
      });
      setDocumentNumber("");
      setDraftLines([]);
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not create document.");
    }
  }

  async function saveSettings(event: FormEvent) {
    event.preventDefault();
    const form = new FormData(event.currentTarget as HTMLFormElement);
    const id = (name: string) => {
      const value = Number(form.get(name));
      return value || null;
    };
    setError("");
    try {
      await api.updateArApSettings(workspace.id, {
        receivable_account_id: id("receivable"),
        payable_account_id: id("payable"),
        default_cash_account_id: id("cash")
      });
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save AR/AP settings.");
    }
  }

  return (
    <div className="stack">
      {error && <div className="error" role="alert">{error}</div>}
      <section className="metric-grid">
        <div className="metric"><span>Receivables due</span><strong>{invoiceAging ? money(invoiceAging.total_due, invoiceAging.currency) : "—"}</strong></div>
        <div className="metric"><span>Payables due</span><strong>{billAging ? money(billAging.total_due, billAging.currency) : "—"}</strong></div>
        <div className="metric"><span>Open documents</span><strong>{documents.filter((item) => ["OPEN", "PARTIALLY_PAID"].includes(item.status)).length}</strong></div>
        <div className="metric"><span>Contacts</span><strong>{contacts.length}</strong></div>
      </section>

      <section className="grid-two">
        <div className="panel">
          <h2>Customer / vendor</h2>
          <form className="stack" onSubmit={createContact}>
            <label>Name<input value={contactName} onChange={(event) => setContactName(event.target.value)} required /></label>
            <label>Role<select value={contactRole} onChange={(event) => setContactRole(event.target.value as ContactRole)}>
              <option value="CUSTOMER">Customer</option>
              <option value="VENDOR">Vendor</option>
              <option value="BOTH">Both</option>
            </select></label>
            <label>Email<input type="email" value={contactEmail} onChange={(event) => setContactEmail(event.target.value)} /></label>
            <button className="primary">Add contact</button>
          </form>
        </div>

        <div className="panel">
          <h2>Control accounts</h2>
          <p className="muted">Fresh Business/Organization workspaces are configured automatically. Change these only when your chart requires it.</p>
          <form className="stack" onSubmit={saveSettings}>
            <label>Accounts receivable<select key={`receivable-${settings?.receivable_account_id ?? "none"}`} name="receivable" defaultValue={settings?.receivable_account_id ?? ""}><option value="">Choose…</option>{accounts.filter((a) => a.is_active && a.type === "ASSET").map((a) => <option key={a.id} value={a.id}>{a.code ? `${a.code} · ` : ""}{a.name}</option>)}</select></label>
            <label>Accounts payable<select key={`payable-${settings?.payable_account_id ?? "none"}`} name="payable" defaultValue={settings?.payable_account_id ?? ""}><option value="">Choose…</option>{accounts.filter((a) => a.is_active && a.type === "LIABILITY").map((a) => <option key={a.id} value={a.id}>{a.code ? `${a.code} · ` : ""}{a.name}</option>)}</select></label>
            <label>Default cash<select key={`cash-${settings?.default_cash_account_id ?? "none"}`} name="cash" defaultValue={settings?.default_cash_account_id ?? ""}><option value="">Choose…</option>{accounts.filter((a) => a.type === "ASSET").map((a) => <option key={a.id} value={a.id}>{a.code ? `${a.code} · ` : ""}{a.name}</option>)}</select></label>
            <button className="primary">Save control accounts</button>
          </form>
        </div>
      </section>

      <section className="panel">
        <h2>New invoice / bill</h2>
        <form className="form-grid" onSubmit={createDocument}>
          <label>Type<select value={documentType} onChange={(event) => { setDocumentType(event.target.value as BusinessDocumentType); setDraftLines([]); setContactId(""); }}>
            <option value="INVOICE">Invoice</option><option value="BILL">Bill</option>
          </select></label>
          <label>Number<input value={documentNumber} onChange={(event) => setDocumentNumber(event.target.value)} required /></label>
          <label>Contact<select value={contactId} onChange={(event) => setContactId(Number(event.target.value) || "")} required><option value="">Choose…</option>{allowedContacts.map((contact) => <option key={contact.id} value={contact.id}>{contact.name}</option>)}</select></label>
          <label>Issue date<input type="date" value={issueDate} onChange={(event) => setIssueDate(event.target.value)} /></label>
          <label>Due date<input type="date" value={dueDate} onChange={(event) => setDueDate(event.target.value)} /></label>
          <div className="span-all document-lines-builder">
            <h3>Lines</h3>
            <div className="form-grid">
              <label>Description<input value={lineDescription} onChange={(event) => setLineDescription(event.target.value)} /></label>
              <label>Account<select value={lineAccountId} onChange={(event) => setLineAccountId(Number(event.target.value) || "")}><option value="">Choose…</option>{allowedLineAccounts.map((account) => <option key={account.id} value={account.id}>{account.code ? `${account.code} · ` : ""}{account.name}</option>)}</select></label>
              <label>Quantity<input inputMode="decimal" value={lineQuantity} onChange={(event) => setLineQuantity(event.target.value)} /></label>
              <label>Unit amount<input inputMode="decimal" value={lineUnitAmount} onChange={(event) => setLineUnitAmount(event.target.value)} /></label>
              <div className="span-all"><button type="button" onClick={() => addLine()}>Add line</button></div>
            </div>
            {draftLines.map((line, index) => <div className="report-line" key={index}><span>{line.description} × {line.quantity}</span><span>{line.unit_amount}<button type="button" onClick={() => setDraftLines(draftLines.filter((_, itemIndex) => itemIndex !== index))}>Remove</button></span></div>)}
          </div>
          <div className="span-all"><button className="primary" disabled={draftLines.length === 0}>Create draft</button></div>
        </form>
      </section>

      <section className="panel">
        <h2>Documents</h2>
        <div className="document-list">
          {documents.map((document) => (
            <article className="document-card" key={document.id}>
              <div className="document-summary">
                <div><span className="pill">{document.document_type}</span><strong>{document.document_number}</strong><span>{document.contact_name}</span></div>
                <div><strong>{money(document.balance_due, document.currency)}</strong><small>{document.status} · total {money(document.subtotal, document.currency)}</small></div>
              </div>
              <div className="muted small">{document.issue_date}{document.due_date ? ` · due ${document.due_date}` : ""}</div>
              {document.lines.map((line) => <div className="report-line" key={line.id}><span>{line.description}</span><span>{money(line.line_total, document.currency)}</span></div>)}
              <DocumentActions workspace={workspace} document={document} accounts={accounts} onChanged={load} />
            </article>
          ))}
          {documents.length === 0 && <p className="empty">No invoices or bills yet.</p>}
        </div>
      </section>

      <section className="grid-two">
        {[invoiceAging, billAging].map((aging) => aging && (
          <div className="panel" key={aging.document_type}>
            <h2>{aging.document_type === "INVOICE" ? "Receivables" : "Payables"} aging</h2>
            <div className="report-line"><span>Current</span><strong>{money(aging.current, aging.currency)}</strong></div>
            <div className="report-line"><span>1–30 days</span><strong>{money(aging.days_1_30, aging.currency)}</strong></div>
            <div className="report-line"><span>31–60 days</span><strong>{money(aging.days_31_60, aging.currency)}</strong></div>
            <div className="report-line"><span>61–90 days</span><strong>{money(aging.days_61_90, aging.currency)}</strong></div>
            <div className="report-line"><span>91+ days</span><strong>{money(aging.days_91_plus, aging.currency)}</strong></div>
          </div>
        ))}
      </section>
    </div>
  );
}
