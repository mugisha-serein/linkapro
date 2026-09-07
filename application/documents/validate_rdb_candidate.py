"""ValidateRDRCandidate command and handler — Application boundary for RDB validation.

This handler orchestrates:
    1. Load extracted candidate data.
    2. Create ValidationRun (PENDING → RUNNING).
    3. Invoke field validation.
    4. Invoke cross-field validation.
    5. Invoke identity comparison (optional).
    6. Determine overall outcome.
    7. Persist findings + result.
    8. Transition ValidationRun to COMPLETED.

On failure:
    - ValidationRun → FAILED

Validation is NOT official RDB verification.
Validated candidate data is NOT verified business truth.
"""

from __future__ import annotations

import logging
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Protocol

from domain.documents.errors import DocumentNotFoundError
from domain.documents.rdb_certificate import RDBCertificateFamily
from domain.documents.rdb_extraction import (
    ExtractionRunStatus,
    RDBRegistrationCandidate,
)
from domain.documents.rdb_validation import (
    FieldStatus,
    FieldValidationResult,
    IdentityComparisonResult,
    IdentityMatchResult,
    IdentityStrength,
    ValidationFinding,
    ValidationOutcome,
    ValidationRun,
    ValidationRunStatus,
)
from domain.shared.utils import utc_now

logger = logging.getLogger(__name__)

SYSTEM_ACTOR_ID = uuid.UUID("00000000-0000-0000-0000-000000000000")

# ── Valid legal forms for domestic companies ────────────────────────
VALID_DOMESTIC_LEGAL_FORMS = frozenset({
    "private_limited_company",
    "public_limited_company",
    "limited_partnership",
    "general_partnership",
    "sole_proprietorship",
    "cooperative",
    "association",
    "foundation",
    "branch",
})


# ── Ports ──────────────────────────────────────────────────────────
class CandidateLoader(Protocol):
    """Port for loading extracted candidate data."""
    def load(self, extraction_run_id) -> dict: ...


class ValidationRunWriter(Protocol):
    def save(self, run: ValidationRun) -> ValidationRun: ...
    def get_by_document_and_run_id(self, document_id, run_id): ...
    def exists_completed_for_document(self, document_id, run_id) -> bool: ...


class FindingWriter(Protocol):
    def save_findings(
        self,
        validation_run_id,
        document_id,
        extraction_run_id,
        findings: list,
        field_results: list,
        overall_result: str,
        identity_comparison: dict | None,
    ) -> None: ...


class BusinessRecordLoader(Protocol):
    """Port for loading authorized business record for identity comparison."""
    def load(self, owner_id) -> dict | None: ...


# ── Command ─────────────────────────────────────────────────────────
@dataclass(frozen=True)
class ValidateRDRCandidateCommand:
    """Command to validate an extracted RDB candidate."""

    document_id: uuid.UUID
    extraction_run_id: uuid.UUID
    validation_run_id: uuid.UUID
    actor_id: uuid.UUID = SYSTEM_ACTOR_ID


