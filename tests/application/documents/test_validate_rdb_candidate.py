"""Tests for ValidateRDRCandidateHandler — Application boundary tests."""

import uuid
from unittest.mock import Mock

import pytest
from application.documents.validate_rdb_candidate import (
    ValidateRDRCandidateCommand,
    ValidateRDRCandidateHandler,
    _compare_identity,
    _determine_outcome,
    _validate_cross_fields,
)
from domain.documents.rdb_validation import (
    ValidationOutcome,
    ValidationRunStatus,
    IdentityMatchResult,
    IdentityStrength,
    FindingSeverity,
    ValidationFinding,
)
from domain.documents.errors import DocumentNotFoundError


@pytest.fixture
def mock_document_repo():
    repo = Mock()
    doc = Mock()
    doc.id = uuid.uuid4()
    doc.owner_id = uuid.uuid4()
    doc.status = "extracted"
    repo.get_by_id.return_value = doc
    return repo


@pytest.fixture
def mock_candidate_loader():
    loader = Mock()
    loader.load.return_value = {
        "certificate_family": "domestic_company",
        "legal_name": "ABC HOLDINGS LTD",
        "registration_identifier": "143O85158",
        "registration_date": "2020-01-15",
        "issue_date": "2020-02-01",
        "category": "Limited Company",
        "legal_form": "private_limited_company",
        "registered_address": "Kigali, Rwanda",
        "phone": "+250788123456",
        "email": "info@abcholdings.rw",
        "responsible_person": {"role": "MANAGING_DIRECTOR", "full_name": "John Doe"},
        "parent_company": None,
        "business_activities": [{"description": "Trading", "is_main": True}],
    }
    return loader


@pytest.fixture
def mock_run_writer():
    writer = Mock()
    writer.save.side_effect = lambda run: run
    writer.get_by_document_and_run_id.return_value = None
    writer.exists_completed_for_document.return_value = False
    return writer


@pytest.fixture
def mock_finding_writer():
    return Mock()


@pytest.fixture
def handler(mock_document_repo, mock_candidate_loader, mock_run_writer, mock_finding_writer):
    return ValidateRDRCandidateHandler(
        document_repo=mock_document_repo,
        candidate_loader=mock_candidate_loader,
        validation_run_writer=mock_run_writer,
        finding_writer=mock_finding_writer,
        business_record_loader=None,
    )


def _make_cmd(doc_id=None, ext_run_id=None, val_run_id=None):
    return ValidateRDRCandidateCommand(
        document_id=doc_id or uuid.uuid4(),
        extraction_run_id=ext_run_id or uuid.uuid4(),
        validation_run_id=val_run_id or uuid.uuid4(),
    )


