"""Document type — closed domain enum for the Documents bounded context."""

from enum import Enum


class DocumentType(str, Enum):
    """Controlled vocabulary of document types supported by the system.

    This enum is deliberately closed.  New values require an explicit
    domain decision and a corresponding migration.

    BUSINESS_REGISTRATION covers RDB enterprise / domestic-company
    registration certificates.  TAX_CERTIFICATE covers Rwandan tax
    compliance documents.  TRADE_LICENSE covers operating permits.
    OWNER_ID covers identity documents of the business owner.
    OTHER is a fallback for documents that do not fit the above
    categories and must receive manual review.
    """

    BUSINESS_REGISTRATION = "business_registration"
    TAX_CERTIFICATE = "tax_certificate"
    TRADE_LICENSE = "trade_license"
    OWNER_ID = "owner_id"
    OTHER = "other"
