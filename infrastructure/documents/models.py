"""Infrastructure documents models — re-exports from interface.

CanonicalDocument lives in interface/documents/models.py as part of
the documents Django app.  This module re-exports it for convenience
in infrastructure code.
"""

from interface.documents.models import CanonicalDocument  # noqa: F401
