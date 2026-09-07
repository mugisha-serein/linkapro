"""Tests for DeterministicRDBClassifier — infrastructure classifier tests."""

import pytest
from infrastructure.adapters.rdb_classifier import DeterministicRDBClassifier
from domain.documents.rdb_certificate import RDBCertificateFamily


@pytest.fixture
def classifier():
    return DeterministicRDBClassifier()


class TestDeterministicRDBClassifier:
    def test_enterprise_classification(self, classifier):
        """Enterprise certificate is classified correctly."""
        text = (
            "Certificate of Registration\n"
            "Enterprise Name: ABC HOLDINGS LTD\n"
            "Company Code/TIN: 143O85158\n"
            "Business Name: ABC Holdings\n"
        )
        result = classifier.classify(text, [])
        assert result.family == RDBCertificateFamily.ENTERPRISE
        assert result.confidence > 0.2

    def test_domestic_company_classification(self, classifier):
        """Domestic company certificate is classified correctly."""
        text = (
            "Certificate of Incorporation\n"
            "Company Name: XYZ LIMITED\n"
            "Company Code/TIN: 12345678\n"
            "Managing Director: John Doe\n"
            "Company Type: Private Limited Company\n"
        )
        result = classifier.classify(text, [])
        assert result.family == RDBCertificateFamily.DOMESTIC_COMPANY
        assert result.confidence > 0.2

    def test_foreign_company_classification(self, classifier):
        """Foreign company certificate is classified correctly."""
        text = (
            "Certificate of Registration of a Foreign Company\n"
            "Foreign Company Name: GLOBAL CORP\n"
            "Representative: Jane Smith\n"
            "Parent Company: Global Holdings Inc\n"
            "Country of Incorporation: USA\n"
        )
        result = classifier.classify(text, [])
        assert result.family == RDBCertificateFamily.FOREIGN_COMPANY
        assert result.confidence > 0.2

    def test_unsupported_document(self, classifier):
        """Unsupported document returns low confidence."""
        text = "This is a random document with no RDB keywords."
        result = classifier.classify(text, [])
        assert result.confidence < 0.2
        assert "LOW_CONFIDENCE_CLASSIFICATION" in result.warnings

    def test_classification_evidence_present(self, classifier):
        """Classification produces evidence items."""
        text = (
            "Certificate of Incorporation\n"
            "Company Name: TEST CO\n"
        )
        result = classifier.classify(text, [])
        assert len(result.evidence) > 0

    def test_empty_text(self, classifier):
        """Empty text returns low confidence."""
        result = classifier.classify("", [])
        assert result.confidence < 0.2
