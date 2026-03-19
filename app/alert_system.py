"""Alert generation and recommendation engine.

Converts drift detection signals into actionable alerts and recommendations
that PMs can use to manage scope.

Product Decision: We generate both alerts (what's happening) and recommendations
(what to do). Alerts without recommendations are noise. Recommendations without
severity are ignored. We combine both to drive action.
"""

from datetime import datetime
from typing import List, Optional
from enum import Enum
from dataclasses import dataclass


class AlertType(str, Enum):
    """Types of alerts ScopeCreep generates."""
    SCOPE_EXPANSION = "SCOPE_EXPANSION"
    VELOCITY_ANOMALY = "VELOCITY_ANOMALY"
    GOLD_PLATING = "GOLD_PLATING"
    UNSUSTAINABLE_TREND = "UNSUSTAINABLE_TREND"
    PRIORITY_SHIFT = "PRIORITY_SHIFT"


class AlertSeverity(str, Enum):
    """Alert severity levels."""
    INFO = "INFO"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


@dataclass
class Alert:
    """An alert about scope changes."""
    alert_id: str
    alert_type: AlertType
    severity: AlertSeverity
    headline: str
    body: str
    details: dict
    recommended_action: Optional[str]
    recommended_owner: Optional[str]
    business_impact: Optional[str]
    created_at: datetime


@dataclass
class Recommendation:
    """An actionable recommendation."""
    priority: int  # 1=highest, 5=lowest
    action: str
    owner: str  # Who should own this decision
    impact: str  # What happens if we do this
    effort: str  # How hard is it (e.g., "2 sprints")
    confidence: float  # 0-1, how confident are we


class AlertGenerator:
    """Generates alerts based on drift detection results."""

    @staticmethod
    def create_scope_expansion_alert(
        new_features_count: int,
        total_points: int,
        creep_percentage: float
    ) -> Alert:
        """
        Create alert for feature expansion (new scope not in baseline).

        Args:
            new_features_count: Number of new features detected
            total_points: Total story points in new features
            creep_percentage: Percentage of work devoted to creep

        Returns:
            Alert object
        """
        if creep_percentage < 5:
            severity = AlertSeverity.INFO
            headline = f"Minor scope expansion detected ({creep_percentage:.1f}% of work)"
        elif creep_percentage < 15:
            severity = AlertSeverity.WARNING
            headline = f"Scope expansion detected ({creep_percentage:.1f}% of work not in baseline)"
        else:
            severity = AlertSeverity.CRITICAL
            headline = f"Major scope expansion ({creep_percentage:.1f}% of work is out of scope)"

        return Alert(
            alert_id=f"alert-scope-{datetime.utcnow().isoformat()}",
            alert_type=AlertType.SCOPE_EXPANSION,
            severity=severity,
            headline=headline,
            body=f"{new_features_count} new features added, totaling {total_points} story points. "
                 f"These are not in the original PRD and represent scope creep.",
            details={
                "new_features_count": new_features_count,
                "total_points": total_points,
                "creep_percentage": creep_percentage
            },
            recommended_action="Review new features and defer non-critical items to post-launch",
            recommended_owner="Product Manager",
            business_impact=f"Estimated {creep_percentage * 0.7:.0f}% timeline impact if not addressed",
            created_at=datetime.utcnow()
        )

    @staticmethod
    def create_velocity_anomaly_alert(
        baseline_velocity: float,
        recent_velocity: float,
        spike_percentage: float
    ) -> Alert:
        """
        Create alert for velocity anomaly.

        Args:
            baseline_velocity: Expected velocity
            recent_velocity: Actual velocity
            spike_percentage: Deviation percentage

        Returns:
            Alert object
        """
        direction = "spiked" if spike_percentage > 0 else "dropped"

        if abs(spike_percentage) < 20:
            severity = AlertSeverity.INFO
        elif abs(spike_percentage) < 35:
            severity = AlertSeverity.WARNING
        else:
            severity = AlertSeverity.CRITICAL

        return Alert(
            alert_id=f"alert-velocity-{datetime.utcnow().isoformat()}",
            alert_type=AlertType.VELOCITY_ANOMALY,
            severity=severity,
            headline=f"Sprint velocity {direction} {abs(spike_percentage):.0f}%",
            body=f"Baseline velocity: {baseline_velocity:.0f} points. "
                 f"Recent velocity: {recent_velocity:.0f} points. "
                 f"This anomaly may indicate scope changes, team changes, or estimation drift.",
            details={
                "baseline_velocity": baseline_velocity,
                "recent_velocity": recent_velocity,
                "spike_percentage": spike_percentage
            },
            recommended_action="Investigate root cause: Is velocity sustainable? Is scope changing?",
            recommended_owner="Scrum Master / Engineering Manager",
            business_impact="Unsustainable velocity leads to burnout and timeline slip",
            created_at=datetime.utcnow()
        )

    @staticmethod
    def create_gold_plating_alert(
        requirement: str,
        added_scope: List[str]
    ) -> Alert:
        """
        Create alert for gold-plating (over-engineering).

        Args:
            requirement: Original requirement
            added_scope: List of additions

        Returns:
            Alert object
        """
        return Alert(
            alert_id=f"alert-goldplate-{datetime.utcnow().isoformat()}",
            alert_type=AlertType.GOLD_PLATING,
            severity=AlertSeverity.WARNING,
            headline=f"Gold-plating detected: '{requirement}'",
            body=f"This requirement is being over-engineered with additions not in the original spec: "
                 f"{', '.join(added_scope)}",
            details={
                "requirement": requirement,
                "added_scope": added_scope
            },
            recommended_action="Scope down to MVP; defer advanced features to post-launch",
            recommended_owner="Product Manager & Engineering Lead",
            business_impact="Over-engineering can add 30-50% effort with minimal user value",
            created_at=datetime.utcnow()
        )

    @staticmethod
    def create_unsustainable_trend_alert(
        trend: str,
        slope: float,
        sprints_to_burnout: int
    ) -> Alert:
        """
        Create alert for unsustainable velocity trends.

        Args:
            trend: "INCREASING", "DECREASING", etc.
            slope: Points per sprint change
            sprints_to_burnout: Estimated sprints until burnout

        Returns:
            Alert object
        """
        return Alert(
            alert_id=f"alert-trend-{datetime.utcnow().isoformat()}",
            alert_type=AlertType.UNSUSTAINABLE_TREND,
            severity=AlertSeverity.CRITICAL,
            headline=f"Unsustainable velocity trend detected (burnout risk in ~{sprints_to_burnout} sprints)",
            body=f"Velocity is {trend.lower()} at {abs(slope):.1f} points per sprint. "
                 f"If this continues, team capacity will be exhausted, causing burnout and timeline collapse.",
            details={
                "trend": trend,
                "slope": slope,
                "sprints_to_burnout": sprints_to_burnout
            },
            recommended_action="Implement scope freeze immediately. Review and reduce committed work.",
            recommended_owner="VP Engineering / Product Manager",
            business_impact="Team burnout, attrition, and missed deadlines",
            created_at=datetime.utcnow()
        )


