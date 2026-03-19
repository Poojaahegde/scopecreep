# ScopeCreep Quick Start Guide

Get ScopeCreep running in 5 minutes.

## Installation

```bash
# Clone repo
git clone https://github.com/yourusername/scopecreep.git
cd scopecreep

# Create virtual environment
python3.11 -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Run tests (optional)
pytest tests/ -v

# Start server
python -m uvicorn app.main:app --reload
```

API available at: http://localhost:8000

Interactive docs at: http://localhost:8000/docs

## Demo: Analyze a Project for Scope Creep

### Step 1: Load the Sample Data

```bash
# In a new terminal, set baseline PRD
curl -X POST "http://localhost:8000/api/baseline" \
  -H "Content-Type: application/json" \
  -d @data/sample_prd.json
```

Expected response:
```json
{
  "success": true,
  "message": "Baseline PRD set: 'Team Collaboration Platform'",
  "requirements_count": 12,
  "baseline_id": "prd-2026-tcp",
  "timestamp": "2026-02-15T14:30:00.123456"
}
```

### Step 2: Analyze Tickets for Drift

```bash
curl -X POST "http://localhost:8000/api/analyze" \
  -H "Content-Type: application/json" \
  -d '{
    "tickets": '$(cat data/sample_tickets.json | jq '.[:30]')'
  }' | jq '.analysis | {scope_drift_index, severity, creep_percentage, creep_tickets, recommendations: .recommendations[0:3]}'
```

Expected response:
```json
{
  "scope_drift_index": 42.5,
  "severity": "WARNING",
  "creep_percentage": 33.3,
  "creep_tickets": 10,
  "recommendations": [
    {
      "priority": 1,
      "action": "IMPLEMENT SCOPE FREEZE: No new features until post-launch",
      "owner": "VP Engineering",
      "estimated_impact": "Stabilize timeline by 2+ weeks"
    },
    {
      "priority": 2,
      "action": "DEFER AI FEATURES: Move message summarization to v2.0",
      "owner": "Product Manager",
      "estimated_impact": "Save 2 sprints"
    },
    {
      "priority": 3,
      "action": "SIMPLIFY FILE VERSIONING: Remove diff UI, keep rollback",
      "owner": "Product Manager",
      "estimated_impact": "Save 1 sprint"
    }
  ]
}
```

### Step 3: Get Current Drift Index

```bash
curl "http://localhost:8000/api/drift-index" | jq .
```

Expected response:
```json
{
  "value": 42.5,
  "severity": "WARNING",
  "last_updated": "2026-02-15T14:30:00.123456",
  "trend": "DEGRADING",
  "sprint_change": 12.3
}
```

### Step 4: View Alerts

```bash
curl "http://localhost:8000/api/alerts" | jq '.alerts[0]'
```

Expected response:
```json
{
  "alert_id": "alert-scope-2026-02-15T14:30:00.123456",
  "type": "SCOPE_EXPANSION",
  "severity": "WARNING",
  "headline": "Scope expansion detected (33.3% of work not in baseline)",
  "body": "10 new features added, totaling 152 story points...",
  "recommended_action": "Review new features and defer non-critical items to post-launch",
  "recommended_owner": "Product Manager"
}
```

### Step 5: View Scope Evolution Timeline

```bash
curl "http://localhost:8000/api/timeline" | jq '.timeline[] | {sprint, scope_drift_index, status}'
```

Expected response:
```json
{
  "sprint": "Sprint 4",
  "scope_drift_index": 0.0,
  "status": "On track"
}
{
  "sprint": "Sprint 5",
  "scope_drift_index": 8.2,
  "status": "Minor drift"
}
{
  "sprint": "Sprint 6",
  "scope_drift_index": 18.3,
  "status": "Moderate drift"
}
{
  "sprint": "Sprint 7",
  "scope_drift_index": 32.1,
  "status": "Warning - scope creep detected"
}
```

### Step 6: Get Recommendations

```bash
curl "http://localhost:8000/api/recommendations" | jq '.recommendations[0:3]'
```

Expected response (top 3 priority recommendations):
```json
[
  {
    "priority": 1,
    "action": "IMPLEMENT IMMEDIATE SCOPE FREEZE: No new features until MVP ships",
    "owner": "VP Engineering + VP Product",
    "estimated_impact": "Prevent 70+ day timeline slip",
    "confidence": 0.95
  },
  {
    "priority": 2,
    "action": "DEFER MOBILE APPS: iOS and Android are 110 sp out of scope",
    "owner": "Product Manager",
    "estimated_impact": "Save 110 sp (3 months development)"
  },
  {
    "priority": 3,
    "action": "DESCOPE MULTI-REGION INFRASTRUCTURE",
    "owner": "VP Engineering",
    "estimated_impact": "Save 21 sp (2 weeks infrastructure work)"
  }
]
```

## What the Demo Shows

The sample data represents a **Team Collaboration Platform** that has experienced significant scope creep:

- **Baseline (original scope):** 12 core requirements
- **Current scope:** 22 requirements (83% expansion)
- **Scope Drift Index:** 42.5/100 (WARNING level)
- **Timeline impact:** +70 days (originally 120 days → now 190 days)
- **Root cause:** Mobile apps (110 sp), AI features (21 sp), and multi-region infra (21 sp) added without MVP review

## Key Insights from the Demo

1. **ScopeCreep detected drift early:** By Sprint 7, the tool flagged that scope had grown 83% and recommended immediate action

2. **Quantified the problem:** Scope Drift Index (42.5/100) gives executives a clear metric to understand risk

3. **Provided specific recommendations:** Not just "reduce scope" but "defer iOS/Android (110 sp), defer AI features (21 sp), etc."

4. **Timeline impact:** Showed that without intervention, timeline would slip 70 days

5. **Root cause analysis:** Identified that no scope governance process existed

## Next Steps

### To Modify the Demo Data

Edit `data/sample_tickets.json` to add/remove tickets and re-run the analysis:

```bash
# Add your tickets to sample_tickets.json
curl -X POST "http://localhost:8000/api/analyze" \
  -H "Content-Type: application/json" \
  -d '{
    "tickets": '$(cat data/sample_tickets.json)'
  }' | jq '.analysis.scope_drift_index'
```

### To Use with Your Own PRD

Replace `sample_prd.json` with your actual PRD and `sample_tickets.json` with your tickets.

### To Integrate with Jira

See the full README for integration examples with Jira, Linear, GitHub Issues, and other tools.

## API Endpoints Summary

| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/api/baseline` | POST | Set the baseline PRD |
| `/api/analyze` | POST | Analyze tickets for drift |
| `/api/drift-index` | GET | Get current drift score |
| `/api/alerts` | GET | Get active alerts |
| `/api/timeline` | GET | View scope evolution |
| `/api/recommendations` | GET | Get top recommendations |
| `/docs` | GET | Interactive API documentation |

## Troubleshooting

**Issue: "Baseline PRD not set"**
- Solution: Call `/api/baseline` first with a valid PRD

**Issue: Tests failing**
- Solution: Ensure you're running Python 3.11+, and dependencies are installed: `pip install -r requirements.txt`

**Issue: Slow analysis**
- Solution: TF-IDF vectorization is CPU-bound. First analysis is slower (~1-2s). Subsequent analyses should be <500ms.

## More Information

- Full README: See `README.md`
- Technical deep-dive: See `docs/TECHNICAL.md` (if available)
- Test examples: See `tests/test_drift_engine.py`
