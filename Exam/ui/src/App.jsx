import { useState } from 'react'
import './App.css'

const ATTRIBUTES = [
  'driver_country', 'driver_region', 'vehicle_class', 'risk_zone',
  'fraud_risk_level', 'coverage_tier', 'distribution_channel', 'vehicle_id', 'driver_age',
]
const OPERATORS = ['is', 'in', 'in_range', 'in_array', 'in_list']
const ACTIONS = ['approve_standard', 'decline', 'increase_premium', 'require_underwriting']
const COMBINATORS = ['and', 'or']

const CAT_COLORS = {
  'Exact Match': '#4ade80',
  'Opposite Rule': '#f87171',
  'High Severity Match': '#fb923c',
  'Low Severity Match': '#facc15',
}

const newClause = () => ({ combinator: 'and', attribute: 'driver_country', operator: 'is', value: '' })

function buildRuleText(clauses, action) {
  const allFilled = clauses.every(c => c.value.trim())
  if (!allFilled) return ''
  const parts = clauses.map((c, i) =>
    i === 0 ? `${c.attribute} ${c.operator} ${c.value}` : `${c.combinator} ${c.attribute} ${c.operator} ${c.value}`
  ).join(' ')
  return `if ${parts} then ${action}`
}

const API_BASE = import.meta.env.VITE_API_URL ?? ''

