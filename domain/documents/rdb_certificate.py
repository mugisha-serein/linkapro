"""RDB certificate family classification and field schemas.

Increment 37 introduces the three supported RDB business-registration
certificate families.  Each family has a specific extraction schema
defining which canonical fields are applicable.

The classifier determines the family; the extractor uses the
family-specific schema to extract candidate data.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class RDBCertificateFamily(str, Enum):
    """Supported RDB business-registration certificate families.

    Only three families are supported.  Documents that cannot be
    safely classified return UNCLASSIFIED as a classification result,
    not a new domain certificate type.
    """

    ENTERPRISE = "enterprise"
    DOMESTIC_COMPANY = "domestic_company"
    FOREIGN_COMPANY = "foreign_company"


class RDBFieldSemanticType(str, Enum):
    """Semantic types for extracted fields."""

    STRING = "string"
    DATE = "date"
    PHONE = "phone"
    EMAIL = "email"
    ADDRESS = "address"
    ARRAY = "array"
    PERSON = "person"


class RDBFieldRequiredness(str, Enum):
    """Whether a field is required for the family."""

    REQUIRED = "required"
    OPTIONAL = "optional"


@dataclass(frozen=True)
class RDBFieldDefinition:
    """Definition of a canonical RDB field within a certificate family."""

    field_name: str
    semantic_type: RDBFieldSemanticType
    aliases: tuple[str, ...] = ()
    requiredness: RDBFieldRequiredness = RDBFieldRequiredness.OPTIONAL
    extraction_hint: str = ""


# ── Enterprise schema ──────────────────────────────────────────────

ENTERPRISE_FIELDS = (
    RDBFieldDefinition("legal_name", RDBFieldSemanticType.STRING,
                       aliases=("Enterprise Name", "Company Name", "Business Name"),
                       requiredness=RDBFieldRequiredness.REQUIRED),
    RDBFieldDefinition("business_name", RDBFieldSemanticType.STRING,
                       aliases=("Business Name",)),
    RDBFieldDefinition("registration_identifier", RDBFieldSemanticType.STRING,
                       aliases=("Company Code/TIN", "Company Code", "TIN", "Registration Number"),
                       requiredness=RDBFieldRequiredness.REQUIRED),
    RDBFieldDefinition("registration_date", RDBFieldSemanticType.DATE,
                       aliases=("Registration Date", "Date of Registration"),
                       requiredness=RDBFieldRequiredness.REQUIRED),
    RDBFieldDefinition("issue_date", RDBFieldSemanticType.DATE,
                       aliases=("Date of Issue", "Issue Date")),
    RDBFieldDefinition("registered_address", RDBFieldSemanticType.ADDRESS,
                       aliases=("Registered Office Address", "Address", "Registered Address")),
    RDBFieldDefinition("phone", RDBFieldSemanticType.PHONE,
                       aliases=("Phone", "Telephone", "Tel")),
    RDBFieldDefinition("email", RDBFieldSemanticType.EMAIL,
                       aliases=("Email", "E-mail")),
    RDBFieldDefinition("po_box", RDBFieldSemanticType.STRING,
                       aliases=("P.O. Box", "PO Box", "P.O Box")),
    RDBFieldDefinition("responsible_person_name", RDBFieldSemanticType.STRING,
                       aliases=("Owner Name", "Business Owner", "Responsible Person")),
    RDBFieldDefinition("responsible_person_role", RDBFieldSemanticType.STRING,
                       aliases=()),
    RDBFieldDefinition("owner_identity_document_type", RDBFieldSemanticType.STRING,
                       aliases=("Identity Document Type",)),
    RDBFieldDefinition("owner_identity_document_number", RDBFieldSemanticType.STRING,
                       aliases=("Identity Document Number",)),
    RDBFieldDefinition("business_activities", RDBFieldSemanticType.ARRAY,
                       aliases=("Business Activity", "Main Business Activity",
                                "Other Business Activities")),
)

# ── Domestic Company schema ────────────────────────────────────────

DOMESTIC_COMPANY_FIELDS = (
    RDBFieldDefinition("legal_name", RDBFieldSemanticType.STRING,
                       aliases=("Company Name", "Enterprise Name"),
                       requiredness=RDBFieldRequiredness.REQUIRED),
    RDBFieldDefinition("registration_identifier", RDBFieldSemanticType.STRING,
                       aliases=("Company Code/TIN", "Company Code", "TIN", "Registration Number"),
                       requiredness=RDBFieldRequiredness.REQUIRED),
    RDBFieldDefinition("registration_date", RDBFieldSemanticType.DATE,
                       aliases=("Registration Date", "Date of Registration"),
                       requiredness=RDBFieldRequiredness.REQUIRED),
    RDBFieldDefinition("printing_date", RDBFieldSemanticType.DATE,
                       aliases=("Printing Date",)),
    RDBFieldDefinition("issue_date", RDBFieldSemanticType.DATE,
                       aliases=("Date of Issue", "Issue Date")),
    RDBFieldDefinition("category", RDBFieldSemanticType.STRING,
                       aliases=("Category",)),
    RDBFieldDefinition("legal_form", RDBFieldSemanticType.STRING,
                       aliases=("Type", "Legal Form", "Company Type")),
    RDBFieldDefinition("registered_address", RDBFieldSemanticType.ADDRESS,
                       aliases=("Registered Office Address", "Address", "Registered Address")),
    RDBFieldDefinition("phone", RDBFieldSemanticType.PHONE,
                       aliases=("Phone", "Telephone", "Tel")),
    RDBFieldDefinition("email", RDBFieldSemanticType.EMAIL,
                       aliases=("Email", "E-mail")),
    RDBFieldDefinition("po_box", RDBFieldSemanticType.STRING,
                       aliases=("P.O. Box", "PO Box", "P.O Box")),
    RDBFieldDefinition("responsible_person_name", RDBFieldSemanticType.STRING,
                       aliases=("Managing Director", "Director", "Managing Director Name")),
    RDBFieldDefinition("responsible_person_role", RDBFieldSemanticType.STRING,
                       aliases=()),
    RDBFieldDefinition("identity_document_type", RDBFieldSemanticType.STRING,
                       aliases=("Identity Document Type",)),
    RDBFieldDefinition("identity_document_number", RDBFieldSemanticType.STRING,
                       aliases=("Identity Document Number",)),
    RDBFieldDefinition("business_activities", RDBFieldSemanticType.ARRAY,
                       aliases=("Business Activity", "Main Business Activity",
                                "Other Business Activities")),
)

# ── Foreign Company schema ─────────────────────────────────────────

FOREIGN_COMPANY_FIELDS = (
    RDBFieldDefinition("legal_name", RDBFieldSemanticType.STRING,
                       aliases=("Company Name", "Foreign Company Name"),
                       requiredness=RDBFieldRequiredness.REQUIRED),
    RDBFieldDefinition("registration_identifier", RDBFieldSemanticType.STRING,
                       aliases=("Company Code/TIN", "Company Code", "TIN", "Registration Number"),
                       requiredness=RDBFieldRequiredness.REQUIRED),
    RDBFieldDefinition("registration_date", RDBFieldSemanticType.DATE,
                       aliases=("Registration Date", "Date of Registration"),
                       requiredness=RDBFieldRequiredness.REQUIRED),
    RDBFieldDefinition("issue_date", RDBFieldSemanticType.DATE,
                       aliases=("Date of Issue", "Issue Date")),
    RDBFieldDefinition("registered_address", RDBFieldSemanticType.ADDRESS,
                       aliases=("Registered Office Address", "Address", "Registered Address")),
    RDBFieldDefinition("phone", RDBFieldSemanticType.PHONE,
                       aliases=("Phone", "Telephone", "Tel")),
    RDBFieldDefinition("email", RDBFieldSemanticType.EMAIL,
                       aliases=("Email", "E-mail")),
    RDBFieldDefinition("responsible_person_name", RDBFieldSemanticType.STRING,
                       aliases=("Representative", "Foreign Company Representative")),
    RDBFieldDefinition("responsible_person_role", RDBFieldSemanticType.STRING,
                       aliases=()),
    RDBFieldDefinition("parent_company_name", RDBFieldSemanticType.STRING,
                       aliases=("Parent Company", "Parent Company Name")),
    RDBFieldDefinition("parent_company_incorporation_country", RDBFieldSemanticType.STRING,
                       aliases=("Country of Incorporation", "Incorporation Country")),
    RDBFieldDefinition("parent_company_address", RDBFieldSemanticType.STRING,
                       aliases=("Parent Company Address",)),
    RDBFieldDefinition("parent_company_registration_identifier", RDBFieldSemanticType.STRING,
                       aliases=("Parent Company Registration",)),
    RDBFieldDefinition("business_activities", RDBFieldSemanticType.ARRAY,
                       aliases=("Business Activity", "Main Business Activity",
                                "Other Business Activities")),
)

# ── Schema lookup ──────────────────────────────────────────────────

FAMILY_SCHEMAS: dict[RDBCertificateFamily, tuple[RDBFieldDefinition, ...]] = {
    RDBCertificateFamily.ENTERPRISE: ENTERPRISE_FIELDS,
    RDBCertificateFamily.DOMESTIC_COMPANY: DOMESTIC_COMPANY_FIELDS,
    RDBCertificateFamily.FOREIGN_COMPANY: FOREIGN_COMPANY_FIELDS,
}


def get_schema(family: RDBCertificateFamily) -> tuple[RDBFieldDefinition, ...]:
    """Return the field definitions for a certificate family."""
    return FAMILY_SCHEMAS[family]
