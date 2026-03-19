"""Core drift detection engine.

This is the heart of ScopeCreep. It orchestrates semantic analysis, velocity tracking,
and alert generation to produce a unified Scope Drift Index and actionable insights.

Product Design Decision: We separate concerns (semantic analysis, velocity, alerts)
into different modules, but the drift engine coordinates them. This allows:
1. Testing individual components independently
2. Swapping out algorithms (e.g., embeddings for TF-IDF) without breaking the whole system
3. Clear separation between "what happened" (analysis) and "what to do" (recommendations)
"""

from typing import List, Optional, Dict, Tuple
from datetime import datetime
import uuid

from app.models import (
    PRD, Ticket, DriftAnalysis, DriftItem, DriftCategory, AlertSeverity,
    Requirement, VelocityAnomaly, TimelineImpact, Recommendation
)
from app.semantic_analyzer import SemanticAnalyzer, calculate_semantic_drift_score
from app.velocity_tracker import VelocityTracker, SprintVelocity
from app.alert_system import AlertGenerator, RecommendationEngine


class DriftEngine:
    """Main orchestrator for scope drift detection."""

    def __init__(self):
        """Initialize the drift detection engine."""
        self.semantic_analyzer = SemanticAnalyzer(similarity_threshold=0.45)
        self.velocity_tracker = VelocityTracker(baseline_sprints=3)
        self.baseline_prd: Optional[PRD] = None
        self.analysis_history: List[DriftAnalysis] = []

    def set_baseline(self, prd: PRD) -> None:
        """
        Set the baseline PRD (original scope).

        This should be called once when setting up ScopeCreep for a project.

        Args:
            prd: The original Product Requirements Document

        Raises:
            ValueError: If PRD has no requirements
        """
        if not prd.requirements:
            raise ValueError("PRD must contain at least one requirement")

        self.baseline_prd = prd

        # Extract requirement texts and fit the semantic analyzer
        requirement_texts = [req.description for req in prd.requirements]
        self.semantic_analyzer.fit_requirements(requirement_texts)

    def analyze(
        self,
        tickets: List[Ticket],
        sprint_name: Optional[str] = None
    ) -> DriftAnalysis:
        """
        Analyze tickets for scope drift against the baseline PRD.

        This is the main analysis endpoint. It:
        1. Compares each ticket to baseline requirements using semantic analysis
        2. Classifies drift type (expansion, gold-plating, technical scope, priority shift)
        3. Tracks velocity anomalies (if enabled)
        4. Generates a composite Scope Drift Index (0-100)
        5. Creates alerts and recommendations

        Args:
            tickets: List of current work items (Jira tickets, issues, etc.)
            sprint_name: Optional sprint name for tracking

        Returns:
            DriftAnalysis object with full drift report

        Raises:
            ValueError: If baseline not set
        """
        if not self.baseline_prd:
            raise ValueError("Must call set_baseline() before analyzing")

        # Count baseline requirements
        baseline_count = len(self.baseline_prd.requirements)

        # Separate original scope from new scope
        original_scope_tickets = [t for t in tickets if t.is_original_scope]
        new_scope_tickets = [t for t in tickets if not t.is_original_scope]

        # Semantic analysis: Compare new tickets to baseline
        aligned_count = 0
        creep_count = len(new_scope_tickets)
        ticket_similarities: List[float] = []
        drift_items: List[DriftItem] = []

        for ticket in new_scope_tickets:
            ticket_text = f"{ticket.title} {ticket.description or ''}"
            similarity, interpretation, _ = self.semantic_analyzer.compare_ticket_to_requirements(ticket_text)
            ticket_similarities.append(similarity)

            # High similarity = aligned, low = creep
            if similarity >= 0.45:
                aligned_count += 1

                # Check for gold-plating
                baseline_req = self.baseline_prd.requirements[0]  # Find best match
                is_gold_plating, confidence = self.semantic_analyzer.detect_gold_plating(
                    ticket_text, baseline_req.description
                )

                if is_gold_plating and confidence > 0.6:
                    new_atoms = self.semantic_analyzer.find_new_atoms(
                        baseline_req.description, ticket_text
                    )
                    drift_items.append(DriftItem(
                        category=DriftCategory.GOLD_PLATING,
                        severity=AlertSeverity.WARNING,
                        description=f"Feature over-engineered: {ticket.title}",
                        original_requirement=baseline_req.description,
                        detected_change=", ".join(new_atoms),
                        similarity_score=similarity,
                        recommendation="Simplify to MVP scope",
                        impact="1+ sprint of unnecessary effort"
                    ))
            else:
                # Low similarity = new scope (expansion)
                drift_items.append(DriftItem(
                    category=DriftCategory.FEATURE_EXPANSION,
                    severity=AlertSeverity.WARNING if creep_count < 5 else AlertSeverity.CRITICAL,
                    description=f"New feature not in baseline: {ticket.title}",
                    detected_change=ticket.description or "",
                    similarity_score=similarity,
                    recommendation="Defer to v2.0 or negotiate scope",
                    impact=f"{ticket.story_points or 3} story points out of scope"
                ))

        # Calculate semantic drift score
        average_similarity = sum(ticket_similarities) / len(ticket_similarities) if ticket_similarities else 1.0
        semantic_drift_score = calculate_semantic_drift_score(aligned_count, creep_count, average_similarity)

        # Velocity analysis (if we have sprint data)
        velocity_anomaly_result: Optional[VelocityAnomaly] = None
        velocity_anomaly_score = 0.0
        expansion_velocity_score = 0.0

        if original_scope_tickets:
            total_points_original = sum(t.story_points or 0 for t in original_scope_tickets)
            total_points_new = sum(t.story_points or 0 for t in new_scope_tickets)

            if total_points_original > 0:
                expansion_velocity_score = min(total_points_new / total_points_original, 1.0)

        # Velocity anomaly from tracker
        velocity_anomaly_score = self.velocity_tracker.calculate_velocity_anomaly_score()

        # Timeline impact estimation
        total_story_points_creep = sum(t.story_points or 3 for t in new_scope_tickets)
        total_story_points_original = sum(t.story_points or 0 for t in original_scope_tickets)
        baseline_velocity = self.velocity_tracker.get_baseline_velocity() or 40

        if baseline_velocity > 0 and total_story_points_original > 0:
            original_sprints = total_story_points_original / baseline_velocity
            revised_sprints = (total_story_points_original + total_story_points_creep) / baseline_velocity
            timeline_impact = TimelineImpact(
                original_estimate_days=int(original_sprints * 10),  # 10 days per sprint
                revised_estimate_days=int(revised_sprints * 10),
                slippage_days=int((revised_sprints - original_sprints) * 10),
                confidence=0.75
            )
        else:
            timeline_impact = None

        # Priority shift detection (heuristic: labels changing)
        priority_shift_score = 0.0
        original_labels = set()
        new_labels = set()
        for t in original_scope_tickets:
            original_labels.update(t.labels)
        for t in new_scope_tickets:
            new_labels.update(t.labels)
        if len(new_labels - original_labels) > 2:
            priority_shift_score = 0.3

        # Compute composite Scope Drift Index (0-100)
        # Weighted average of signals
        scope_drift_index = (
            0.40 * semantic_drift_score * 100 +
            0.25 * velocity_anomaly_score * 100 +
            0.20 * expansion_velocity_score * 100 +
            0.15 * priority_shift_score * 100
        )
        scope_drift_index = float(min(max(scope_drift_index, 0), 100))

        # Determine severity
        if scope_drift_index < 10:
            severity = AlertSeverity.INFO
        elif scope_drift_index < 25:
            severity = AlertSeverity.WARNING
        else:
            severity = AlertSeverity.CRITICAL

        # Creep percentage
        creep_percentage = (creep_count / len(tickets) * 100) if tickets else 0

        # Generate recommendations
        recommendations = RecommendationEngine.generate_recommendations(
            scope_drift_index=scope_drift_index,
            creep_tickets_count=creep_count,
            velocity_anomaly_score=velocity_anomaly_score,
            expansion_velocity_score=expansion_velocity_score
        )

        # Build analysis result
        analysis = DriftAnalysis(
            report_id=f"drift-{datetime.utcnow().isoformat()}-{str(uuid.uuid4())[:8]}",
            date=datetime.utcnow(),
            scope_drift_index=scope_drift_index,
            severity=severity,
            baseline_requirements_count=baseline_count,
            current_tickets_count=len(tickets),
            aligned_tickets=aligned_count,
            creep_tickets=creep_count,
            creep_percentage=creep_percentage,
            semantic_drift_score=semantic_drift_score,
            velocity_anomaly_score=velocity_anomaly_score,
            expansion_velocity_score=expansion_velocity_score,
            priority_shift_score=priority_shift_score,
            detected_drifts=drift_items,
            velocity_anomaly=velocity_anomaly_result,
            timeline_impact=timeline_impact,
            recommendations=[
                Recommendation(
                    priority=rec.priority,
                    action=rec.action,
                    owner=rec.owner,
                    estimated_impact=rec.impact,
                    confidence=rec.confidence
                )
                for rec in recommendations
            ]
        )

        # Store in history
        self.analysis_history.append(analysis)

        return analysis

    def get_current_drift_index(self) -> float:
        """
        Get the most recent scope drift index value.

        Returns:
            Drift index (0-100), or 0 if no analysis has been run
        """
        if not self.analysis_history:
            return 0.0
        return self.analysis_history[-1].scope_drift_index

    def get_analysis_history(self) -> List[DriftAnalysis]:
        """Get all analysis reports."""
        return self.analysis_history

    def estimate_timeline_impact(
        self,
        original_estimated_sprints: int,
        current_creep_percentage: float,
        baseline_velocity: float = 40.0
    ) -> Dict[str, int]:
        """
        Estimate timeline impact of current scope creep.

        Simple model: Each 1% of scope creep adds ~0.7% to timeline
        (accounting for diminishing returns and planning buffer)

        Args:
            original_estimated_sprints: How many sprints was originally planned
            current_creep_percentage: Percentage of work that's out of scope
            baseline_velocity: Story points per sprint

        Returns:
            Dict with original_days, revised_days, slippage_days
        """
        original_days = original_estimated_sprints * 10
        slippage_days = int(original_days * current_creep_percentage * 0.007)  # 0.7% per 1% creep
        revised_days = original_days + slippage_days

        return {
            "original_days": original_days,
            "revised_days": revised_days,
            "slippage_days": slippage_days
        }

    def reset_baseline(self) -> None:
        """Clear the baseline and analysis history (useful for testing/resetting)."""
        self.baseline_prd = None
        self.semantic_analyzer = SemanticAnalyzer()
        self.velocity_tracker = VelocityTracker()
        self.analysis_history = []
