"""Unit tests for the drift detection engine."""

import pytest
from datetime import datetime
from app.models import PRD, Requirement, Ticket, DriftCategory, AlertSeverity
from app.drift_engine import DriftEngine
from app.semantic_analyzer import SemanticAnalyzer


class TestSemanticAnalyzer:
    """Test semantic similarity analysis."""

    def test_fit_requirements(self):
        """Test fitting the TF-IDF vectorizer on requirements."""
        analyzer = SemanticAnalyzer()
        requirements = [
            "Real-time document editing",
            "File sharing with versioning",
            "Channel-based messaging"
        ]
        analyzer.fit_requirements(requirements)
        assert analyzer.requirement_vectors is not None
        assert analyzer.requirement_texts == [r.lower() for r in requirements]

    def test_high_similarity_aligned_ticket(self):
        """Test that aligned tickets show high similarity."""
        analyzer = SemanticAnalyzer()
        baseline = ["Real-time document co-editing with presence indicators"]
        analyzer.fit_requirements(baseline)

        # Ticket closely matching baseline
        ticket = "Implement real-time editing and presence indicators"
        similarity, interpretation, _ = analyzer.compare_ticket_to_requirements(ticket)

        assert similarity > 0.60, "Aligned ticket should have high similarity"
        assert "ALIGNED" in interpretation or "POSSIBLY_ALIGNED" in interpretation

    def test_low_similarity_new_scope(self):
        """Test that out-of-scope tickets show low similarity."""
        analyzer = SemanticAnalyzer()
        baseline = ["Real-time document editing"]
        analyzer.fit_requirements(baseline)

        # Ticket completely unrelated to baseline
        ticket = "Build iOS native app with feature parity"
        similarity, interpretation, _ = analyzer.compare_ticket_to_requirements(ticket)

        assert similarity < 0.45, "Out-of-scope ticket should have low similarity"
        assert "NEW_SCOPE" in interpretation

    def test_batch_compare_tickets(self):
        """Test batch comparison of multiple tickets."""
        analyzer = SemanticAnalyzer()
        baseline = [
            "Document editing",
            "File sharing",
            "Messaging"
        ]
        analyzer.fit_requirements(baseline)

        tickets = [
            "Implement document editing feature",
            "Mobile app development",
            "Add file upload functionality"
        ]

        results = analyzer.batch_compare_tickets(tickets)
        assert len(results) == 3
        assert all(isinstance(r, tuple) and len(r) == 3 for r in results)

    def test_detect_gold_plating(self):
        """Test detection of gold-plating (over-engineering)."""
        analyzer = SemanticAnalyzer()
        baseline = ["File sharing with version history"]
        analyzer.fit_requirements(baseline)

        # Over-engineered: similar to baseline but much more complex
        ticket = "Implement file sharing with version history, side-by-side diff, semantic conflict resolution, and AI-powered merge suggestions"

        is_gold_plating, confidence = analyzer.detect_gold_plating(
            ticket,
            baseline[0]
        )

        # Gold-plating detection is heuristic-based
        assert isinstance(is_gold_plating, bool)
        assert 0 <= confidence <= 1

    def test_extract_scope_atoms(self):
        """Test extraction of atomic requirements."""
        analyzer = SemanticAnalyzer()

        text = "Real-time document co-editing with presence indicators and conflict resolution"
        atoms = analyzer.extract_scope_atoms(text)

        assert len(atoms) >= 2
        assert any("real-time" in atom or "editing" in atom for atom in atoms)

    def test_find_new_atoms(self):
        """Test finding new atoms (scope expansion)."""
        analyzer = SemanticAnalyzer()

        baseline = "File sharing with version history"
        current = "File sharing with version history and AI-powered semantic diff"

        new_atoms = analyzer.find_new_atoms(baseline, current)

        assert len(new_atoms) > 0
        assert any("ai" in atom.lower() or "semantic" in atom.lower() for atom in new_atoms)


