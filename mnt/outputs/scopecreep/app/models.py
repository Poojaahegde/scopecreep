"""Pydantic models for ScopeCreep API."""

from datetime import datetime
from typing import List, Optional
from enum import Enum
from pydantic import BaseModel, Field


class DriftCategory(str, Enum):
    """Classification of scope drift types."""
    FEATURE_EXPANSION = "feature_expansion"
    GOLD_PLATING = "gold_plating"
    TECHNICAL_SCOPE_INCREASE = "technical_scope_increase"
    PRIORITY_SHIFT = "priority_shift"


class AlertSeverity(str, Enum):
    """Alert severity levels."""
    INFO = "INFO"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


class Requirement(BaseModel):
    """A single requirement from the PRD."""
    id: str
    description: str
    category: Optional[str] = None
    priority: Optional[str] = None
    acceptance_criteria: Optional[List[str]] = None


class PRD(BaseModel):
    """Product Requirements Document (baseline)."""
    id: str = Field(default="prd-001", description="Unique identifier")
    name: str = Field(description="Project name")
    description: str = Field(description="Project description")
    created_date: datetime = Field(default_factory=datetime.utcnow)
    requirements: List[Requirement] = Field(description="List of baseline requirements")

    class Config:
        json_schema_extra = {
            "example": {
                "id": "prd-001",
                "name": "Team Collaboration Platform",
                "description": "Real-time team communication and file sharing",
                "requirements": [
                    {
                        "id": "req-001",
                        "description": "Real-time document co-editing with presence indicators"
                    }
                ]
            }
        }


class Ticket(BaseModel):
    """A work item (Jira ticket, Linear issue, etc.)."""
    id: str
    title: str
    description: Optional[str] = None
    sprint: Optional[str] = None
    story_points: Optional[int] = None
    status: str = "TODO"
    labels: List[str] = []
    created_date: datetime = Field(default_factory=datetime.utcnow)
    is_original_scope: bool = Field(default=False, description="Is this ticket in the original PRD?")
    assignee: Optional[str] = None

    class Config:
        json_schema_extra = {
            "example": {
                "id": "JIRA-123",
                "title": "Implement real-time editing",
                "description": "Add live cursor tracking",
                "sprint": "Sprint 5",
                "story_points": 8,
                "status": "IN_PROGRESS",
                "labels": ["backend", "core-feature"],
                "is_original_scope": True
            }
        }


class DriftAnalysis(BaseModel):
    """Result of analyzing scope drift."""
    report_id: str
    date: datetime = Field(default_factory=datetime.utcnow)
    scope_drift_index: float = Field(ge=0, le=100, description="0-100 scope drift score")
    severity: AlertSeverity
    baseline_requirements_count: int
    current_tickets_count: int
    aligned_tickets: int
    creep_tickets: int
    creep_percentage: float
    semantic_drift_score: float = Field(ge=0, le=1)
    velocity_anomaly_score: float = Field(ge=0, le=1)
    expansion_velocity_score: float = Field(ge=0, le=1)
    priority_shift_score: float = Field(ge=0, le=1)
    detected_drifts: List["DriftItem"] = []
    velocity_anomaly: Optional["VelocityAnomaly"] = None
    timeline_impact: Optional["TimelineImpact"] = None
    recommendations: List["Recommendation"] = []


class DriftItem(BaseModel):
    """A detected scope drift."""
    category: DriftCategory
    severity: AlertSeverity
    description: str
    original_requirement: Optional[str] = None
    detected_change: Optional[str] = None
    similarity_score: float = Field(ge=0, le=1, description="Semantic similarity to original")
    recommendation: Optional[str] = None
    impact: Optional[str] = None


class VelocityAnomaly(BaseModel):
    """Velocity anomaly detection result."""
    baseline_velocity: float
    recent_velocity: float
    anomaly_percentage: float
    trend: str
    sprints_analyzed: int = 3


class TimelineImpact(BaseModel):
    """Projected timeline impact of scope drift."""
    original_estimate_days: int
    revised_estimate_days: int
    slippage_days: int
    confidence: float = Field(ge=0, le=1)


class Recommendation(BaseModel):
    """Action recommendation for PM."""
    priority: int = Field(ge=1, le=5, description="1=highest, 5=lowest")
    action: str
    owner: str = Field(description="Who should own this action")
    estimated_impact: str = Field(description="Sprint savings, timeline impact, etc.")
    confidence: float = Field(ge=0, le=1, default=0.8)


class Alert(BaseModel):
    """Real-time alert about scope changes."""
    alert_id: str
    date: datetime = Field(default_factory=datetime.utcnow)
    type: str = Field(description="VELOCITY_ANOMALY, FEATURE_EXPANSION, etc.")
    severity: AlertSeverity
    headline: str
    details: dict = Field(description="Alert-specific details")
    recommended_action: Optional[str] = None
    acknowledged: bool = False
    acknowledged_date: Optional[datetime] = None


class ScopeDriftIndex(BaseModel):
    """Current scope drift index snapshot."""
    value: float = Field(ge=0, le=100)
    severity: AlertSeverity
    last_updated: datetime = Field(default_factory=datetime.utcnow)
    trend: str = Field(description="IMPROVING, STABLE, or DEGRADING")
    sprint_change: float = Field(description="Change since last sprint, in percentage points")


class TimelineEntry(BaseModel):
    """A point in the scope evolution timeline."""
    sprint: str
    date: datetime
    requirement_count: int
    new_additions: int
    removals: int
    scope_drift_index: float
    status: str
    added_features: List[str] = []
    alert_triggered: bool = False


class ScopeTimeline(BaseModel):
    """Historical scope evolution."""
    timeline_id: str
    project: str
    baseline_date: datetime
    baseline_scope: int
    data: List[TimelineEntry]
    summary: dict = Field(description="Aggregate statistics")


class AnalysisRequest(BaseModel):
    """Request to analyze scope drift."""
    tickets: List[Ticket]
    sprint_name: Optional[str] = None
    include_velocity_analysis: bool = True


class BaselineRequest(BaseModel):
    """Request to set a baseline PRD."""
    prd: PRD


class AnalysisResponse(BaseModel):
    """Response from analysis endpoint."""
    success: bool
    analysis: Optional[DriftAnalysis] = None
    error: Optional[str] = None
