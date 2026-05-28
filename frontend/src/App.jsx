import { useState, useEffect, useCallback } from "react";

const API = import.meta.env.VITE_API_URL || "http://localhost:8000/api";

// ── API helpers ──────────────────────────────────────────────────────────────
function getToken() { return localStorage.getItem("token"); }

async function apiFetch(path, opts = {}) {
  const token = getToken();
  const res = await fetch(`${API}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Token ${token}` } : {}),
      ...opts.headers,
    },
    ...opts,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ error: res.statusText }));
    throw new Error(err.error || err.detail || "Request failed");
  }
  return res.json();
}

async function apiUpload(path, formData) {
  const token = getToken();
  const res = await fetch(`${API}${path}`, {
    method: "POST",
    headers: token ? { Authorization: `Token ${token}` } : {},
    body: formData,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ error: res.statusText }));
    throw new Error(err.error || "Upload failed");
  }
  return res.json();
}

// ── Status config ────────────────────────────────────────────────────────────
const STATUS_CONFIG = {
  PENDING:  { label: "Pending",  color: "#b45309", bg: "#fef3c7" },
  FLAGGED:  { label: "Flagged",  color: "#b91c1c", bg: "#fee2e2" },
  APPROVED: { label: "Approved", color: "#065f46", bg: "#d1fae5" },
  LOCKED:   { label: "Locked",   color: "#1e3a5f", bg: "#dbeafe" },
};

const SCOPE_COLORS = { "1": "#7c3aed", "2": "#0e7490", "3": "#b45309" };

// ── Components ───────────────────────────────────────────────────────────────
function Badge({ status }) {
  const cfg = STATUS_CONFIG[status] || { label: status, color: "#666", bg: "#eee" };
  return (
    <span style={{
      background: cfg.bg, color: cfg.color, border: `1px solid ${cfg.color}33`,
      borderRadius: 6, padding: "2px 10px", fontSize: 12, fontWeight: 600,
    }}>{cfg.label}</span>
  );
}

function ScopeBadge({ scope }) {
  return (
    <span style={{
      background: SCOPE_COLORS[scope] + "20", color: SCOPE_COLORS[scope],
      border: `1px solid ${SCOPE_COLORS[scope]}44`,
      borderRadius: 6, padding: "2px 8px", fontSize: 12, fontWeight: 700,
    }}>Scope {scope}</span>
  );
}

function Card({ children, style }) {
  return (
    <div style={{
      background: "#fff", border: "1px solid #e5e7eb", borderRadius: 12,
      padding: 24, ...style
    }}>{children}</div>
  );
}

function StatCard({ label, value, sub, color }) {
  return (
    <div style={{
      background: "#fff", border: "1px solid #e5e7eb", borderRadius: 12,
      padding: "20px 24px", flex: 1, minWidth: 140,
    }}>
      <div style={{ fontSize: 13, color: "#6b7280", marginBottom: 4 }}>{label}</div>
      <div style={{ fontSize: 28, fontWeight: 700, color: color || "#111" }}>{value}</div>
      {sub && <div style={{ fontSize: 12, color: "#9ca3af", marginTop: 2 }}>{sub}</div>}
    </div>
  );
}

function Button({ children, onClick, variant = "primary", disabled, style, small }) {
  const base = {
    border: "none", borderRadius: 8, cursor: disabled ? "not-allowed" : "pointer",
    fontWeight: 600, padding: small ? "6px 14px" : "10px 20px",
    fontSize: small ? 13 : 14, opacity: disabled ? 0.5 : 1,
    transition: "opacity .15s", ...style,
  };
  const variants = {
    primary:  { background: "#2563eb", color: "#fff" },
    success:  { background: "#059669", color: "#fff" },
    danger:   { background: "#dc2626", color: "#fff" },
    ghost:    { background: "#f3f4f6", color: "#374151" },
    outline:  { background: "#fff", color: "#2563eb", border: "1px solid #2563eb" },
  };
  return <button style={{ ...base, ...variants[variant] }} onClick={onClick} disabled={disabled}>{children}</button>;
}

function Spinner() {
  return (
    <div style={{ display: "flex", justifyContent: "center", padding: 40 }}>
      <div style={{
        width: 32, height: 32, border: "3px solid #e5e7eb",
        borderTopColor: "#2563eb", borderRadius: "50%",
        animation: "spin 0.7s linear infinite",
      }} />
    </div>
  );
}