# ── Handler ─────────────────────────────────────────────────────────
class ValidateRDRCandidateHandler:
    """Application handler for RDB candidate validation."""

    VALIDATOR_VERSION = "1.0.0"

    def __init__(
        self,
        document_repo,
        candidate_loader: CandidateLoader,
        validation_run_writer: ValidationRunWriter,
        finding_writer: FindingWriter,
        business_record_loader: BusinessRecordLoader | None = None,
    ) -> None:
        self._document_repo = document_repo
        self._candidate_loader = candidate_loader
        self._run_writer = validation_run_writer
        self._finding_writer = finding_writer
        self._business_loader = business_record_loader

    def handle(self, cmd: ValidateRDRCandidateCommand) -> dict:
        """Execute the validation use case."""
        # 1. Load document
        document = self._document_repo.get_by_id(cmd.document_id)
        if document is None:
            raise DocumentNotFoundError(
                f"Document {cmd.document_id} not found."
            )

        # 2. Idempotency check
        if self._run_writer.exists_completed_for_document(
            cmd.document_id, cmd.validation_run_id
        ):
            return {"status": "completed", "document_id": str(cmd.document_id)}

        # 3. Create or load ValidationRun
        validation_run = self._run_writer.get_by_document_and_run_id(
            cmd.document_id, cmd.validation_run_id
        )
        if validation_run is None:
            validation_run = ValidationRun(
                id=cmd.validation_run_id,
                document_id=cmd.document_id,
                extraction_run_id=cmd.extraction_run_id,
                validator_name="rdb_validation_v1",
                validator_version=self.VALIDATOR_VERSION,
            )
        elif validation_run.status == ValidationRunStatus.RUNNING:
            return {"status": "running", "document_id": str(cmd.document_id)}
        elif validation_run.status == ValidationRunStatus.FAILED:
            return {"status": "failed", "document_id": str(cmd.document_id)}

        # 4. Transition to RUNNING
        if validation_run.status == ValidationRunStatus.PENDING:
            validation_run.start()
            self._run_writer.save(validation_run)

        # 5. Load candidate data
        try:
            candidate_data = self._candidate_loader.load(cmd.extraction_run_id)
        except Exception as exc:
            self._fail_run(validation_run, "CANDIDATE_LOAD_ERROR", str(exc))
            raise

        # 6. Run field validation
        findings: list[ValidationFinding] = []
        field_results: list[FieldValidationResult] = []

        family = candidate_data.get("certificate_family")
        if family:
            family_findings, family_field_results = _validate_family_fields(
                family, candidate_data
            )
            findings.extend(family_findings)
            field_results.extend(family_field_results)

        # 7. Run cross-field validation
        cross_findings = _validate_cross_fields(family, candidate_data)
        findings.extend(cross_findings)

        # 8. Identity comparison (if business record available)
        identity_result: IdentityComparisonResult | None = None
        if self._business_loader and document.owner_id:
            try:
                business = self._business_loader.load(document.owner_id)
                if business:
                    identity_result = _compare_identity(candidate_data, business)
                    # Add identity findings
                    if identity_result.result.value == "mismatch":
                        findings.append(ValidationFinding(
                            field="identity",
                            code="BUSINESS_IDENTITY_MISMATCH",
                            severity="error",
                            message="Candidate does not match the authorized business record.",
                            requires_review=False,
                        ))
                    elif identity_result.result.value == "insufficient_evidence":
                        findings.append(ValidationFinding(
                            field="identity",
                            code="INSUFFICIENT_IDENTITY_EVIDENCE",
                            severity="review",
                            message="Insufficient evidence to determine identity match.",
                            requires_review=True,
                        ))
            except Exception:
                logger.warning("Identity comparison failed", exc_info=True)

        # 9. Determine overall outcome
        outcome = _determine_outcome(findings, identity_result)

        # 10. Persist findings
        try:
            identity_dict = None
            if identity_result:
                identity_dict = {
                    "result": identity_result.result.value,
                    "strength": identity_result.strength.value,
                    "matched_fields": list(identity_result.matched_fields),
                    "mismatched_fields": list(identity_result.mismatched_fields),
                    "reasons": list(identity_result.reasons),
                }
            self._finding_writer.save_findings(
                validation_run_id=validation_run.id,
                document_id=cmd.document_id,
                extraction_run_id=cmd.extraction_run_id,
                findings=findings,
                field_results=field_results,
                overall_result=outcome.value,
                identity_comparison=identity_dict,
            )
        except Exception as exc:
            self._fail_run(
                validation_run, "FINDING_PERSISTENCE_ERROR", str(exc)
            )
            raise

        # 11. Complete validation run
        validation_run.complete(outcome)
        self._run_writer.save(validation_run)

        return {
            "status": "completed",
            "document_id": str(cmd.document_id),
            "validation_result": outcome.value,
        }

    def _fail_run(
        self,
        validation_run: ValidationRun,
        error_code: str,
        error_message: str,
    ) -> None:
        try:
            if validation_run.status == ValidationRunStatus.RUNNING:
                validation_run.fail(error_code, error_message)
                self._run_writer.save(validation_run)
        except Exception:
            logger.exception(
                "Failed to mark ValidationRun as FAILED.",
                extra={"run_id": str(validation_run.id)},
            )


