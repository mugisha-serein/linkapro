"""Tests for RDB certificate schemas, families, and field definitions."""

import pytest
from domain.documents.rdb_certificate import (
    RDBCertificateFamily,
    RDBFieldDefinition,
    RDBFieldRequiredness,
    RDBFieldSemanticType,
    get_schema,
    FAMILY_SCHEMAS,
)


class TestRDBCertificateFamily:
    def test_three_families(self):
        families = list(RDBCertificateFamily)
        assert len(families) == 3

    def test_values(self):
        assert RDBCertificateFamily.ENTERPRISE.value == "enterprise"
        assert RDBCertificateFamily.DOMESTIC_COMPANY.value == "domestic_company"
        assert RDBCertificateFamily.FOREIGN_COMPANY.value == "foreign_company"


class TestSchemas:
    def test_all_families_have_schemas(self):
        for family in RDBCertificateFamily:
            schema = get_schema(family)
            assert len(schema) > 0

    def test_enterprise_has_required_fields(self):
        schema = get_schema(RDBCertificateFamily.ENTERPRISE)
        required = [f for f in schema if f.requiredness == RDBFieldRequiredness.REQUIRED]
        field_names = [f.field_name for f in required]
        assert "legal_name" in field_names
        assert "registration_identifier" in field_names
        assert "registration_date" in field_names

    def test_domestic_has_required_fields(self):
        schema = get_schema(RDBCertificateFamily.DOMESTIC_COMPANY)
        required = [f for f in schema if f.requiredness == RDBFieldRequiredness.REQUIRED]
        field_names = [f.field_name for f in required]
        assert "legal_name" in field_names
        assert "registration_identifier" in field_names

    def test_foreign_has_required_fields(self):
        schema = get_schema(RDBCertificateFamily.FOREIGN_COMPANY)
        required = [f for f in schema if f.requiredness == RDBFieldRequiredness.REQUIRED]
        field_names = [f.field_name for f in required]
        assert "legal_name" in field_names
        assert "registration_identifier" in field_names

    def test_enterprise_has_aliases(self):
        schema = get_schema(RDBCertificateFamily.ENTERPRISE)
        reg_id = [f for f in schema if f.field_name == "registration_identifier"][0]
        assert "Company Code/TIN" in reg_id.aliases
        assert "TIN" in reg_id.aliases

    def test_domestic_has_managing_director(self):
        schema = get_schema(RDBCertificateFamily.DOMESTIC_COMPANY)
        rp = [f for f in schema if f.field_name == "responsible_person_name"][0]
        assert "Managing Director" in rp.aliases

    def test_foreign_has_parent_company(self):
        schema = get_schema(RDBCertificateFamily.FOREIGN_COMPANY)
        pc = [f for f in schema if f.field_name == "parent_company_name"]
        assert len(pc) == 1

    def test_domestic_has_category_and_legal_form(self):
        schema = get_schema(RDBCertificateFamily.DOMESTIC_COMPANY)
        field_names = [f.field_name for f in schema]
        assert "category" in field_names
        assert "legal_form" in field_names


class TestExtractionRun:
    def test_lifecycle(self):
        from domain.documents.rdb_extraction import (
            ExtractionRun,
            ExtractionRunStatus,
        )
        import uuid

        run = ExtractionRun(
            id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            processing_run_id=uuid.uuid4(),
        )
        assert run.status == ExtractionRunStatus.PENDING

        run.start()
        assert run.status == ExtractionRunStatus.RUNNING
        assert run.started_at is not None

        run.complete()
        assert run.status == ExtractionRunStatus.COMPLETED
        assert run.completed_at is not None

    def test_fail_transition(self):
        from domain.documents.rdb_extraction import (
            ExtractionRun,
            ExtractionRunStatus,
        )
        import uuid

        run = ExtractionRun(
            id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            processing_run_id=uuid.uuid4(),
        )
        run.start()
        run.fail("CLASSIFICATION_ERROR", "Could not classify")
        assert run.status == ExtractionRunStatus.FAILED
        assert run.error_code == "CLASSIFICATION_ERROR"

    def test_cannot_complete_from_pending(self):
        from domain.documents.rdb_extraction import ExtractionRun
        from domain.documents.errors import InvalidExtractionRunTransition
        import uuid

        run = ExtractionRun(
            id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            processing_run_id=uuid.uuid4(),
        )
        with pytest.raises(InvalidExtractionRunTransition):
            run.complete()

    def test_cannot_start_from_completed(self):
        from domain.documents.rdb_extraction import ExtractionRun
        from domain.documents.errors import InvalidExtractionRunTransition
        import uuid

        run = ExtractionRun(
            id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            processing_run_id=uuid.uuid4(),
        )
        run.start()
        run.complete()
        with pytest.raises(InvalidExtractionRunTransition):
            run.start()
