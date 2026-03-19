"""NLP-based semantic analysis for scope drift detection.

Uses TF-IDF vectorization and cosine similarity to detect semantic drift between
original PRD requirements and current work items. This is the core of ScopeCreep's
drift detection capability.

Product Decision: We use TF-IDF + cosine similarity rather than embeddings (like
word2vec or BERT) because:
1. TF-IDF is deterministic and interpretable (PMs want to understand *why* drift was detected)
2. No need for fine-tuning on domain-specific data for MVP
3. Works well for comparing requirement documents (not just semantic relatedness)
4. Scales linearly with corpus size (important for larger PRDs)

Future improvements: Switch to embeddings + semantic search as scale increases
"""

from typing import List, Tuple, Dict
from dataclasses import dataclass
import re
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
import numpy as np


@dataclass
class ScopeAtom:
    """An atomic requirement (smallest meaningful unit)."""
    text: str
    category: str  # From original PRD
    original_requirement_id: str


@dataclass
class SemanticSimilarityResult:
    """Result of comparing two requirement texts."""
    primary_text: str
    comparison_text: str
    similarity_score: float  # 0-1, where 1 = identical
    is_aligned: bool  # True if similarity > threshold
    interpretation: str  # Human-readable explanation


class SemanticAnalyzer:
    """Analyzes semantic similarity between PRD requirements and current tickets."""

    def __init__(self, similarity_threshold: float = 0.45):
        """
        Initialize the semantic analyzer.

        Args:
            similarity_threshold: Score above which we consider a ticket aligned
                                with a requirement (0-1). Default 0.45 is tuned for
                                reasonable precision without false negatives.
        """
        self.similarity_threshold = similarity_threshold
        self.tfidf_vectorizer = TfidfVectorizer(
            lowercase=True,
            stop_words='english',
            max_features=5000,
            ngram_range=(1, 2),  # Unigrams and bigrams for better requirement matching
            min_df=1,
            max_df=0.95
        )
        self.requirement_vectors = None
        self.requirement_texts = None

    def _clean_text(self, text: str) -> str:
        """Normalize text for comparison."""
        text = text.lower()
        text = re.sub(r'[^\w\s]', ' ', text)  # Remove punctuation
        text = re.sub(r'\s+', ' ', text)  # Normalize whitespace
        return text.strip()

    def fit_requirements(self, requirement_texts: List[str]) -> None:
        """
        Fit the TF-IDF vectorizer on baseline requirements.

        This should be called once when setting a new baseline PRD.

        Args:
            requirement_texts: List of requirement descriptions from the PRD
        """
        cleaned_texts = [self._clean_text(text) for text in requirement_texts]
        self.requirement_vectors = self.tfidf_vectorizer.fit_transform(cleaned_texts)
        self.requirement_texts = cleaned_texts

    def compare_ticket_to_requirements(
        self, ticket_text: str
    ) -> Tuple[float, str, List[float]]:
        """
        Compare a ticket to all baseline requirements.

        Returns the best match, interpretation, and full similarity scores.

        Args:
            ticket_text: The ticket title + description

        Returns:
            Tuple of:
            - max_similarity: Highest similarity score (0-1)
            - interpretation: Human-readable result
            - all_similarities: List of scores for each requirement
        """
        if self.requirement_vectors is None:
            raise ValueError("Must call fit_requirements() before comparing tickets")

        cleaned_ticket = self._clean_text(ticket_text)
        ticket_vector = self.tfidf_vectorizer.transform([cleaned_ticket])

        # Compute similarity to all requirements
        similarities = cosine_similarity(ticket_vector, self.requirement_vectors)[0]

        max_similarity = float(np.max(similarities))
        max_index = int(np.argmax(similarities))

        # Generate interpretation
        if max_similarity >= 0.70:
            interpretation = "ALIGNED: Directly implements baseline requirement"
        elif max_similarity >= self.similarity_threshold:
            interpretation = "POSSIBLY_ALIGNED: Related to baseline requirement"
        elif max_similarity >= 0.25:
            interpretation = "LOOSELY_RELATED: Minor overlap with baseline"
        else:
            interpretation = "NEW_SCOPE: Not covered by baseline requirements"

        return max_similarity, interpretation, list(similarities)

    def batch_compare_tickets(
        self, ticket_texts: List[str]
    ) -> List[Tuple[str, float, str]]:
        """
        Compare multiple tickets to baseline requirements.

        Args:
            ticket_texts: List of ticket descriptions

        Returns:
            List of (ticket_text, best_similarity, interpretation) tuples
        """
        results = []
        for ticket_text in ticket_texts:
            similarity, interpretation, _ = self.compare_ticket_to_requirements(ticket_text)
            results.append((ticket_text, similarity, interpretation))
        return results

    def detect_gold_plating(
        self, ticket_text: str, baseline_requirement: str
    ) -> Tuple[bool, float]:
        """
        Detect if a ticket is 'gold-plating' a baseline requirement.

        Gold-plating happens when a requirement is over-engineered with features
        not originally specified. For example:
        - Original: "File sharing with version history"
        - Ticket: "Implement AI-powered smart file organization with ML tagging"

        Returns:
            (is_gold_plating, confidence_score)
        """
        cleaned_ticket = self._clean_text(ticket_text)
        cleaned_requirement = self._clean_text(baseline_requirement)

        # Simple heuristic: gold-plating is when ticket is similar to requirement
        # but significantly longer (suggests additions)
        ticket_vector = self.tfidf_vectorizer.transform([cleaned_ticket])
        req_vector = self.tfidf_vectorizer.transform([cleaned_requirement])

        similarity = float(cosine_similarity(ticket_vector, req_vector)[0][0])

        # Gold-plating characteristics:
        # 1. Moderate similarity to requirement (not completely unrelated)
        # 2. Ticket is notably longer (suggests scope addition)
        length_ratio = len(cleaned_ticket.split()) / max(len(cleaned_requirement.split()), 1)
        is_gold_plating = (
            0.40 <= similarity <= 0.75 and length_ratio > 1.5
        )

        confidence = min(similarity * length_ratio / 2, 1.0)
        return is_gold_plating, confidence

    def extract_scope_atoms(self, text: str) -> List[str]:
        """
        Extract atomic requirements (noun phrases) from a requirement text.

        For example:
        "Real-time document co-editing with presence indicators" →
        ["real-time document co-editing", "presence indicators"]

        This helps identify granular scope changes.

        Args:
            text: Requirement or ticket text

        Returns:
            List of extracted atoms
        """
        text = self._clean_text(text)
        # Simple extraction: split on "with", "and", commas
        atoms = []
        for phrase in re.split(r'\s+(?:with|and|or)\s+|,', text):
            phrase = phrase.strip()
            if len(phrase) > 3:  # Skip very short phrases
                atoms.append(phrase)
        return atoms

    def find_new_atoms(
        self, baseline_text: str, current_text: str
    ) -> List[str]:
        """
        Find scope atoms in current text not in baseline text.

        Args:
            baseline_text: Original requirement
            current_text: Current ticket or requirement

        Returns:
            List of new atoms (potential scope creep)
        """
        baseline_atoms = set(self.extract_scope_atoms(baseline_text))
        current_atoms = set(self.extract_scope_atoms(current_text))

        new_atoms = current_atoms - baseline_atoms
        return sorted(list(new_atoms))

    def compute_expansion_percentage(
        self, baseline_text: str, current_text: str
    ) -> float:
        """
        Quantify how much a requirement has expanded.

        Returns a percentage (0-100+) indicating expansion. >25% suggests gold-plating.

        Args:
            baseline_text: Original requirement
            current_text: Current ticket or requirement

        Returns:
            Expansion percentage (0 = no expansion, 50 = doubled scope, etc.)
        """
        baseline_atoms = self.extract_scope_atoms(baseline_text)
        current_atoms = self.extract_scope_atoms(current_text)

        baseline_count = len(baseline_atoms)
        current_count = len(current_atoms)

        if baseline_count == 0:
            return 0.0

        expansion = ((current_count - baseline_count) / baseline_count) * 100
        return max(0.0, expansion)


def calculate_semantic_drift_score(
    aligned_count: int,
    total_count: int,
    average_similarity: float
) -> float:
    """
    Calculate overall semantic drift score (0-1).

    Product Decision: This metric combines alignment rate (are new tickets
    aligned with baseline?) and similarity strength (how similar are they?).

    0.0 = Perfect alignment, no drift
    1.0 = Complete divergence, extreme drift

    Args:
        aligned_count: Number of aligned tickets
        total_count: Total new tickets
        average_similarity: Average similarity score of aligned tickets

    Returns:
        Drift score (0-1)
    """
    if total_count == 0:
        return 0.0

    alignment_rate = aligned_count / total_count
    drift_score = (1.0 - alignment_rate) * (1.0 - average_similarity / 2)
    return float(min(drift_score, 1.0))