class TestValidateRDRCandidateHandler:
    def test_success_path(self, handler, mock_finding_writer):
        """Valid candidate → VALIDATED."""
        cmd = _make_cmd()
        result = handler.handle(cmd)
        assert result["status"] == "completed"
        assert result["validation_result"] == "validated"

    def test_document_not_found(self, handler, mock_document_repo):
        mock_document_repo.get_by_id.return_value = None
        with pytest.raises(DocumentNotFoundError):
            handler.handle(_make_cmd())

    def test_idempotent_completed(self, handler, mock_run_writer, mock_finding_writer):
        mock_run_writer.exists_completed_for_document.return_value = True
        result = handler.handle(_make_cmd())
        assert result["status"] == "completed"

    def test_candidate_load_error(self, handler, mock_candidate_loader, mock_run_writer):
        mock_candidate_loader.load.side_effect = ValueError("not found")
        with pytest.raises(ValueError):
            handler.handle(_make_cmd())

    def test_missing_required_field(self, handler, mock_candidate_loader, mock_finding_writer):
        """Missing required field → REJECTED."""
        mock_candidate_loader.load.return_value = {
            "certificate_family": "domestic_company",
            "legal_name": None,
            "registration_identifier": None,
            "registration_date": None,
        }
        cmd = _make_cmd()
        result = handler.handle(cmd)
        assert result["validation_result"] == "rejected"

    def test_invalid_date(self, handler, mock_candidate_loader, mock_finding_writer):
        """Invalid date → REJECTED."""
        mock_candidate_loader.load.return_value = {
            "certificate_family": "domestic_company",
            "legal_name": "Test Co",
            "registration_identifier": "12345",
            "registration_date": "not-a-date",
        }
        cmd = _make_cmd()
        result = handler.handle(cmd)
        assert result["validation_result"] == "rejected"

    def test_no_concrete_infrastructure_imports(self):
        import ast
        from pathlib import Path
        mod_path = (
            Path(__file__).resolve().parents[3]
            / "application" / "documents" / "validate_rdb_candidate.py"
        )
        tree = ast.parse(mod_path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        assert not alias.name.startswith("infrastructure."), \
                            f"Application imports concrete Infrastructure: {alias.name}"
                elif node.module and node.module.startswith("infrastructure."):
                    assert False, f"Application imports concrete Infrastructure: {node.module}"


class TestIdentityComparison:
    def test_strong_match(self):
        result = _compare_identity(
            {"registration_identifier": "12345", "legal_name": "ABC LTD"},
            {"registration_identifier": "12345", "legal_name": "ABC LTD"},
        )
        assert result.result == IdentityMatchResult.MATCH
        assert result.strength == IdentityStrength.STRONG

    def test_identifier_mismatch(self):
        result = _compare_identity(
            {"registration_identifier": "12345", "legal_name": "ABC LTD"},
            {"registration_identifier": "99999", "legal_name": "ABC LTD"},
        )
        assert result.result == IdentityMatchResult.MISMATCH

    def test_name_only_match(self):
        result = _compare_identity(
            {"legal_name": "ABC LTD"},
            {"legal_name": "ABC LTD"},
        )
        assert result.result == IdentityMatchResult.MATCH
        assert result.strength in (IdentityStrength.MEDIUM, IdentityStrength.WEAK)

    def test_no_evidence(self):
        result = _compare_identity({}, {})
        assert result.result == IdentityMatchResult.INSUFFICIENT_EVIDENCE

    def test_partial_match(self):
        result = _compare_identity(
            {"registration_identifier": "12345", "phone": "+250788123456"},
            {"registration_identifier": "12345", "phone": "+250788999999"},
        )
        assert result.result == IdentityMatchResult.MATCH
        assert "registration_identifier" in result.matched_fields


class TestCrossFieldValidation:
    def test_registration_after_issue_date(self):
        findings = _validate_cross_fields("domestic_company", {
            "registration_date": "2020-06-01",
            "issue_date": "2020-01-01",
        })
        assert any(f.code == "CROSS_FIELD_CONFLICT" for f in findings)

    def test_valid_date_order(self):
        findings = _validate_cross_fields("domestic_company", {
            "registration_date": "2020-01-01",
            "issue_date": "2020-06-01",
        })
        assert not any(f.code == "CROSS_FIELD_CONFLICT" for f in findings)

    def test_foreign_missing_parent_company(self):
        findings = _validate_cross_fields("foreign_company", {
            "parent_company": None,
        })
        assert any(f.code == "REQUIRED_FIELD_MISSING" for f in findings)


class TestOutcomeDetermination:
    def test_all_pass_validated(self):
        outcome = _determine_outcome([], None)
        assert outcome == ValidationOutcome.VALIDATED

    def test_error_rejected(self):
        findings = [ValidationFinding(
            field="test", code="ERROR", severity=FindingSeverity.ERROR, message="fail",
        )]
        outcome = _determine_outcome(findings, None)
        assert outcome == ValidationOutcome.REJECTED

    def test_review_requires_review(self):
        findings = [ValidationFinding(
            field="test", code="REVIEW", severity=FindingSeverity.REVIEW, message="unclear",
            requires_review=True,
        )]
        outcome = _determine_outcome(findings, None)
        assert outcome == ValidationOutcome.REQUIRES_REVIEW

    def test_identity_mismatch_rejected(self):
        from domain.documents.rdb_validation import IdentityComparisonResult
        identity = IdentityComparisonResult(
            result=IdentityMatchResult.MISMATCH,
            mismatched_fields=("registration_identifier",),
        )
        outcome = _determine_outcome([], identity)
        assert outcome == ValidationOutcome.REJECTED