function Modal({ title, children, onClose }) {
  return (
    <div style={{
      position: "fixed", inset: 0, background: "rgba(0,0,0,0.45)",
      display: "flex", alignItems: "center", justifyContent: "center", zIndex: 1000,
    }} onClick={onClose}>
      <div style={{
        background: "#fff", borderRadius: 16, padding: 32, maxWidth: 600, width: "90%",
        maxHeight: "80vh", overflow: "auto",
      }} onClick={e => e.stopPropagation()}>
        <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 20, alignItems: "center" }}>
          <h2 style={{ margin: 0, fontSize: 18, fontWeight: 700 }}>{title}</h2>
          <button onClick={onClose} style={{ border: "none", background: "none", fontSize: 20, cursor: "pointer", color: "#6b7280" }}>×</button>
        </div>
        {children}
      </div>
    </div>
  );
}

// ── Login ────────────────────────────────────────────────────────────────────
function Login({ onLogin }) {
  const [form, setForm] = useState({ username: "analyst", password: "demo1234" });
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e) {
    e.preventDefault();
    setLoading(true); setError("");
    try {
      const data = await apiFetch("/auth/login/", {
        method: "POST", body: JSON.stringify(form),
      });
      localStorage.setItem("token", data.token);
      onLogin(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div style={{
      minHeight: "100vh", display: "flex", alignItems: "center", justifyContent: "center",
      background: "linear-gradient(135deg, #f0f9ff 0%, #e0f2fe 100%)",
    }}>
      <div style={{ width: 380 }}>
        <div style={{ textAlign: "center", marginBottom: 32 }}>
          <div style={{ fontSize: 36, marginBottom: 8 }}>🌿</div>
          <h1 style={{ margin: 0, fontSize: 26, fontWeight: 800, color: "#111" }}>Breathe ESG</h1>
          <p style={{ color: "#6b7280", margin: "8px 0 0" }}>Emissions Data Review Platform</p>
        </div>
        <Card>
          <form onSubmit={handleSubmit}>
            <div style={{ marginBottom: 16 }}>
              <label style={{ display: "block", fontSize: 13, fontWeight: 600, color: "#374151", marginBottom: 6 }}>
                Username
              </label>
              <input
                value={form.username}
                onChange={e => setForm(f => ({ ...f, username: e.target.value }))}
                style={{ width: "100%", padding: "10px 12px", border: "1px solid #d1d5db", borderRadius: 8, fontSize: 14, boxSizing: "border-box" }}
              />
            </div>
            <div style={{ marginBottom: 24 }}>
              <label style={{ display: "block", fontSize: 13, fontWeight: 600, color: "#374151", marginBottom: 6 }}>
                Password
              </label>
              <input
                type="password"
                value={form.password}
                onChange={e => setForm(f => ({ ...f, password: e.target.value }))}
                style={{ width: "100%", padding: "10px 12px", border: "1px solid #d1d5db", borderRadius: 8, fontSize: 14, boxSizing: "border-box" }}
              />
            </div>
            {error && <div style={{ background: "#fee2e2", color: "#b91c1c", padding: "10px 14px", borderRadius: 8, marginBottom: 16, fontSize: 14 }}>{error}</div>}
            <Button style={{ width: "100%" }} disabled={loading}>
              {loading ? "Signing in…" : "Sign In"}
            </Button>
            <p style={{ fontSize: 12, color: "#9ca3af", textAlign: "center", marginTop: 16, marginBottom: 0 }}>
              Demo: analyst / demo1234 or admin / admin1234
            </p>
          </form>
        </Card>
      </div>
    </div>
  );
}

// ── Dashboard ────────────────────────────────────────────────────────────────
function Dashboard({ onNavigate }) {
  const [summary, setSummary] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    apiFetch("/dashboard/").then(setSummary).catch(console.error).finally(() => setLoading(false));
  }, []);

  if (loading) return <Spinner />;
  if (!summary) return <p>Could not load summary.</p>;

  const total_tco2e = (summary.total_kg_co2e_approved / 1000).toFixed(2);

  return (
    <div>
      <h1 style={{ fontSize: 22, fontWeight: 700, marginBottom: 4 }}>Dashboard</h1>
      <p style={{ color: "#6b7280", marginBottom: 24, marginTop: 0 }}>Emissions data overview — Q1 2024</p>

      <div style={{ display: "flex", gap: 16, flexWrap: "wrap", marginBottom: 24 }}>
        <StatCard label="Total tCO₂e (approved)" value={total_tco2e} sub="Scope 1 + 2 + 3" color="#2563eb" />
        <StatCard label="Scope 1 (kg CO₂e)" value={(summary.scope_1_kg_co2e || 0).toLocaleString()} sub="Direct emissions" color="#7c3aed" />
        <StatCard label="Scope 2 (kg CO₂e)" value={(summary.scope_2_kg_co2e || 0).toLocaleString()} sub="Purchased electricity" color="#0e7490" />
        <StatCard label="Scope 3 (kg CO₂e)" value={(summary.scope_3_kg_co2e || 0).toLocaleString()} sub="Business travel" color="#b45309" />
      </div>

      <div style={{ display: "flex", gap: 16, flexWrap: "wrap", marginBottom: 32 }}>
        <StatCard label="⏳ Pending review" value={summary.pending} color="#b45309" />
        <StatCard label="🚩 Flagged" value={summary.flagged} color="#b91c1c" />
        <StatCard label="✅ Approved" value={summary.approved} color="#065f46" />
        <StatCard label="🔒 Locked" value={summary.locked} color="#1d4ed8" />
      </div>

      <div style={{ display: "flex", gap: 16, flexWrap: "wrap" }}>
        <Card style={{ flex: 1, minWidth: 240 }}>
          <h3 style={{ margin: "0 0 16px", fontSize: 15 }}>Records by source</h3>
          {Object.entries(summary.by_source).map(([k, v]) => (
            <div key={k} style={{ display: "flex", justifyContent: "space-between", padding: "8px 0", borderBottom: "1px solid #f3f4f6" }}>
              <span style={{ fontSize: 14, color: "#374151" }}>{k}</span>
              <span style={{ fontWeight: 700, fontSize: 14 }}>{v}</span>
            </div>
          ))}
        </Card>

        <Card style={{ flex: 2, minWidth: 300 }}>
          <h3 style={{ margin: "0 0 16px", fontSize: 15 }}>Quick actions</h3>
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <Button variant="outline" onClick={() => onNavigate("upload")}>📤 Upload new data</Button>
            <Button variant="ghost" onClick={() => onNavigate("records", { status: "PENDING" })}>⏳ Review pending records ({summary.pending})</Button>
            <Button variant="ghost" onClick={() => onNavigate("records", { status: "FLAGGED" })}>🚩 Review flagged records ({summary.flagged})</Button>
            <Button variant="ghost" onClick={() => onNavigate("batches")}>📦 View all batches</Button>
          </div>
        </Card>
      </div>
    </div>
  );
}