# ── Field validation logic ─────────────────────────────────────────

def _validate_family_fields(
    family: str, candidate: dict
) -> tuple[list[ValidationFinding], list[FieldValidationResult]]:
    """Run family-specific field validation."""
    from domain.documents.rdb_certificate import get_schema, RDBCertificateFamily

    findings: list[ValidationFinding] = []
    field_results: list[FieldValidationResult] = []

    try:
        fam = RDBCertificateFamily(family)
    except ValueError:
        return findings, field_results

    schema = get_schema(fam)

    for field_def in schema:
        value = candidate.get(field_def.field_name)
        result = _validate_single_field(field_def, value, candidate, fam)
        field_results.append(result)

        # Generate findings for invalid/missing required fields
        if result.status.value == "invalid":
            findings.append(ValidationFinding(
                field=field_def.field_name,
                code=f"INVALID_{field_def.field_name.upper()}",
                severity="error",
                message=f"Field {field_def.field_name} has an invalid value.",
                actual_value=str(value) if value else None,
                evidence_reference=result.evidence_reference,
            ))
        elif result.status.value == "missing" and field_def.requiredness.value == "required":
            findings.append(ValidationFinding(
                field=field_def.field_name,
                code="REQUIRED_FIELD_MISSING",
                severity="error",
                message=f"Required field {field_def.field_name} is missing.",
                requires_review=False,
            ))
        elif result.status.value == "ambiguous":
            findings.append(ValidationFinding(
                field=field_def.field_name,
                code="AMBIGUOUS_FIELD",
                severity="review",
                message=f"Field {field_def.field_name} has ambiguous value.",
                requires_review=True,
            ))
        elif result.status.value == "requires_review":
            findings.append(ValidationFinding(
                field=field_def.field_name,
                code=f"REVIEW_{field_def.field_name.upper()}",
                severity="review",
                message=f"Field {field_def.field_name} requires review.",
                requires_review=True,
            ))

    return findings, field_results


def _validate_single_field(
    field_def, value, candidate: dict, family
) -> FieldValidationResult:
    """Validate a single field value."""
    from domain.documents.rdb_certificate import (
        RDBFieldRequiredness,
        RDBFieldSemanticType,
        RDBCertificateFamily,
    )

    # Missing check
    if value is None or (isinstance(value, str) and not value.strip()):
        if field_def.requiredness == RDBFieldRequiredness.REQUIRED:
            return FieldValidationResult(
                field=field_def.field_name,
                status=FieldStatus.MISSING,
            )
        return FieldValidationResult(
            field=field_def.field_name,
            status=FieldStatus.NOT_APPLICABLE,
        )

    str_value = str(value).strip()

    # Semantic type validation
    if field_def.semantic_type == RDBFieldSemanticType.DATE:
        if not _is_valid_date(str_value):
            return FieldValidationResult(
                field=field_def.field_name,
                status=FieldStatus.INVALID,
                candidate_value=str_value,
            )

    elif field_def.semantic_type == RDBFieldSemanticType.EMAIL:
        if not _is_valid_email(str_value):
            return FieldValidationResult(
                field=field_def.field_name,
                status=FieldStatus.REQUIRES_REVIEW,
                candidate_value=str_value,
            )

    elif field_def.semantic_type == RDBFieldSemanticType.PHONE:
        if not _is_valid_phone(str_value):
            return FieldValidationResult(
                field=field_def.field_name,
                status=FieldStatus.REQUIRES_REVIEW,
                candidate_value=str_value,
            )

    elif field_def.field_name == "legal_form" and family == RDBCertificateFamily.DOMESTIC_COMPANY:
        normalized = str_value.lower().replace(" ", "_").replace("-", "_")
        if normalized not in VALID_DOMESTIC_LEGAL_FORMS:
            return FieldValidationResult(
                field=field_def.field_name,
                status=FieldStatus.REQUIRES_REVIEW,
                candidate_value=str_value,
            )

    elif field_def.field_name in ("legal_name", "business_name"):
        if _is_ocr_garbage(str_value):
            return FieldValidationResult(
                field=field_def.field_name,
                status=FieldStatus.INVALID,
                candidate_value=str_value,
            )

    return FieldValidationResult(
        field=field_def.field_name,
        status=FieldStatus.VALID,
        candidate_value=str_value,
    )