class TestDriftEngine:
    """Test the main drift detection engine."""

    @pytest.fixture
    def engine_with_baseline(self):
        """Create an engine with a baseline PRD."""
        engine = DriftEngine()

        prd = PRD(
            id="prd-test",
            name="Test Platform",
            description="A test platform",
            requirements=[
                Requirement(
                    id="req-001",
                    description="Real-time document co-editing"
                ),
                Requirement(
                    id="req-002",
                    description="File sharing with version history"
                ),
                Requirement(
                    id="req-003",
                    description="Channel-based messaging"
                )
            ]
        )

        engine.set_baseline(prd)
        return engine

    def test_set_baseline(self, engine_with_baseline):
        """Test setting a baseline PRD."""
        engine = engine_with_baseline
        assert engine.baseline_prd is not None
        assert len(engine.baseline_prd.requirements) == 3

    def test_set_baseline_raises_on_empty(self):
        """Test that setting empty baseline raises error."""
        engine = DriftEngine()
        prd = PRD(
            id="prd-empty",
            name="Empty",
            description="Empty",
            requirements=[]
        )

        with pytest.raises(ValueError):
            engine.set_baseline(prd)

    def test_analyze_no_drift(self, engine_with_baseline):
        """Test analysis with all aligned tickets (no drift)."""
        engine = engine_with_baseline

        tickets = [
            Ticket(
                id="JIRA-1",
                title="Implement real-time document editing",
                description="Add websocket sync",
                is_original_scope=True,
                story_points=8
            ),
            Ticket(
                id="JIRA-2",
                title="Add file version history tracking",
                description="Store previous versions",
                is_original_scope=True,
                story_points=5
            ),
            Ticket(
                id="JIRA-3",
                title="Build channel-based messaging UI",
                description="Implement channel creation and messaging",
                is_original_scope=True,
                story_points=8
            )
        ]

        analysis = engine.analyze(tickets)

        assert analysis.scope_drift_index < 15, "All aligned tickets should show low drift"
        assert analysis.creep_percentage == 0.0
        assert analysis.severity == AlertSeverity.INFO

    def test_analyze_with_drift(self, engine_with_baseline):
        """Test analysis detecting scope drift."""
        engine = engine_with_baseline

        tickets = [
            Ticket(
                id="JIRA-1",
                title="Implement real-time document editing",
                is_original_scope=True,
                story_points=8
            ),
            Ticket(
                id="JIRA-2",
                title="Implement real-time document editing",
                is_original_scope=True,
                story_points=8
            ),
            # Out-of-scope ticket
            Ticket(
                id="JIRA-999",
                title="Build iOS native app with feature parity",
                description="Create native iOS application",
                is_original_scope=False,
                story_points=55
            )
        ]

        analysis = engine.analyze(tickets)

        assert analysis.scope_drift_index > 15, "Out-of-scope ticket should trigger drift detection"
        assert analysis.creep_percentage > 0
        assert analysis.creep_tickets >= 1
        assert analysis.severity in [AlertSeverity.WARNING, AlertSeverity.CRITICAL]

    def test_analyze_missing_baseline(self):
        """Test that analysis fails without baseline."""
        engine = DriftEngine()
        tickets = [
            Ticket(id="JIRA-1", title="Test", is_original_scope=True)
        ]

        with pytest.raises(ValueError):
            engine.analyze(tickets)

    def test_detect_gold_plating(self, engine_with_baseline):
        """Test detection of gold-plated features."""
        engine = engine_with_baseline

        tickets = [
            Ticket(
                id="JIRA-1",
                title="File sharing with version history",
                is_original_scope=True,
                story_points=8
            ),
            Ticket(
                id="JIRA-2",
                title="Side-by-side file diff with semantic merge and AI suggestions",
                description="Over-engineered version comparison UI",
                is_original_scope=False,
                story_points=13
            )
        ]

        analysis = engine.analyze(tickets)

        # Should detect gold-plating
        has_gold_plating = any(
            item.category == DriftCategory.GOLD_PLATING
            for item in analysis.detected_drifts
        )
        assert has_gold_plating or analysis.scope_drift_index > 10

    def test_drift_index_calculation(self, engine_with_baseline):
        """Test scope drift index calculation."""
        engine = engine_with_baseline

        tickets = [
            Ticket(id="JIRA-1", title="Real-time editing", is_original_scope=True, story_points=8),
            Ticket(id="JIRA-2", title="Message summarization AI", is_original_scope=False, story_points=8),
            Ticket(id="JIRA-3", title="Mobile app iOS", is_original_scope=False, story_points=55)
        ]

        analysis = engine.analyze(tickets)

        assert 0 <= analysis.scope_drift_index <= 100
        assert analysis.semantic_drift_score >= 0
        assert analysis.semantic_drift_score <= 1

    def test_analysis_history_tracking(self, engine_with_baseline):
        """Test that engine tracks analysis history."""
        engine = engine_with_baseline

        tickets1 = [
            Ticket(id="JIRA-1", title="Real-time editing", is_original_scope=True, story_points=8)
        ]
        analysis1 = engine.analyze(tickets1)

        tickets2 = [
            Ticket(id="JIRA-1", title="Real-time editing", is_original_scope=True, story_points=8),
            Ticket(id="JIRA-2", title="Mobile app", is_original_scope=False, story_points=55)
        ]
        analysis2 = engine.analyze(tickets2)

        history = engine.get_analysis_history()
        assert len(history) == 2
        assert history[0].scope_drift_index <= history[1].scope_drift_index

    def test_timeline_impact_estimation(self, engine_with_baseline):
        """Test timeline impact calculation."""
        engine = engine_with_baseline

        timeline = engine.estimate_timeline_impact(
            original_estimated_sprints=12,
            current_creep_percentage=25,
            baseline_velocity=40
        )

        assert timeline["original_days"] == 120
        assert timeline["revised_days"] > 120
        assert timeline["slippage_days"] > 0

    def test_reset_baseline(self, engine_with_baseline):
        """Test resetting the engine."""
        engine = engine_with_baseline
        assert engine.baseline_prd is not None

        engine.reset_baseline()

        assert engine.baseline_prd is None
        assert len(engine.get_analysis_history()) == 0


