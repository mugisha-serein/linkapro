"""Infrastructure tests for the review workflow — repository persistence."""

import uuid

import pytest

from domain.documents.review import (
    ReviewCase,
    ReviewCorrection,
    ReviewDecision,
    ReviewDecisionType,
    ReviewStatus,
    ResolvedRDBCandidate,
)


class TestReviewCaseRepository:
    """Tests for DjangoReviewCaseRepository using mock ORM."""

    @pytest.mark.django_db(transaction=True)
    def test_save_and_get(self):
        from unittest.mock import MagicMock, patch

        from infrastructure.documents.review_repository import (
            DjangoReviewCaseRepository,
        )

        repo = DjangoReviewCaseRepository()
        case = ReviewCase(
            id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            validation_run_id=uuid.uuid4(),
            extraction_run_id=uuid.uuid4(),
            processing_run_id=uuid.uuid4(),
        )

        with patch("interface.documents.models.ReviewCase") as MockModel:
            mock_instance = MagicMock()
            mock_instance.id = case.id
            MockModel.objects.update_or_create.return_value = (mock_instance, True)

            with patch("interface.documents.models.ReviewDecision") as MockDecision:
                MockDecision.objects.update_or_create.return_value = (MagicMock(), True)

                with patch("interface.documents.models.ReviewCorrection") as MockCorrection:
                    MockCorrection.objects.bulk_create.return_value = []

                    with patch("interface.documents.models.ResolvedRDBCandidate") as MockResolved:
                        MockResolved.objects.update_or_create.return_value = (MagicMock(), True)

                        saved = repo.save(case)
                        assert saved.id == case.id

    def test_list_by_status(self):
        from unittest.mock import MagicMock, patch

        from infrastructure.documents.review_repository import (
            DjangoReviewCaseRepository,
        )

        repo = DjangoReviewCaseRepository()
        case = ReviewCase(
            id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            validation_run_id=uuid.uuid4(),
            extraction_run_id=uuid.uuid4(),
            processing_run_id=uuid.uuid4(),
        )

        with patch("interface.documents.models.ReviewCase") as MockModel:
            mock_qs = MagicMock()
            MockModel.objects.all.return_value = mock_qs
            mock_qs.filter.return_value = mock_qs
            mock_qs.order_by.return_value.__getitem__ = MagicMock(
                return_value=[]
            )

            result = repo.list_by_status(ReviewStatus.OPEN)
            assert isinstance(result, list)


class TestReviewCaseDomain:
    """Verify domain behavior without ORM."""

    def test_full_lifecycle_approve(self):
        reviewer = uuid.uuid4()
        case = ReviewCase(
            id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            validation_run_id=uuid.uuid4(),
            extraction_run_id=uuid.uuid4(),
            processing_run_id=uuid.uuid4(),
        )

        # OPEN → ASSIGNED
        case.assign(reviewer)
        assert case.status == ReviewStatus.ASSIGNED

        # ASSIGNED → IN_REVIEW
        case.start_review(reviewer)
        assert case.status == ReviewStatus.IN_REVIEW

        # IN_REVIEW → DECIDED
        decision = ReviewDecision(
            id=uuid.uuid4(),
            review_case_id=case.id,
            reviewer_id=reviewer,
            decision_type=ReviewDecisionType.APPROVE,
            reason="Evidence verified.",
        )
        case.record_decision(decision)
        assert case.status == ReviewStatus.DECIDED

        # DECIDED → CLOSED
        case.close()
        assert case.status == ReviewStatus.CLOSED

    def test_full_lifecycle_reject(self):
        reviewer = uuid.uuid4()
        case = ReviewCase(
            id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            validation_run_id=uuid.uuid4(),
            extraction_run_id=uuid.uuid4(),
            processing_run_id=uuid.uuid4(),
        )

        case.assign(reviewer)
        case.start_review(reviewer)

        decision = ReviewDecision(
            id=uuid.uuid4(),
            review_case_id=case.id,
            reviewer_id=reviewer,
            decision_type=ReviewDecisionType.REJECT,
            reason="Suspicious document.",
        )
        case.record_decision(decision)
        assert case.status == ReviewStatus.DECIDED

        case.close()
        assert case.status == ReviewStatus.CLOSED

    def test_full_lifecycle_correct_and_approve(self):
        reviewer = uuid.uuid4()
        case = ReviewCase(
            id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            validation_run_id=uuid.uuid4(),
            extraction_run_id=uuid.uuid4(),
            processing_run_id=uuid.uuid4(),
        )

        case.assign(reviewer)
        case.start_review(reviewer)

        correction = ReviewCorrection(
            field_name="legal_name",
            original_candidate_value="ABC LTD",
            corrected_value="ABC LIMITED",
            reason="OCR correction.",
            reviewer_id=reviewer,
        )
        decision = ReviewDecision(
            id=uuid.uuid4(),
            review_case_id=case.id,
            reviewer_id=reviewer,
            decision_type=ReviewDecisionType.CORRECT_AND_APPROVE,
            reason="Minor correction.",
            corrections=(correction,),
        )
        case.record_decision(decision)

        resolved = ResolvedRDBCandidate(
            source_candidate_id=uuid.uuid4(),
            review_case_id=case.id,
            review_decision_id=decision.id,
            legal_name="ABC LIMITED",
        )
        case.set_resolved_candidate(resolved)

        assert case.status == ReviewStatus.DECIDED
        assert case.resolved_candidate.legal_name == "ABC LIMITED"
        assert len(case.decision.corrections) == 1

    def test_cannot_modify_closed_case(self):
        reviewer = uuid.uuid4()
        case = ReviewCase(
            id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            validation_run_id=uuid.uuid4(),
            extraction_run_id=uuid.uuid4(),
            processing_run_id=uuid.uuid4(),
        )

        case.assign(reviewer)
        case.start_review(reviewer)
        decision = ReviewDecision(
            id=uuid.uuid4(),
            review_case_id=case.id,
            reviewer_id=reviewer,
            decision_type=ReviewDecisionType.APPROVE,
        )
        case.record_decision(decision)
        case.close()

        # Cannot start review on closed case
        with pytest.raises(Exception):
            case.start_review(reviewer)

    def test_concurrent_review_protection(self):
        reviewer_a = uuid.uuid4()
        reviewer_b = uuid.uuid4()
        case = ReviewCase(
            id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            validation_run_id=uuid.uuid4(),
            extraction_run_id=uuid.uuid4(),
            processing_run_id=uuid.uuid4(),
        )

        case.assign(reviewer_a)
        case.start_review(reviewer_a)

        # Reviewer B cannot start review
        from domain.documents.errors import ReviewCaseNotAssigned
        with pytest.raises(ReviewCaseNotAssigned):
            case.start_review(reviewer_b)