// ── Upload ───────────────────────────────────────────────────────────────────
function Upload({ onSuccess }) {
  const [sourceType, setSourceType] = useState("SAP");
  const [file, setFile] = useState(null);
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");

  async function handleUpload() {
    if (!file) return;
    setLoading(true); setError(""); setResult(null);
    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("source_type", sourceType);
      fd.append("reporting_year", "2024");
      const data = await apiUpload("/ingest/", fd);
      setResult(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  const sources = [
    { value: "SAP", label: "SAP Export", desc: "Fuel & procurement flat file (.csv)", icon: "🏭" },
    { value: "UTILITY", label: "Utility Portal CSV", desc: "Electricity meter data (.csv)", icon: "⚡" },
    { value: "TRAVEL", label: "Corporate Travel JSON", desc: "Concur/Navan trip export (.json)", icon: "✈️" },
  ];

  return (
    <div>
      <h1 style={{ fontSize: 22, fontWeight: 700, marginBottom: 4 }}>Upload Data</h1>
      <p style={{ color: "#6b7280", marginBottom: 24, marginTop: 0 }}>Ingest emissions data from your enterprise sources</p>

      <Card style={{ maxWidth: 620 }}>
        <div style={{ marginBottom: 24 }}>
          <label style={{ display: "block", fontSize: 13, fontWeight: 600, color: "#374151", marginBottom: 12 }}>
            Data source type
          </label>
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            {sources.map(s => (
              <label key={s.value} style={{
                display: "flex", alignItems: "center", gap: 14, padding: "14px 16px",
                border: `2px solid ${sourceType === s.value ? "#2563eb" : "#e5e7eb"}`,
                borderRadius: 10, cursor: "pointer",
                background: sourceType === s.value ? "#eff6ff" : "#fff",
              }}>
                <input type="radio" value={s.value} checked={sourceType === s.value}
                  onChange={e => setSourceType(e.target.value)} style={{ accentColor: "#2563eb" }} />
                <span style={{ fontSize: 22 }}>{s.icon}</span>
                <div>
                  <div style={{ fontWeight: 600, fontSize: 14 }}>{s.label}</div>
                  <div style={{ fontSize: 12, color: "#6b7280" }}>{s.desc}</div>
                </div>
              </label>
            ))}
          </div>
        </div>

        <div style={{ marginBottom: 24 }}>
          <label style={{ display: "block", fontSize: 13, fontWeight: 600, color: "#374151", marginBottom: 8 }}>
            File
          </label>
          <div style={{
            border: "2px dashed #d1d5db", borderRadius: 10, padding: "28px 20px",
            textAlign: "center", background: "#fafafa",
          }}>
            <input type="file"
              accept={sourceType === "TRAVEL" ? ".json" : ".csv,.txt"}
              onChange={e => setFile(e.target.files[0])}
              style={{ display: "none" }} id="file-input" />
            <label htmlFor="file-input" style={{ cursor: "pointer" }}>
              <div style={{ fontSize: 32, marginBottom: 8 }}>📁</div>
              <div style={{ fontWeight: 600, color: "#374151" }}>
                {file ? file.name : "Click to select file"}
              </div>
              <div style={{ fontSize: 12, color: "#9ca3af", marginTop: 4 }}>
                {sourceType === "TRAVEL" ? "JSON file" : "CSV or TXT file"}
              </div>
            </label>
          </div>
        </div>

        {error && <div style={{ background: "#fee2e2", color: "#b91c1c", padding: "10px 14px", borderRadius: 8, marginBottom: 16, fontSize: 14 }}>{error}</div>}

        <Button onClick={handleUpload} disabled={!file || loading} style={{ width: "100%" }}>
          {loading ? "Processing…" : "Upload & Ingest"}
        </Button>
      </Card>

      {result && (
        <Card style={{ maxWidth: 620, marginTop: 20, borderColor: "#059669" }}>
          <h3 style={{ margin: "0 0 16px", color: "#065f46" }}>✅ Ingestion complete</h3>
          <div style={{ display: "flex", gap: 16, flexWrap: "wrap", marginBottom: 16 }}>
            <StatCard label="Records created" value={result.rows_created} color="#059669" />
            <StatCard label="Errors" value={result.errors?.length || 0} color={result.errors?.length ? "#dc2626" : "#059669"} />
            <StatCard label="Warnings" value={result.warnings?.length || 0} color="#b45309" />
          </div>
          {result.stats && (
            <div style={{ fontSize: 13, color: "#374151" }}>
              <strong>Total kg CO₂e computed:</strong> {(result.stats.total_kg_co2e || 0).toLocaleString()} kg
            </div>
          )}
          {result.errors?.length > 0 && (
            <details style={{ marginTop: 12 }}>
              <summary style={{ cursor: "pointer", fontSize: 13, color: "#b91c1c" }}>Show errors ({result.errors.length})</summary>
              <ul style={{ fontSize: 12, color: "#374151", marginTop: 8 }}>
                {result.errors.map((e, i) => <li key={i}>{e}</li>)}
              </ul>
            </details>
          )}
          <Button variant="outline" style={{ marginTop: 16 }} onClick={() => onSuccess(result.batch_id)}>
            View records →
          </Button>
        </Card>
      )}
    </div>
  );
}

// ── Batches ──────────────────────────────────────────────────────────────────
function Batches({ onSelectBatch }) {
  const [batches, setBatches] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    apiFetch("/batches/").then(d => setBatches(d.results || d)).finally(() => setLoading(false));
  }, []);

  if (loading) return <Spinner />;

  return (
    <div>
      <h1 style={{ fontSize: 22, fontWeight: 700, marginBottom: 4 }}>Ingestion Batches</h1>
      <p style={{ color: "#6b7280", marginBottom: 24, marginTop: 0 }}>{batches.length} batches total</p>
      <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        {batches.map(b => (
          <Card key={b.id} style={{ cursor: "pointer" }} onClick={() => onSelectBatch(b.id)}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start" }}>
              <div>
                <div style={{ fontWeight: 700, fontSize: 15, marginBottom: 4 }}>{b.source_type_display}</div>
                <div style={{ fontSize: 13, color: "#6b7280" }}>{b.original_filename}</div>
                <div style={{ fontSize: 12, color: "#9ca3af", marginTop: 4 }}>
                  Uploaded by {b.ingested_by_name} · {new Date(b.ingested_at).toLocaleDateString()}
                </div>
              </div>
              <div style={{ textAlign: "right" }}>
                <Badge status={b.status} />
                <div style={{ marginTop: 8, display: "flex", gap: 8, justifyContent: "flex-end" }}>
                  <span style={{ fontSize: 12, color: "#b45309" }}>⏳ {b.pending_count}</span>
                  <span style={{ fontSize: 12, color: "#b91c1c" }}>🚩 {b.flagged_count}</span>
                  <span style={{ fontSize: 12, color: "#065f46" }}>✅ {b.approved_count}</span>
                </div>
              </div>
            </div>
          </Card>
        ))}
      </div>
    </div>
  );
}

