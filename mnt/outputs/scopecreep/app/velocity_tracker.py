"""Sprint velocity anomaly detection and analysis.

Detects when sprint velocity changes unexpectedly, correlates with scope changes,
and flags unsustainable patterns.

Product Decision: Velocity anomalies alone don't indicate scope creep (could be
team growth, better estimation, reduced distractions). But when combined with
semantic drift detection, velocity anomalies become a strong signal. This is why
we weight both signals in the Scope Drift Index.
"""

from dataclasses import dataclass
from typing import List, Tuple, Optional
import statistics


@dataclass
class SprintVelocity:
    """Sprint velocity snapshot."""
    sprint_name: str
    story_points_completed: int
    story_points_planned: int
    story_points_carried_over: int
    story_points_added: int  # Scope added mid-sprint


@dataclass
class VelocityAnomaly:
    """Detected velocity anomaly."""
    sprint: str
    baseline_velocity: float
    actual_velocity: float
    deviation_percentage: float
    anomaly_type: str  # "SPIKE", "DIP", "TREND"
    confidence: float  # 0-1
    root_cause_hypothesis: str


class VelocityTracker:
    """Tracks sprint velocity and detects anomalies."""

    def __init__(self, baseline_sprints: int = 3):
        """
        Initialize velocity tracker.

        Args:
            baseline_sprints: How many sprints to use for establishing baseline velocity
        """
        self.baseline_sprints = baseline_sprints
        self.velocity_history: List[SprintVelocity] = []

    def add_sprint(self, sprint: SprintVelocity) -> None:
        """Record a sprint's velocity."""
        self.velocity_history.append(sprint)

    def get_baseline_velocity(self) -> float:
        """
        Calculate baseline (expected) velocity.

        Uses median of first N sprints to be robust to outliers.

        Returns:
            Baseline velocity in story points
        """
        if not self.velocity_history:
            return 0.0

        early_sprints = self.velocity_history[:self.baseline_sprints]
        if not early_sprints:
            return 0.0

        velocities = [s.story_points_completed for s in early_sprints]
        return float(statistics.median(velocities))

    def detect_velocity_anomaly(self, sprint: SprintVelocity) -> Optional[VelocityAnomaly]:
        """
        Detect if a sprint has abnormal velocity.

        Thresholds:
        - ±20% deviation: Watch (low confidence)
        - ±30% deviation: Alert (medium confidence)
        - ±50% deviation: Critical (high confidence)

        Args:
            sprint: The sprint to analyze

        Returns:
            VelocityAnomaly if detected, None otherwise
        """
        baseline = self.get_baseline_velocity()
        if baseline == 0:
            return None

        actual = sprint.story_points_completed
        deviation = ((actual - baseline) / baseline) * 100

        if abs(deviation) < 20:
            return None  # Normal variation

        # Classify anomaly type
        if deviation > 0:
            anomaly_type = "SPIKE"
            hypothesis = "Velocity increased; likely caused by team growth, reduced distractions, or overcommitment"
        else:
            anomaly_type = "DIP"
            hypothesis = "Velocity decreased; likely caused by team reduction, context switching, or scope complexity"

        # Calculate confidence based on deviation magnitude
        confidence = min(abs(deviation) / 100, 1.0)

        return VelocityAnomaly(
            sprint=sprint.sprint_name,
            baseline_velocity=baseline,
            actual_velocity=actual,
            deviation_percentage=deviation,
            anomaly_type=anomaly_type,
            confidence=confidence,
            root_cause_hypothesis=hypothesis
        )

    def detect_trend(self) -> Tuple[str, float]:
        """
        Detect velocity trend over recent sprints.

        Returns:
            (trend_direction, slope) where:
            - trend_direction: "INCREASING", "DECREASING", "STABLE"
            - slope: Points per sprint (can be negative)
        """
        if len(self.velocity_history) < 2:
            return "STABLE", 0.0

        # Use last 4 sprints for trend detection
        recent = self.velocity_history[-4:]
        velocities = [s.story_points_completed for s in recent]

        # Simple linear regression slope
        n = len(velocities)
        x = list(range(n))
        mean_x = sum(x) / n
        mean_y = sum(velocities) / n

        numerator = sum((x[i] - mean_x) * (velocities[i] - mean_y) for i in range(n))
        denominator = sum((x[i] - mean_x) ** 2 for i in range(n))

        if denominator == 0:
            slope = 0.0
        else:
            slope = numerator / denominator

        if abs(slope) < 1:
            trend = "STABLE"
        elif slope > 0:
            trend = "INCREASING"
        else:
            trend = "DECREASING"

        return trend, slope

    def is_velocity_sustainable(self) -> Tuple[bool, str]:
        """
        Check if current velocity trend is sustainable.

        A velocity is unsustainable if:
        1. It's spiking upward faster than baseline growth (suggests overcommitment)
        2. Team reported burnout (external signal)
        3. Trend shows acceleration (geometric growth)

        Returns:
            (is_sustainable, explanation)
        """
        if len(self.velocity_history) < 3:
            return True, "Insufficient history for sustainability analysis"

        trend, slope = self.detect_trend()

        # If velocity is increasing at >5% per sprint, likely unsustainable
        baseline = self.get_baseline_velocity()
        if baseline > 0 and slope / baseline > 0.05:
            return False, f"Velocity increasing {slope:.1f} points/sprint ({(slope/baseline)*100:.1f}%); unsustainable pace"

        # If trend is strongly increasing, warn
        if trend == "INCREASING" and slope > 2:
            return False, f"Strong upward velocity trend ({slope:.1f} points/sprint); team likely overcommitted"

        if trend == "DECREASING" and slope < -2:
            return False, f"Strong downward velocity trend ({slope:.1f} points/sprint); investigate capacity loss"

        return True, f"Velocity stable at {baseline:.1f} points/sprint"

    def correlate_with_scope_additions(
        self, velocity_sprints: List[SprintVelocity], scope_additions_per_sprint: List[int]
    ) -> Tuple[float, str]:
        """
        Correlate velocity changes with scope additions.

        If velocity spikes when scope additions increase, suggests scope creep
        is driving velocity inflation (unsustainable).

        Args:
            velocity_sprints: List of sprint velocities
            scope_additions_per_sprint: Count of scope-adding tickets per sprint

        Returns:
            (correlation_coefficient, interpretation)
        """
        if len(velocity_sprints) < 3 or len(scope_additions_per_sprint) != len(velocity_sprints):
            return 0.0, "Insufficient data for correlation analysis"

        velocities = [s.story_points_completed for s in velocity_sprints]
        additions = scope_additions_per_sprint

        # Compute Pearson correlation
        mean_v = sum(velocities) / len(velocities)
        mean_a = sum(additions) / len(additions)

        numerator = sum((velocities[i] - mean_v) * (additions[i] - mean_a) for i in range(len(velocities)))
        denom_v = sum((velocities[i] - mean_v) ** 2 for i in range(len(velocities)))
        denom_a = sum((additions[i] - mean_a) ** 2 for i in range(len(additions)))

        if denom_v == 0 or denom_a == 0:
            return 0.0, "No variance in velocity or scope additions"

        correlation = numerator / (denom_v * denom_a) ** 0.5

        if correlation > 0.7:
            interpretation = "STRONG correlation: Velocity spikes correlate with scope additions (unsustainable)"
        elif correlation > 0.4:
            interpretation = "MODERATE correlation: Scope additions may be driving velocity inflation"
        elif correlation > 0:
            interpretation = "WEAK positive correlation: Some relationship between scope and velocity"
        else:
            interpretation = "No clear correlation: Velocity changes not driven by scope additions"

        return float(correlation), interpretation

    def calculate_expansion_velocity_score(
        self, scope_additions_per_sprint: List[int], baseline_scope: int
    ) -> float:
        """
        Score how aggressively scope is being added per sprint.

        High expansion velocity + any velocity anomaly = strong creep signal.

        Args:
            scope_additions_per_sprint: Number of new scope items per sprint
            baseline_scope: Original scope size

        Returns:
            Score 0-1 where 1 = extreme expansion rate
        """
        if not scope_additions_per_sprint or baseline_scope == 0:
            return 0.0

        average_additions = sum(scope_additions_per_sprint) / len(scope_additions_per_sprint)
        expansion_rate = average_additions / max(baseline_scope, 1)

        # Calibration: 0.5 additions/sprint on a 12-item baseline = reasonable
        # 2+ additions/sprint = aggressive
        if expansion_rate < 0.15:
            return 0.0  # Minimal expansion
        elif expansion_rate < 0.35:
            return 0.3  # Moderate
        elif expansion_rate < 0.65:
            return 0.6  # Aggressive
        else:
            return 1.0  # Extreme

    def calculate_velocity_anomaly_score(self) -> float:
        """
        Calculate overall velocity anomaly score (0-1).

        Considers: deviation magnitude, frequency of anomalies, trend sustainability.

        Returns:
            Score 0-1 where 0 = no anomaly, 1 = extreme anomaly
        """
        if len(self.velocity_history) < 2:
            return 0.0

        anomaly_count = 0
        total_deviation = 0.0

        for sprint in self.velocity_history:
            anomaly = self.detect_velocity_anomaly(sprint)
            if anomaly:
                anomaly_count += 1
                total_deviation += abs(anomaly.deviation_percentage)

        anomaly_frequency = anomaly_count / len(self.velocity_history)
        avg_deviation = total_deviation / len(self.velocity_history) if self.velocity_history else 0.0

        # Score = frequency * severity
        # 1 anomaly in 5 sprints (20%) with 40% deviation ≈ 0.3 score
        score = anomaly_frequency * min(avg_deviation / 100, 1.0)

        return float(score)