# ── Cross-field validation ─────────────────────────────────────────

def _validate_cross_fields(family: str | None, candidate: dict) -> list[ValidationFinding]:
    """Run cross-field validation rules."""
    findings: list[ValidationFinding] = []

    reg_date = candidate.get("registration_date")
    issue_date = candidate.get("issue_date")
    printing_date = candidate.get("printing_date")

    if reg_date and issue_date:
        if _is_valid_date(reg_date) and _is_valid_date(issue_date):
            if _parse_date(reg_date) > _parse_date(issue_date):
                findings.append(ValidationFinding(
                    field="registration_date",
                    code="CROSS_FIELD_CONFLICT",
                    severity="error",
                    message="Registration date is after issue date.",
                    actual_value=reg_date,
                ))

    if reg_date and printing_date:
        if _is_valid_date(reg_date) and _is_valid_date(printing_date):
            if _parse_date(reg_date) > _parse_date(printing_date):
                findings.append(ValidationFinding(
                    field="registration_date",
                    code="CROSS_FIELD_CONFLICT",
                    severity="warning",
                    message="Registration date is after printing date.",
                    actual_value=reg_date,
                ))

    # Foreign company should have parent company info
    if family == "foreign_company":
        pc = candidate.get("parent_company")
        if not pc or (isinstance(pc, dict) and not pc.get("parent_company_name")):
            findings.append(ValidationFinding(
                field="parent_company_name",
                code="REQUIRED_FIELD_MISSING",
                severity="review",
                message="Parent company information is missing for a foreign company.",
                requires_review=True,
            ))

    # Activities validation
    activities = candidate.get("business_activities")
    if activities and isinstance(activities, list):
        has_main = any(
            a.get("is_main") if isinstance(a, dict) else False
            for a in activities
        )
        if not has_main and len(activities) > 1:
            findings.append(ValidationFinding(
                field="business_activities",
                code="INVALID_ACTIVITY_STRUCTURE",
                severity="warning",
                message="No main business activity distinguished.",
            ))

    return findings


# ── Identity comparison ────────────────────────────────────────────

