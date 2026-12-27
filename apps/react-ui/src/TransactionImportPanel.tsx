import { useState } from "react";
import { api } from "./api";
import type { TransactionImportPreview, Workspace } from "./types";

const template = `date,description,account_code,account_name,account_type,currency,debit,credit,source_reference
2026-09-01,Example deposit,1000,Cash,ASSET,USD,100.00,0,example-1
2026-09-01,Example deposit,4000,Income,REVENUE,USD,0,100.00,example-1
`;

export function TransactionImportPanel({
  workspace,
  onCommitted
}: {
  workspace: Workspace;
  onCommitted: () => Promise<void>;
}) {
  const [csvText, setCsvText] = useState(template);
  const [preview, setPreview] = useState<TransactionImportPreview | null>(null);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  async function previewImport() {
    setError("");
    setMessage("");
    setBusy(true);
    try {
      setPreview(await api.previewTransactionImport(workspace.id, csvText));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not preview import.");
    } finally {
      setBusy(false);
    }
  }

  async function commitImport() {
    if (!preview || preview.errors.length) return;
    setError("");
    setMessage("");
    setBusy(true);
    try {
      const transactions = await api.commitTransactionImport(workspace.id, preview);
      setMessage(`Imported ${transactions.length} transaction(s).`);
      setPreview(null);
      await onCommitted();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not commit import.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel">
      <div className="section-heading">
        <div><p className="eyebrow">Batch entry</p><h2>Import transactions</h2></div>
      </div>
      <p className="muted">
        One CSV row represents one journal line. Rows with the same date, description, and source reference
        form one balanced transaction. Existing account codes may omit account name/type.
      </p>
      <label>
        CSV preview
        <textarea rows={9} value={csvText} onChange={(event) => setCsvText(event.target.value)} spellCheck={false} />
      </label>
      <div className="button-row">
        <button type="button" onClick={() => void previewImport()} disabled={busy}>Preview</button>
        <button
          type="button"
          className="primary"
          onClick={() => void commitImport()}
          disabled={busy || !preview || preview.errors.length > 0}
        >
          Commit import
        </button>
      </div>
      {error && <div className="error" role="alert">{error}</div>}
      {message && <div className="success-box">{message}</div>}
      {preview && (
        <div className="import-preview">
          <div className="metric-grid compact">
            <div className="metric"><span>Transactions</span><strong>{preview.transaction_count}</strong></div>
            <div className="metric"><span>Rows</span><strong>{preview.rows.length}</strong></div>
            <div className="metric"><span>Account codes</span><strong>{preview.account_codes.length}</strong></div>
          </div>
          {preview.errors.length > 0 ? (
            <div className="error">{preview.errors.map((item) => <div key={item}>{item}</div>)}</div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead><tr><th>Row</th><th>Date</th><th>Description</th><th>Account</th><th>Debit</th><th>Credit</th></tr></thead>
                <tbody>{preview.rows.slice(0, 100).map((row) => (
                  <tr key={row.row_number}>
                    <td>{row.row_number}</td><td>{row.date}</td><td>{row.description}</td>
                    <td>{row.account_code}</td><td>{row.debit}</td><td>{row.credit}</td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