class TestDriftCategories:
    """Test drift category classification."""

    def test_feature_expansion_category(self):
        """Test feature expansion classification."""
        # Feature expansion: completely new feature not in baseline
        assert DriftCategory.FEATURE_EXPANSION in DriftCategory

    def test_gold_plating_category(self):
        """Test gold-plating classification."""
        # Gold-plating: over-engineering existing requirement
        assert DriftCategory.GOLD_PLATING in DriftCategory

    def test_technical_scope_category(self):
        """Test technical scope increase classification."""
        # Technical scope: infrastructure additions
        assert DriftCategory.TECHNICAL_SCOPE_INCREASE in DriftCategory

    def test_priority_shift_category(self):
        """Test priority shift classification."""
        # Priority shift: relative importance of requirements changes
        assert DriftCategory.PRIORITY_SHIFT in DriftCategory


class TestIntegration:
    """Integration tests combining multiple components."""

    def test_end_to_end_analysis(self):
        """Test complete flow from PRD to drift analysis."""
        # 1. Create engine
        engine = DriftEngine()

        # 2. Set baseline
        prd = PRD(
            id="prd-tcp",
            name="Team Collaboration Platform",
            description="Team collaboration platform",
            requirements=[
                Requirement(id="req-001", description="Real-time document editing"),
                Requirement(id="req-002", description="File sharing with versioning"),
                Requirement(id="req-003", description="Channel messaging with threading")
            ]
        )
        engine.set_baseline(prd)

        # 3. Analyze tickets with some drift
        tickets = [
            # Aligned
            Ticket(id="1", title="Build document editing", is_original_scope=True, story_points=8),
            Ticket(id="2", title="File upload and versioning", is_original_scope=True, story_points=8),
            Ticket(id="3", title="Message threading UI", is_original_scope=True, story_points=5),
            # Drift
            Ticket(id="4", title="AI message summarization", is_original_scope=False, story_points=8),
            Ticket(id="5", title="Mobile app iOS", is_original_scope=False, story_points=55),
        ]

        analysis = engine.analyze(tickets)

        # 4. Verify analysis
        assert analysis.baseline_requirements_count == 3
        assert analysis.current_tickets_count == 5
        assert analysis.creep_tickets >= 2
        assert analysis.scope_drift_index > 20
        assert len(analysis.recommendations) > 0
        assert analysis.timeline_impact is not None

        # 5. Verify drift index retrieval
        drift_index = engine.get_current_drift_index()
        assert drift_index == analysis.scope_drift_index


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