def _compare_identity(candidate: dict, business: dict) -> IdentityComparisonResult:
    """Compare candidate against LinkaPro business record."""
    matched: list[str] = []
    mismatched: list[str] = []
    supporting: list[str] = []
    reasons: list[str] = []

    # Primary: registration_identifier (exact match)
    cand_reg_id = _normalize_for_comparison(candidate.get("registration_identifier"))
    biz_reg_id = _normalize_for_comparison(business.get("registration_identifier"))

    if cand_reg_id and biz_reg_id:
        if cand_reg_id == biz_reg_id:
            matched.append("registration_identifier")
            reasons.append("exact registration identifier match")
        else:
            mismatched.append("registration_identifier")
            reasons.append("registration identifier mismatch")

    # Primary: legal_name (deterministic comparison)
    cand_name = _normalize_for_comparison(candidate.get("legal_name"))
    biz_name = _normalize_for_comparison(business.get("legal_name"))

    if cand_name and biz_name:
        if cand_name == biz_name:
            matched.append("legal_name")
            reasons.append("compatible legal name")
        else:
            mismatched.append("legal_name")
            reasons.append("legal name mismatch")

    # Supporting fields
    for field in ("registered_address", "phone", "email"):
        cand_val = _normalize_for_comparison(candidate.get(field))
        biz_val = _normalize_for_comparison(business.get(field))
        if cand_val and biz_val and cand_val == biz_val:
            supporting.append(field)

    # Determine strength
    if "registration_identifier" in matched and "legal_name" in matched:
        strength = IdentityStrength.STRONG
    elif "registration_identifier" in matched or "legal_name" in matched:
        strength = IdentityStrength.MEDIUM
    elif supporting:
        strength = IdentityStrength.WEAK
    else:
        strength = IdentityStrength.WEAK

    # Determine result
    if mismatched:
        if "registration_identifier" in mismatched:
            result = IdentityMatchResult.MISMATCH
        elif len(mismatched) > 1:
            result = IdentityMatchResult.MISMATCH
        else:
            result = IdentityMatchResult.PARTIAL_MATCH
    elif matched:
        result = IdentityMatchResult.MATCH
    elif supporting:
        result = IdentityMatchResult.PARTIAL_MATCH
    else:
        result = IdentityMatchResult.INSUFFICIENT_EVIDENCE

    return IdentityComparisonResult(
        result=result,
        strength=strength,
        matched_fields=tuple(matched),
        mismatched_fields=tuple(mismatched),
        supporting_fields=tuple(supporting),
        reasons=tuple(reasons),
    )


def _normalize_for_comparison(value) -> str | None:
    """Normalize a value for deterministic comparison."""
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    # Collapse whitespace, lowercase
    import re
    s = re.sub(r"\s+", " ", s).lower()
    return s


# ── Outcome determination ──────────────────────────────────────────

def _determine_outcome(
    findings: list[ValidationFinding],
    identity: IdentityComparisonResult | None,
) -> ValidationOutcome:
    """Determine overall validation outcome from findings and identity."""
    has_error = any(
        (f.severity.value if hasattr(f.severity, 'value') else f.severity) == "error"
        for f in findings
    )
    has_review = any(
        (f.severity.value if hasattr(f.severity, 'value') else f.severity) == "review"
        or f.requires_review
        for f in findings
    )

    # Identity-based decisions
    if identity:
        if identity.result.value == "mismatch":
            return ValidationOutcome.REJECTED
        if identity.result.value == "insufficient_evidence" and not has_error:
            return ValidationOutcome.REQUIRES_REVIEW

    if has_error:
        return ValidationOutcome.REJECTED

    if has_review:
        return ValidationOutcome.REQUIRES_REVIEW

    return ValidationOutcome.VALIDATED


# ── Helpers ────────────────────────────────────────────────────────

def _is_valid_date(value: str) -> bool:
    """Check if a string looks like a valid date."""
    return _parse_date(value) is not None


def _parse_date(value: str):
    """Try to parse a date string. Returns datetime or None."""
    from datetime import datetime
    formats = ["%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d %B %Y", "%B %d, %Y"]
    for fmt in formats:
        try:
            return datetime.strptime(value.strip(), fmt)
        except (ValueError, TypeError):
            continue
    return None


def _is_valid_email(value: str) -> bool:
    """Basic email syntax check."""
    import re
    return bool(re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", value))


def _is_valid_phone(value: str) -> bool:
    """Basic phone structure check."""
    import re
    digits = re.sub(r"[^\d]", "", value)
    return len(digits) >= 7


def _is_ocr_garbage(value: str) -> bool:
    """Check if a value looks like OCR garbage."""
    if not value:
        return False
    # Only punctuation/special chars
    alpha_count = sum(1 for c in value if c.isalpha())
    if alpha_count == 0 and len(value) > 1:
        return True
    # Very short numeric-only where name expected
    if value.isdigit() and len(value) < 3:
        return True
    return False
