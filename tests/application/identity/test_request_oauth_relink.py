"""RequestOAuthRelinkUseCase is a fail-closed stub: every call raises."""

import uuid

import pytest

from application.identity.errors import OAuthRelinkRequiresStepUp
from application.identity.oauth.request_oauth_relink import (
    RequestOAuthRelinkCommand,
    RequestOAuthRelinkUseCase,
)
from domain.identity.oauth import OAuthProvider


def test_request_oauth_relink_always_raises_step_up_required():
    use_case = RequestOAuthRelinkUseCase()
    with pytest.raises(OAuthRelinkRequiresStepUp, match="step-up"):
        use_case.execute(
            RequestOAuthRelinkCommand(
                target_user_id=uuid.uuid4(),
                provider=OAuthProvider.GOOGLE,
                provider_user_id="google-rel-123",
            )
        )
