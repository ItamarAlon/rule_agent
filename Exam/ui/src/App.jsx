import { useState } from 'react'
import './App.css'

const ATTRIBUTES = [
  'driver_country', 'driver_region', 'vehicle_class', 'risk_zone',
  'fraud_risk_level', 'coverage_tier', 'distribution_channel', 'vehicle_id', 'driver_age',
]
const OPERATORS = ['is', 'in', 'in_range', 'in_array', 'in_list']
const ACTIONS = ['approve_standard', 'decline', 'increase_premium', 'require_underwriting']
const COMBINATORS = ['and', 'or']

const newClause = () => ({ combinator: 'and', attribute: 'driver_country', operator: 'is', value: '' })

function buildRuleText(clauses, action) {
  const allFilled = clauses.every(c => c.value.trim())
  if (!allFilled) return ''
  const parts = clauses.map((c, i) =>
    i === 0 ? `${c.attribute} ${c.operator} ${c.value}` : `${c.combinator} ${c.attribute} ${c.operator} ${c.value}`
  ).join(' ')
  return `if ${parts} then ${action}`
}

export default function App() {
  const [clauses, setClauses] = useState([newClause()])
  const [action, setAction] = useState('approve_standard')
  const [result, setResult] = useState('')
  const [loading, setLoading] = useState(false)

  const ruleText = buildRuleText(clauses, action)

  const addClause = () => setClauses(prev => [...prev, newClause()])
  const removeClause = (i) => setClauses(prev => prev.filter((_, idx) => idx !== i))
  const updateClause = (i, field, value) =>
    setClauses(prev => prev.map((c, idx) => idx === i ? { ...c, [field]: value } : c))

  const checkRule = async () => {
    if (!ruleText) return
    setLoading(true)
    setResult('')
    try {
      const res = await fetch('http://localhost:8001/check-rule', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: ruleText, action }),
      })
      const data = await res.json()
      setResult(data.result)
    } catch {
      setResult('Error: could not connect to backend.')
    } finally {
      setLoading(false)
    }
  }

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
            <button className="remove-btn" onClick={() => removeClause(i)} title="Remove clause">✕</button>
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
            {loading ? 'Checking…' : 'Simulate RAG check (demo)'}
          </button>
          <button className="ghost-btn" onClick={() => navigator.clipboard.writeText(ruleText)} disabled={!ruleText}>
            Copy rule text
          </button>
        </div>
        {result && (
          <div className="result-box">
            <p className="section-label" style={{ marginBottom: '0.5rem' }}>RESULT</p>
            <pre>{result}</pre>
          </div>
        )}
      </section>

    </div>
  )
}