class RecommendationEngine:
    """Generates actionable recommendations based on drift analysis."""

    @staticmethod
    def generate_recommendations(
        scope_drift_index: float,
        creep_tickets_count: int,
        velocity_anomaly_score: float,
        expansion_velocity_score: float
    ) -> List[Recommendation]:
        """
        Generate prioritized recommendations.

        Args:
            scope_drift_index: Overall drift score (0-100)
            creep_tickets_count: Number of out-of-scope tickets
            velocity_anomaly_score: Velocity anomaly score (0-1)
            expansion_velocity_score: Expansion velocity score (0-1)

        Returns:
            List of recommendations, prioritized
        """
        recommendations: List[Recommendation] = []

        # Priority 1: If drift is high and expansion is fast, STOP accepting new scope
        if scope_drift_index > 30 and expansion_velocity_score > 0.6:
            recommendations.append(Recommendation(
                priority=1,
                action="IMPLEMENT SCOPE FREEZE: No new features until post-launch",
                owner="VP Engineering",
                impact="Stabilize timeline, reduce burnout risk, allow focus on quality",
                effort="Requires executive decision + stakeholder communication",
                confidence=0.95
            ))

        # Priority 2: If gold-plating is detected, simplify requirements
        if scope_drift_index > 25:
            recommendations.append(Recommendation(
                priority=2,
                action=f"SCOPE DOWN: Defer {min(5, int(creep_tickets_count * 0.4))} non-critical features to v2.0",
                owner="Product Manager",
                impact=f"Save ~{min(creep_tickets_count * 0.4, 10):.0f} story points, reduce timeline slip",
                effort="Requires prioritization discussion with stakeholders",
                confidence=0.85
            ))

        # Priority 3: If velocity is anomalous and unsustainable, reset expectations
        if velocity_anomaly_score > 0.6:
            recommendations.append(Recommendation(
                priority=3,
                action="REVISE ESTIMATES: Update timeline forecast based on sustainable velocity",
                owner="Scrum Master",
                impact="Improve forecast accuracy, reduce surprises at deadline",
                effort="Re-run capacity planning for remaining sprints",
                confidence=0.80
            ))

        # Priority 4: If drift is mild, increase monitoring
        if 10 < scope_drift_index < 25:
            recommendations.append(Recommendation(
                priority=4,
                action="INCREASE MONITORING: Daily scope check-ins; flag new features immediately",
                owner="Scrum Master",
                impact="Catch creep early before it compounds; maintain predictability",
                effort="15 min daily standup addition",
                confidence=0.75
            ))

        # Priority 5: Education / process improvement
        recommendations.append(Recommendation(
            priority=5,
            action="PROCESS: Establish scope gate; require PM approval for scope-altering PRs",
            owner="VP Engineering",
            impact="Prevent future scope creep; establish clear governance",
            effort="1 process definition workshop",
            confidence=0.70
        ))

        return recommendations

    @staticmethod
    def generate_executive_summary(
        scope_drift_index: float,
        slippage_days: int,
        key_actions: List[str]
    ) -> str:
        """
        Generate a one-paragraph executive summary.

        Args:
            scope_drift_index: Current drift index (0-100)
            slippage_days: Projected timeline slip
            key_actions: Top 1-2 recommended actions

        Returns:
            Executive summary string
        """
        if scope_drift_index < 10:
            status = "on track"
        elif scope_drift_index < 25:
            status = "at risk"
        else:
            status = "critical"

        summary = (
            f"Project status: {status.upper()}. Scope Drift Index is {scope_drift_index:.0f}/100. "
            f"Projected timeline slip: {slippage_days} days. "
            f"Immediate action: {key_actions[0] if key_actions else 'Monitor scope closely'}. "
        )

        if len(key_actions) > 1:
            summary += f"Secondary action: {key_actions[1]}."

        return summary
