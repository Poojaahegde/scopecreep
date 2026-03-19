"""FastAPI application for ScopeCreep scope drift detection.

Provides REST API endpoints for:
- Setting baseline PRD
- Analyzing tickets for drift
- Retrieving drift index and alerts
- Viewing scope evolution timeline
"""

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from typing import List, Optional
from datetime import datetime

from app.models import (
    PRD, Ticket, BaselineRequest, AnalysisRequest, AnalysisResponse,
    DriftAnalysis, ScopeDriftIndex, Alert, AlertSeverity, ScopeTimeline,
    TimelineEntry
)
from app.drift_engine import DriftEngine
from app.alert_system import AlertGenerator

# Initialize FastAPI app
app = FastAPI(
    title="ScopeCreep API",
    description="AI-powered scope drift detection for product teams",
    version="0.1.0"
)

# CORS middleware (allow all origins for demo; restrict in production)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Global drift engine instance
drift_engine = DriftEngine()

# In-memory alert storage (replace with database in production)
active_alerts: List[Alert] = []
drift_timeline: List[DriftAnalysis] = []


@app.get("/", tags=["health"])
async def root():
    """Health check and welcome message."""
    return {
        "name": "ScopeCreep",
        "description": "AI-powered scope drift detector for product teams",
        "version": "0.1.0",
        "status": "healthy"
    }