export default function App() {
  const [clauses, setClauses] = useState([newClause()])
  const [action, setAction] = useState('approve_standard')
  const [summary, setSummary] = useState('')
  const [matches, setMatches] = useState([])    // [{rule_id, text, action, categorization, reason, checked}]
  const [inputChecked, setInputChecked] = useState(false)
  const [loading, setLoading] = useState(false)
  const [applyStatus, setApplyStatus] = useState('')
  const [panelVisible, setPanelVisible] = useState(false)

  const ruleText = buildRuleText(clauses, action)

  const addClause = () => setClauses(prev => [...prev, newClause()])
  const removeClause = (i) => setClauses(prev => prev.filter((_, idx) => idx !== i))
  const updateClause = (i, field, value) =>
    setClauses(prev => prev.map((c, idx) => idx === i ? { ...c, [field]: value } : c))

  const checkRule = async () => {
    if (!ruleText) return
    setLoading(true)
    setSummary('')
    setMatches([])
    setInputChecked(false)
    setApplyStatus('')
    setPanelVisible(false)
    try {
      const res = await fetch(`${API_BASE}/check-rule`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: ruleText, action }),
      })
      const data = await res.json()
      setSummary(data.summary)
      setMatches(data.matches.map(m => ({ ...m, checked: true })))
      setPanelVisible(!data.summary.includes('already exists'))
    } catch {
      setSummary('Error: could not connect to backend.')
    } finally {
      setLoading(false)
    }
  }

  const toggleMatch = (i) =>
    setMatches(prev => prev.map((m, idx) => idx === i ? { ...m, checked: !m.checked } : m))

  const applySelection = async () => {
    setApplyStatus('')
    const selections = [
      ...matches.map(m => ({
        rule_id: m.rule_id ?? null,
        text: m.text,
        action: m.action,
        tags: m.tags ?? [],
        keep: m.checked,
      })),
      {
        rule_id: null,
        text: ruleText,
        action,
        tags: [],
        keep: inputChecked,
      },
    ]
    try {
      const res = await fetch(`${API_BASE}/apply-selection`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ input_rule: { text: ruleText, action }, selections }),
      })
      const data = await res.json()
      const parts = []
      if (data.added.length) parts.push(`Added: ${data.added.join(', ')}`)
      if (data.removed.length) parts.push(`Removed: ${data.removed.join(', ')}`)
      setApplyStatus(parts.length ? parts.join(' | ') : 'No changes made.')
    } catch {
      setApplyStatus('Error: could not apply selection.')
    }
  }

  const showSelectionPanel = panelVisible

  return (
    <div className="app">

      {/* CLAUSES */}
      <section className="card">
        <p className="section-label">CLAUSES</p>
        {clauses.map((clause, i) => (
          <div key={i} className="clause-row">
            {i > 0 && (
              <div className="field">
                <span className="field-label">Combinator</span>
                <select value={clause.combinator} onChange={e => updateClause(i, 'combinator', e.target.value)}>
                  {COMBINATORS.map(c => <option key={c}>{c}</option>)}
                </select>
              </div>
            )}
            <div className="field">
              <span className="field-label">Attribute</span>
              <select value={clause.attribute} onChange={e => updateClause(i, 'attribute', e.target.value)}>
                {ATTRIBUTES.map(a => <option key={a}>{a}</option>)}
              </select>
            </div>
            <div className="field">
              <span className="field-label">Operator</span>
              <select value={clause.operator} onChange={e => updateClause(i, 'operator', e.target.value)}>
                {OPERATORS.map(o => <option key={o}>{o}</option>)}
              </select>
            </div>
            <div className="field grow">
              <span className="field-label">Value</span>
              <input
                type="text"
                value={clause.value}
                placeholder="value; [a, b] for in / in_array; [min, max] for in_range"
                onChange={e => updateClause(i, 'value', e.target.value)}
              />
            </div>
            <button className="remove-btn" onClick={() => removeClause(i)}>✕</button>
          </div>
        ))}
        <button className="ghost-btn" onClick={addClause}>+ Add clause</button>
        <p className="hint">First clause has no combinator. Later clauses use AND or OR from the clause row.</p>
      </section>

      {/* ACTION */}
      <section className="card">
        <p className="section-label">THEN (ACTION)</p>
        <div className="field">
          <span className="field-label">Action</span>
          <select value={action} onChange={e => setAction(e.target.value)}>
            {ACTIONS.map(a => <option key={a}>{a}</option>)}
          </select>
        </div>
      </section>

      {/* LIVE PREVIEW */}
      <section className="card">
        <p className="section-label">LIVE PREVIEW</p>
        <div className="preview-box">
          {ruleText || <span className="muted">Complete all clause values…</span>}
        </div>
        <div className="btn-row">
          <button className="primary-btn" onClick={checkRule} disabled={!ruleText || loading}>
            {loading ? 'Checking…' : 'Check For Similar Rules'}
          </button>
          <button className="ghost-btn" onClick={() => navigator.clipboard.writeText(ruleText)} disabled={!ruleText}>
            Copy rule text
          </button>
        </div>
        {summary && !showSelectionPanel && (
          <div className="result-box">
            <p className="section-label" style={{ marginBottom: '0.5rem' }}>RESULT</p>
            <pre>{summary}</pre>
          </div>
        )}
      </section>

      {/* SELECTION PANEL */}
      {showSelectionPanel && (
        <section className="card">
          <p className="section-label">SELECT RULES TO KEEP IN DB</p>
          <p className="hint" style={{ marginBottom: '0.75rem' }}>
            Checked rules stay in the database. Uncheck to remove. Check the input rule to add it.
          </p>

          {/* Input rule row */}
          <label className="rule-row input-rule">
            <input type="checkbox" checked={inputChecked} onChange={() => setInputChecked(v => !v)} />
            <div className="rule-info">
              <span className="cat-badge" style={{ background: '#6366f1' }}>Input Rule</span>
              <span className="rule-text">{ruleText}</span>
            </div>
          </label>

          {matches.length > 0 ? (
            <>
              <div className="divider" />

              {/* Matched rules */}
              {matches.map((m, i) => (
                <label key={i} className="rule-row">
                  <input type="checkbox" checked={m.checked} onChange={() => toggleMatch(i)} />
                  <div className="rule-info">
                    <span
                      className="cat-badge"
                      style={{ background: CAT_COLORS[m.categorization] ?? '#6366f1', color: '#111' }}
                    >
                      {m.categorization}
                    </span>
                    <span className="rule-text">{m.text}</span>
                    <span className="rule-reason">{m.reason}</span>
                  </div>
                </label>
              ))}
            </>
          ) : (
            <p className="hint" style={{ marginTop: '0.25rem' }}>No similar rules found in the database.</p>
          )}

          <div className="btn-row" style={{ marginTop: '1rem' }}>
            <button className="primary-btn" onClick={applySelection}>Confirm selection</button>
            <button className="ghost-btn" onClick={() => { setMatches([]); setSummary(''); setPanelVisible(false) }}>Cancel</button>
          </div>
          {applyStatus && <p className="apply-status">{applyStatus}</p>}
        </section>
      )}

    </div>
  )
}