// ── Records ──────────────────────────────────────────────────────────────────
function Records({ initialFilter = {}, onNavigate }) {
  const [records, setRecords] = useState([]);
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState({ status: "", scope: "", source_type: "", anomalous: "", ...initialFilter });
  const [selected, setSelected] = useState([]);
  const [modal, setModal] = useState(null); // { type, record }
  const [flagNote, setFlagNote] = useState("");
  const [actionLoading, setActionLoading] = useState(false);

  const fetchRecords = useCallback(() => {
    setLoading(true);
    const params = new URLSearchParams();
    if (filter.status) params.set("status", filter.status);
    if (filter.scope) params.set("scope", filter.scope);
    if (filter.source_type) params.set("source_type", filter.source_type);
    if (filter.anomalous) params.set("anomalous", "true");
    if (filter.batch) params.set("batch", filter.batch);
    apiFetch(`/records/?${params}`)
      .then(d => setRecords(d.results || d))
      .finally(() => setLoading(false));
  }, [filter]);

  useEffect(() => { fetchRecords(); }, [fetchRecords]);

  async function approveRecord(id) {
    setActionLoading(true);
    try {
      await apiFetch(`/records/${id}/approve/`, { method: "POST", body: JSON.stringify({ note: "Approved by analyst" }) });
      fetchRecords(); setModal(null);
    } catch (err) { alert(err.message); }
    finally { setActionLoading(false); }
  }

  async function flagRecord(id) {
    if (!flagNote.trim()) return alert("Please enter a reason");
    setActionLoading(true);
    try {
      await apiFetch(`/records/${id}/flag/`, { method: "POST", body: JSON.stringify({ note: flagNote }) });
      fetchRecords(); setModal(null); setFlagNote("");
    } catch (err) { alert(err.message); }
    finally { setActionLoading(false); }
  }

  async function bulkApprove() {
    if (!selected.length) return;
    setActionLoading(true);
    try {
      const res = await apiFetch("/records/bulk-approve/", { method: "POST", body: JSON.stringify({ record_ids: selected }) });
      alert(`Approved ${res.approved_count} records`);
      setSelected([]); fetchRecords();
    } catch (err) { alert(err.message); }
    finally { setActionLoading(false); }
  }

  const toggleSelect = id => setSelected(s => s.includes(id) ? s.filter(x => x !== id) : [...s, id]);

  const FilterSelect = ({ field, label, options }) => (
    <select value={filter[field]} onChange={e => setFilter(f => ({ ...f, [field]: e.target.value }))}
      style={{ padding: "8px 12px", border: "1px solid #d1d5db", borderRadius: 8, fontSize: 13, background: "#fff" }}>
      <option value="">{label}</option>
      {options.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );

  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", marginBottom: 20 }}>
        <div>
          <h1 style={{ fontSize: 22, fontWeight: 700, marginBottom: 4 }}>Emission Records</h1>
          <p style={{ color: "#6b7280", margin: 0 }}>{records.length} records · {selected.length} selected</p>
        </div>
        {selected.length > 0 && (
          <Button variant="success" onClick={bulkApprove} disabled={actionLoading} small>
            ✅ Approve selected ({selected.length})
          </Button>
        )}
      </div>

      <div style={{ display: "flex", gap: 10, flexWrap: "wrap", marginBottom: 20 }}>
        <FilterSelect field="status" label="All statuses" options={[
          { value: "PENDING", label: "Pending" }, { value: "FLAGGED", label: "Flagged" },
          { value: "APPROVED", label: "Approved" }, { value: "LOCKED", label: "Locked" },
        ]} />
        <FilterSelect field="scope" label="All scopes" options={[
          { value: "1", label: "Scope 1" }, { value: "2", label: "Scope 2" }, { value: "3", label: "Scope 3" },
        ]} />
        <FilterSelect field="source_type" label="All sources" options={[
          { value: "SAP", label: "SAP" }, { value: "UTILITY", label: "Utility" }, { value: "TRAVEL", label: "Travel" },
        ]} />
        <label style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 13, cursor: "pointer" }}>
          <input type="checkbox" checked={!!filter.anomalous} onChange={e => setFilter(f => ({ ...f, anomalous: e.target.checked }))} />
          Anomalous only
        </label>
      </div>

      {loading ? <Spinner /> : (
        <div style={{ overflowX: "auto" }}>
          <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
            <thead>
              <tr style={{ background: "#f9fafb", borderBottom: "2px solid #e5e7eb" }}>
                <th style={{ padding: "10px 8px", textAlign: "left", width: 32 }}>
                  <input type="checkbox" onChange={e => setSelected(e.target.checked ? records.map(r => r.id) : [])} />
                </th>
                {["Scope", "Source", "Description", "Raw qty", "CO₂e (kg)", "Period", "Status", "Actions"].map(h => (
                  <th key={h} style={{ padding: "10px 8px", textAlign: "left", fontWeight: 600, color: "#374151", whiteSpace: "nowrap" }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {records.map(r => (
                <tr key={r.id} style={{
                  borderBottom: "1px solid #f3f4f6",
                  background: r.is_anomalous ? "#fff7ed" : selected.includes(r.id) ? "#eff6ff" : "#fff",
                }}>
                  <td style={{ padding: "10px 8px" }}>
                    <input type="checkbox" checked={selected.includes(r.id)}
                      onChange={() => toggleSelect(r.id)} disabled={r.review_status === "LOCKED"} />
                  </td>
                  <td style={{ padding: "10px 8px" }}><ScopeBadge scope={r.scope} /></td>
                  <td style={{ padding: "10px 8px" }}>
                    <span style={{ fontSize: 11, background: "#f3f4f6", borderRadius: 4, padding: "2px 6px", color: "#374151" }}>
                      {r.source_type}
                    </span>
                  </td>
                  <td style={{ padding: "10px 8px", maxWidth: 200 }}>
                    <div style={{ fontWeight: 500, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
                      {r.raw_description || r.source_row_id}
                    </div>
                    {r.is_anomalous && (
                      <div style={{ fontSize: 11, color: "#b45309" }}>⚠️ {r.anomaly_reason?.slice(0, 60)}</div>
                    )}
                  </td>
                  <td style={{ padding: "10px 8px", whiteSpace: "nowrap" }}>
                    {r.raw_quantity?.toLocaleString()} {r.raw_unit}
                  </td>
                  <td style={{ padding: "10px 8px", fontWeight: 600, color: "#111" }}>
                    {r.kg_co2e ? r.kg_co2e.toLocaleString() : "—"}
                  </td>
                  <td style={{ padding: "10px 8px", whiteSpace: "nowrap", fontSize: 12, color: "#6b7280" }}>
                    {r.raw_date_start || "—"}
                  </td>
                  <td style={{ padding: "10px 8px" }}><Badge status={r.review_status} /></td>
                  <td style={{ padding: "10px 8px" }}>
                    <div style={{ display: "flex", gap: 6 }}>
                      <Button small variant="ghost" onClick={() => setModal({ type: "detail", record: r })}>View</Button>
                      {r.review_status !== "LOCKED" && (
                        <>
                          <Button small variant="success" onClick={() => approveRecord(r.id)} disabled={actionLoading}>✓</Button>
                          <Button small variant="danger" onClick={() => { setModal({ type: "flag", record: r }); setFlagNote(""); }} disabled={actionLoading}>⚑</Button>
                        </>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
              {records.length === 0 && (
                <tr><td colSpan={9} style={{ padding: 40, textAlign: "center", color: "#9ca3af" }}>No records found</td></tr>
              )}
            </tbody>
          </table>
        </div>
      )}

      {/* Detail modal */}
      {modal?.type === "detail" && (
        <Modal title="Record detail" onClose={() => setModal(null)}>
          <RecordDetail record={modal.record} onApprove={() => { approveRecord(modal.record.id); }} onFlag={() => setModal({ type: "flag", record: modal.record })} />
        </Modal>
      )}

      {/* Flag modal */}
      {modal?.type === "flag" && (
        <Modal title="Flag record" onClose={() => setModal(null)}>
          <p style={{ color: "#374151", marginTop: 0 }}>
            Enter a reason for flagging this record. It will be visible in the audit trail.
          </p>
          <textarea
            value={flagNote}
            onChange={e => setFlagNote(e.target.value)}
            placeholder="e.g. Quantity seems unrealistically high — verify with facilities team"
            style={{ width: "100%", padding: 12, border: "1px solid #d1d5db", borderRadius: 8, fontSize: 14, minHeight: 100, boxSizing: "border-box" }}
          />
          <div style={{ display: "flex", gap: 10, marginTop: 16 }}>
            <Button variant="danger" onClick={() => flagRecord(modal.record.id)} disabled={actionLoading}>Flag record</Button>
            <Button variant="ghost" onClick={() => setModal(null)}>Cancel</Button>
          </div>
        </Modal>
      )}
    </div>
  );
}

function RecordDetail({ record: r, onApprove, onFlag }) {
  const fields = [
    ["Scope", <ScopeBadge scope={r.scope} />],
    ["Category", r.category_display],
    ["Status", <Badge status={r.review_status} />],
    ["Source", r.source_type],
    ["Source row ID", r.source_row_id],
    ["Raw quantity", `${r.raw_quantity?.toLocaleString()} ${r.raw_unit}`],
    ["Normalized quantity", `${r.normalized_quantity?.toLocaleString()} ${r.normalized_unit}`],
    ["Emission factor", `${r.emission_factor} kg CO₂e / ${r.normalized_unit}`],
    ["Emission factor source", r.emission_factor_source],
    ["kg CO₂e", <strong>{r.kg_co2e?.toLocaleString()}</strong>],
    ["Billing period", `${r.raw_date_start || "?"} → ${r.raw_date_end || "?"}`],
    ["Location", r.raw_location],
    ["Supplier", r.raw_supplier],
    ["Ingested at", new Date(r.ingested_at).toLocaleString()],
  ];

  return (
    <div>
      {r.is_anomalous && (
        <div style={{ background: "#fff7ed", border: "1px solid #fed7aa", borderRadius: 8, padding: "10px 14px", marginBottom: 16, fontSize: 13, color: "#92400e" }}>
          ⚠️ <strong>Anomaly flagged:</strong> {r.anomaly_reason}
        </div>
      )}
      <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
        <tbody>
          {fields.map(([k, v]) => (
            <tr key={k} style={{ borderBottom: "1px solid #f3f4f6" }}>
              <td style={{ padding: "8px 4px", fontWeight: 600, color: "#6b7280", width: "40%", verticalAlign: "top" }}>{k}</td>
              <td style={{ padding: "8px 4px", color: "#111" }}>{v || "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {r.review_status !== "LOCKED" && (
        <div style={{ display: "flex", gap: 10, marginTop: 20 }}>
          <Button variant="success" onClick={onApprove}>✅ Approve</Button>
          <Button variant="danger" onClick={onFlag}>🚩 Flag</Button>
        </div>
      )}
    </div>
  );
}

// ── Audit Trail ──────────────────────────────────────────────────────────────
function AuditTrail() {
  const [events, setEvents] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    apiFetch("/audit/").then(d => setEvents(d.results || d)).finally(() => setLoading(false));
  }, []);

  const ACTION_COLORS = {
    STATUS_CHANGE: "#2563eb", BATCH_INGESTED: "#059669",
    FIELD_EDIT: "#b45309", LOCKED: "#7c3aed",
  };

  return (
    <div>
      <h1 style={{ fontSize: 22, fontWeight: 700, marginBottom: 4 }}>Audit Trail</h1>
      <p style={{ color: "#6b7280", marginBottom: 24, marginTop: 0 }}>Immutable record of all actions</p>
      {loading ? <Spinner /> : (
        <div style={{ display: "flex", flexDirection: "column", gap: 2 }}>
          {events.map(ev => (
            <div key={ev.id} style={{
              display: "flex", gap: 16, padding: "12px 16px",
              borderBottom: "1px solid #f3f4f6", alignItems: "flex-start",
              background: "#fff", borderRadius: 4,
            }}>
              <div style={{ fontSize: 12, color: "#9ca3af", whiteSpace: "nowrap", minWidth: 140 }}>
                {new Date(ev.timestamp).toLocaleString()}
              </div>
              <span style={{
                fontSize: 11, background: ACTION_COLORS[ev.action] + "20",
                color: ACTION_COLORS[ev.action], borderRadius: 4, padding: "2px 8px",
                fontWeight: 600, whiteSpace: "nowrap",
              }}>{ev.action_display}</span>
              <div style={{ fontSize: 13, color: "#374151", flex: 1 }}>
                <strong>{ev.actor_name}</strong>
                {ev.field_name && ` — ${ev.field_name}: `}
                {ev.previous_value && <span style={{ color: "#b91c1c" }}>{ev.previous_value}</span>}
                {ev.previous_value && ev.new_value && " → "}
                {ev.new_value && <span style={{ color: "#059669" }}>{ev.new_value}</span>}
                {ev.note && <span style={{ color: "#6b7280" }}> · {ev.note}</span>}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

// ── App Shell ────────────────────────────────────────────────────────────────
export default function App() {
  const [auth, setAuth] = useState(null);
  const [page, setPage] = useState("dashboard");
  const [pageProps, setPageProps] = useState({});
  const [checking, setChecking] = useState(true);

  useEffect(() => {
    if (getToken()) {
      apiFetch("/auth/me/").then(data => { setAuth(data); setChecking(false); })
        .catch(() => { localStorage.removeItem("token"); setChecking(false); });
    } else {
      setChecking(false);
    }
    // Inject spin keyframes
    const style = document.createElement("style");
    style.textContent = "@keyframes spin { to { transform: rotate(360deg); } }";
    document.head.appendChild(style);
  }, []);

  function navigate(p, props = {}) { setPage(p); setPageProps(props); }

  function handleLogout() {
    apiFetch("/auth/logout/", { method: "POST" }).catch(() => {});
    localStorage.removeItem("token");
    setAuth(null);
  }

  if (checking) return <div style={{ display: "flex", alignItems: "center", justifyContent: "center", height: "100vh" }}><Spinner /></div>;
  if (!auth) return <Login onLogin={data => { setAuth(data); navigate("dashboard"); }} />;

  const NAV = [
    { id: "dashboard", label: "📊 Dashboard" },
    { id: "upload", label: "📤 Upload" },
    { id: "batches", label: "📦 Batches" },
    { id: "records", label: "🗃 Records" },
    { id: "audit", label: "📋 Audit Trail" },
  ];

  return (
    <div style={{ display: "flex", minHeight: "100vh", background: "#f9fafb", fontFamily: "'Inter', system-ui, sans-serif" }}>
      {/* Sidebar */}
      <div style={{ width: 220, background: "#1e293b", display: "flex", flexDirection: "column", flexShrink: 0 }}>
        <div style={{ padding: "24px 20px 20px" }}>
          <div style={{ fontSize: 20, fontWeight: 800, color: "#fff" }}>🌿 Breathe ESG</div>
          <div style={{ fontSize: 11, color: "#64748b", marginTop: 4 }}>Emissions Review Platform</div>
        </div>
        <div style={{ padding: "0 10px", flex: 1 }}>
          {NAV.map(n => (
            <button key={n.id} onClick={() => navigate(n.id)}
              style={{
                width: "100%", textAlign: "left", padding: "10px 14px",
                borderRadius: 8, border: "none", cursor: "pointer", fontSize: 14, marginBottom: 2,
                background: page === n.id ? "#2563eb" : "transparent",
                color: page === n.id ? "#fff" : "#94a3b8",
                fontWeight: page === n.id ? 600 : 400,
              }}>{n.label}</button>
          ))}
        </div>
        <div style={{ padding: "16px 20px", borderTop: "1px solid #334155" }}>
          <div style={{ fontSize: 13, color: "#94a3b8", marginBottom: 4 }}>
            {auth.user?.first_name} {auth.user?.last_name}
          </div>
          <div style={{ fontSize: 11, color: "#64748b", marginBottom: 12 }}>{auth.tenant?.name}</div>
          <button onClick={handleLogout}
            style={{ fontSize: 12, color: "#94a3b8", background: "none", border: "none", cursor: "pointer", padding: 0 }}>
            Sign out
          </button>
        </div>
      </div>

      {/* Main */}
      <div style={{ flex: 1, padding: 32, overflow: "auto" }}>
        {page === "dashboard" && <Dashboard onNavigate={navigate} />}
        {page === "upload" && <Upload onSuccess={batchId => navigate("records", { batch: batchId })} />}
        {page === "batches" && <Batches onSelectBatch={id => navigate("records", { batch: id })} />}
        {page === "records" && <Records initialFilter={pageProps} onNavigate={navigate} />}
        {page === "audit" && <AuditTrail />}
      </div>
    </div>
  );
}