@app.post("/api/baseline", tags=["baseline"])
async def set_baseline(request: BaselineRequest) -> dict:
    """
    Set the baseline PRD (original scope).

    This endpoint initializes ScopeCreep for a project. The PRD becomes the
    "single source of truth" for what's in scope. All future analyses compare
    tickets against this baseline.

    **Product Decision:** We accept a single PRD per analysis session. For
    multiple products, create multiple ScopeCreep instances.

    Args:
        request: BaselineRequest containing the PRD

    Returns:
        Confirmation with requirements count
    """
    try:
        if not request.prd.requirements:
            raise HTTPException(
                status_code=400,
                detail="PRD must contain at least one requirement"
            )

        drift_engine.set_baseline(request.prd)

        return {
            "success": True,
            "message": f"Baseline PRD set: '{request.prd.name}'",
            "requirements_count": len(request.prd.requirements),
            "baseline_id": request.prd.id,
            "timestamp": datetime.utcnow().isoformat()
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/analyze", response_model=AnalysisResponse, tags=["analysis"])
async def analyze_scope(request: AnalysisRequest) -> AnalysisResponse:
    """
    Analyze tickets for scope drift against the baseline PRD.

    This is the main endpoint. It:
    1. Compares each ticket to baseline requirements using semantic analysis
    2. Detects scope expansion, gold-plating, technical scope increases
    3. Correlates with velocity anomalies (optional)
    4. Generates a Scope Drift Index (0-100)
    5. Produces alerts and recommendations

    **Product Design:** The analysis runs in seconds (TF-IDF is fast). We
    emphasize real-time feedback so PMs can act quickly.

    Args:
        request: AnalysisRequest with list of current tickets

    Returns:
        AnalysisResponse with detailed drift analysis

    Example:
        ```json
        {
          "tickets": [
            {
              "id": "JIRA-123",
              "title": "Real-time editing",
              "is_original_scope": true,
              ...
            },
            {
              "id": "JIRA-456",
              "title": "AI message summarization",
              "is_original_scope": false,
              ...
            }
          ]
        }
        ```
    """
    if not drift_engine.baseline_prd:
        raise HTTPException(
            status_code=400,
            detail="Baseline PRD not set. Call /api/baseline first."
        )

    if not request.tickets:
        raise HTTPException(
            status_code=400,
            detail="Must provide at least one ticket for analysis"
        )

    try:
        analysis = drift_engine.analyze(request.tickets, request.sprint_name)
        drift_timeline.append(analysis)

        # Generate alerts based on analysis
        if analysis.scope_drift_index > 15:
            alert = AlertGenerator.create_scope_expansion_alert(
                new_features_count=analysis.creep_tickets,
                total_points=int(sum(t.story_points or 3 for t in request.tickets if not t.is_original_scope)),
                creep_percentage=analysis.creep_percentage
            )
            active_alerts.append(alert)

        return AnalysisResponse(
            success=True,
            analysis=analysis
        )
    except Exception as e:
        return AnalysisResponse(
            success=False,
            error=str(e)
        )


@app.get("/api/drift-index", response_model=ScopeDriftIndex, tags=["metrics"])
async def get_drift_index() -> ScopeDriftIndex:
    """
    Get the current Scope Drift Index.

    The Scope Drift Index (0-100) is ScopeCreep's main metric:
    - 0: Perfect alignment, no scope creep
    - 25: Minor creep, manageable
    - 50: Moderate creep, intervention needed
    - 75: Severe creep, project at risk
    - 100: Complete re-scoping, project scope unrecognizable

    **Product Decision:** We use a single number (vs. multiple metrics) because
    execs and PMs don't have time to read dashboards. One number drives decisions.

    Returns:
        Current ScopeDriftIndex with trend information
    """
    if not drift_timeline:
        return ScopeDriftIndex(
            value=0.0,
            severity=AlertSeverity.INFO,
            trend="STABLE",
            sprint_change=0.0
        )

    current = drift_timeline[-1].scope_drift_index
    previous = drift_timeline[-2].scope_drift_index if len(drift_timeline) > 1 else current
    sprint_change = current - previous

    if sprint_change > 10:
        trend = "DEGRADING"
    elif sprint_change < -5:
        trend = "IMPROVING"
    else:
        trend = "STABLE"

    if current < 10:
        severity = AlertSeverity.INFO
    elif current < 25:
        severity = AlertSeverity.WARNING
    else:
        severity = AlertSeverity.CRITICAL

    return ScopeDriftIndex(
        value=current,
        severity=severity,
        trend=trend,
        sprint_change=sprint_change
    )


@app.get("/api/alerts", tags=["alerts"])
async def get_alerts(severity: Optional[str] = None) -> dict:
    """
    Get active scope drift alerts.

    **Product Decision:** We surface alerts immediately instead of burying them
    in a dashboard. This drives action. Alerts are cleared when the PM acknowledges
    them or when scope is brought back under control.

    Args:
        severity: Optional filter (INFO, WARNING, CRITICAL)

    Returns:
        List of active alerts with details
    """
    filtered_alerts = active_alerts

    if severity:
        filtered_alerts = [a for a in active_alerts if a.severity.value == severity]

    return {
        "count": len(filtered_alerts),
        "alerts": [
            {
                "alert_id": a.alert_id,
                "type": a.alert_type.value,
                "severity": a.severity.value,
                "headline": a.headline,
                "body": a.body,
                "details": a.details,
                "recommended_action": a.recommended_action,
                "recommended_owner": a.recommended_owner,
                "business_impact": a.business_impact,
                "created_at": a.created_at.isoformat()
            }
            for a in filtered_alerts
        ]
    }


@app.get("/api/timeline", tags=["timeline"])
async def get_scope_timeline() -> dict:
    """
    Get scope evolution timeline.

    Shows how scope has changed sprint-by-sprint: requirements added, removed,
    estimated timeline impact, and when alerts were triggered.

    **Product Insight:** The timeline is powerful for retros. Teams can see
    exactly when and why their plans went sideways. This drives better decision
    discipline in future projects.

    Returns:
        Timeline of scope changes over time
    """
    if not drift_timeline:
        return {"timeline": [], "summary": {}}

    timeline_entries: List[dict] = []
    baseline_count = drift_timeline[0].baseline_requirements_count

    for i, analysis in enumerate(drift_timeline):
        sprint_num = i + 1
        entry = {
            "sprint": f"Sprint {sprint_num}",
            "date": analysis.date.isoformat(),
            "requirement_count": analysis.baseline_requirements_count + analysis.creep_tickets,
            "new_additions": analysis.creep_tickets,
            "removals": 0,  # Scope rarely shrinks
            "scope_drift_index": analysis.scope_drift_index,
            "status": "On track" if analysis.scope_drift_index < 15 else (
                "Warning" if analysis.scope_drift_index < 30 else "Critical"
            ),
            "alert_triggered": analysis.severity != AlertSeverity.INFO
        }
        timeline_entries.append(entry)

    # Compute summary statistics
    total_additions = sum(e["new_additions"] for e in timeline_entries)
    growth_percentage = (total_additions / baseline_count * 100) if baseline_count > 0 else 0

    return {
        "timeline": timeline_entries,
        "summary": {
            "baseline_scope": baseline_count,
            "current_scope": baseline_count + total_additions,
            "total_additions": total_additions,
            "growth_percentage": growth_percentage,
            "trend": "Accelerating creep" if growth_percentage > 50 else "Manageable creep" if growth_percentage > 20 else "Minimal creep",
            "recommendation": "Implement scope freeze" if growth_percentage > 50 else "Monitor closely"
        }
    }


@app.get("/api/recommendations", tags=["recommendations"])
async def get_recommendations() -> dict:
    """
    Get prioritized recommendations based on latest analysis.

    **Product Decision:** We surface top recommendations first. PMs should be
    able to act on #1 in 5 minutes, which removes analysis paralysis.

    Returns:
        Prioritized list of actions
    """
    if not drift_timeline:
        return {"recommendations": [], "message": "No analysis available yet"}

    latest_analysis = drift_timeline[-1]

    return {
        "analysis_date": latest_analysis.date.isoformat(),
        "scope_drift_index": latest_analysis.scope_drift_index,
        "executive_summary": (
            f"Scope Drift Index: {latest_analysis.scope_drift_index:.0f}/100. "
            f"{latest_analysis.creep_tickets} out-of-scope tickets detected. "
            f"Projected timeline slip: {latest_analysis.timeline_impact.slippage_days if latest_analysis.timeline_impact else '?'} days."
        ),
        "recommendations": [
            {
                "priority": rec.priority,
                "action": rec.action,
                "owner": rec.owner,
                "estimated_impact": rec.estimated_impact,
                "confidence": rec.confidence
            }
            for rec in latest_analysis.recommendations
        ]
    }


@app.post("/api/acknowledge-alert/{alert_id}", tags=["alerts"])
async def acknowledge_alert(alert_id: str) -> dict:
    """
    Acknowledge an alert (mark as reviewed by PM).

    Args:
        alert_id: The alert ID to acknowledge

    Returns:
        Confirmation
    """
    for alert in active_alerts:
        if alert.alert_id == alert_id:
            alert.created_at = datetime.utcnow()  # Update timestamp
            return {"success": True, "message": f"Alert {alert_id} acknowledged"}

    raise HTTPException(status_code=404, detail=f"Alert {alert_id} not found")


@app.post("/api/reset", tags=["debug"])
async def reset_engine() -> dict:
    """
    Reset the engine (clear baseline, history, alerts).

    **WARNING:** This is a debug endpoint. Only use for testing.
    """
    drift_engine.reset_baseline()
    active_alerts.clear()
    drift_timeline.clear()

    return {
        "success": True,
        "message": "Engine reset. Call /api/baseline to start new analysis."
    }


@app.get("/api/health", tags=["health"])
async def health_check() -> dict:
    """Health check endpoint."""
    return {
        "status": "healthy",
        "baseline_set": drift_engine.baseline_prd is not None,
        "analyses_count": len(drift_timeline),
        "alerts_count": len(active_alerts)
    }


# OpenAPI/Swagger documentation
@app.get("/docs", tags=["docs"])
async def docs_redirect():
    """Redirect to Swagger UI."""
    return {"docs": "Available at /docs"}
