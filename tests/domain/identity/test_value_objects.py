import pytest

from domain.identity.account import PersonName
from domain.identity.credentials import (
    Email,
    InvalidEmailError,
    PasswordHash,
    PasswordPolicy,
    PlainPassword,
    WeakPasswordError,
)
from domain.identity.mfa import TOTPSecret
from domain.identity.oauth import OAuthAccessToken, OAuthRefreshToken
from domain.identity.shared import InvalidSecurityReasonError, SecurityReason
from domain.identity.verification import EmailVerificationToken


class TestEmail:
    def test_valid_email(self):
        email = Email("user@example.com")
        assert str(email) == "user@example.com"

    def test_email_is_normalized(self):
        email = Email(" USER@Example.COM ")
        assert email.value == "user@example.com"
        assert str(email) == "user@example.com"

    def test_invalid_email_raises_error(self):
        with pytest.raises(InvalidEmailError):
            Email("not-an-email")

    def test_invalid_email_error_does_not_expose_raw_email(self):
        raw_email = " not-an-email@example .com "
        with pytest.raises(InvalidEmailError) as exc_info:
            Email(raw_email)
        assert raw_email not in str(exc_info.value)

    def test_email_longer_than_254_characters_is_rejected(self):
        too_long = f"{'a' * 245}@example.com"

        with pytest.raises(InvalidEmailError, match="Email is too long"):
            Email(too_long)

    @pytest.mark.parametrize(
        "invalid",
        ["plain", "missing@tld", "@missing-user.com", "spaces in@email.com", ""],
    )
    def test_various_invalid_emails(self, invalid):
        with pytest.raises(InvalidEmailError):
            Email(invalid)

    @pytest.mark.parametrize(
        "invalid",
        [
            "a@b..com",  # consecutive dots in the domain
            "a@b.com.",  # trailing dot in the domain
            "a@.com",  # leading dot in the domain
            "a@-b.com",  # hyphen-leading domain label
            "a@b-.com",  # hyphen-trailing domain label
            "a@b.-com",  # hyphen-leading second label
            "a@b..c.com",  # empty domain label between dots
            "a..b@example.com",  # consecutive dots in the local part
            ".a@example.com",  # leading dot in the local part
            "a.@example.com",  # trailing dot in the local part
            "a@@example.com",  # multiple @ separators
            "a@b",  # no TLD dot
        ],
    )
    def test_malformed_addresses_are_rejected(self, invalid):
        with pytest.raises(InvalidEmailError):
            Email(invalid)

    @pytest.mark.parametrize(
        "valid",
        [
            "user@example.com",
            "user.name+tag@sub.example.co.uk",
            "a-b@c-d.example.com",
            "123@example.com",
            "u@t.co",
            "mixedcase.user@example.com",
        ],
    )
    def test_well_formed_addresses_are_accepted(self, valid):
        assert Email(valid).value == valid

    def test_domain_label_length_limit(self):
        assert Email(f"a@{'b' * 63}.com").value

        with pytest.raises(InvalidEmailError):
            Email(f"a@{'b' * 64}.com")

    def test_local_part_length_limit(self):
        assert Email(f"{'a' * 64}@example.com").value

        with pytest.raises(InvalidEmailError):
            Email(f"{'a' * 65}@example.com")


class TestPersonName:
    def test_strips_names(self):
        name = PersonName(" John ", " Doe ")
        assert name.first_name == "John"
        assert name.last_name == "Doe"

    def test_full_name(self):
        name = PersonName("John", "Doe")
        assert name.full_name == "John Doe"

    @pytest.mark.parametrize(
        ("first_name", "last_name"),
        [("", "Doe"), ("   ", "Doe"), ("John", ""), ("John", "   ")],
    )
    def test_rejects_empty_names(self, first_name, last_name):
        with pytest.raises(ValueError, match="cannot be empty"):
            PersonName(first_name, last_name)


class TestPlainPassword:
    def test_strong_password_accepted(self):
        pwd = PlainPassword("StrongPass1!")
        assert isinstance(pwd, PlainPassword)

    def test_password_with_trailing_whitespace_is_rejected(self):
        with pytest.raises(WeakPasswordError, match="whitespace"):
            PlainPassword("Password1 ")

    def test_password_with_leading_whitespace_is_rejected(self):
        with pytest.raises(WeakPasswordError, match="whitespace"):
            PlainPassword(" Password1!")

    def test_too_short_raises_error(self):
        password = PlainPassword("Short1")
        with pytest.raises(WeakPasswordError, match="at least 8 characters"):
            PasswordPolicy.validate(password)

    def test_missing_uppercase_raises_error(self):
        password = PlainPassword("nouppercase1!")
        with pytest.raises(WeakPasswordError, match="uppercase"):
            PasswordPolicy.validate(password)

    def test_missing_lowercase_raises_error(self):
        password = PlainPassword("NOLOWERCASE1!")
        with pytest.raises(WeakPasswordError, match="lowercase"):
            PasswordPolicy.validate(password)

    def test_missing_digit_raises_error(self):
        password = PlainPassword("NoDigitHere!")
        with pytest.raises(WeakPasswordError, match="digit"):
            PasswordPolicy.validate(password)

    def test_missing_special_character_raises_error(self):
        password = PlainPassword("NoSpecial1")
        with pytest.raises(WeakPasswordError, match="special character"):
            PasswordPolicy.validate(password)

    def test_whitespace_cannot_satisfy_special_character_rule(self):
        with pytest.raises(WeakPasswordError):
            PlainPassword("Password1 ")

    def test_too_long_raises_error(self):
        password = PlainPassword("A1!" + "a" * 126)
        with pytest.raises(WeakPasswordError, match="at most 128 characters"):
            PasswordPolicy.validate(password)

    def test_str_representation_is_masked(self):
        pwd = PlainPassword("Secret123!")
        assert str(pwd) == "******"

    def test_repr_representation_is_masked(self):
        secret = "Secret123!"
        pwd = PlainPassword(secret)
        assert secret not in repr(pwd)

    def test_str_and_repr_do_not_expose_secret(self):
        secret = "Password1!"
        password = PlainPassword(secret)
        assert secret not in str(password)
        assert secret not in repr(password)

    @pytest.mark.parametrize(
        "secret", ["Password1!\n", "Password1!\r", "Pass\tword1!", "Password1!\x00"]
    )
    def test_control_characters_are_rejected(self, secret):
        with pytest.raises(WeakPasswordError) as exc_info:
            PlainPassword(secret)
        assert secret not in str(exc_info.value)

    def test_fingerprint_does_not_expose_secret(self):
        secret = "Password1!"
        password = PlainPassword(secret)
        assert password.fingerprint().startswith("sha256:")
        assert secret not in password.fingerprint()


class TestPasswordHash:
    def test_str_and_repr_are_masked(self):
        secret_hash = "pbkdf2_sha256$secret_hash"
        password_hash = PasswordHash(secret_hash)
        assert str(password_hash) == "******"
        assert secret_hash not in repr(password_hash)

    def test_purpose_specific_reveal_is_explicit(self):
        secret_hash = "pbkdf2_sha256$secret_hash"
        password_hash = PasswordHash(secret_hash)
        assert password_hash.reveal_for_password_verification() == secret_hash

    @pytest.mark.parametrize(
        "secret_hash", ["hash\nvalue", "hash\rvalue", "hash\tvalue", "hash\x00value"]
    )
    def test_control_characters_are_rejected(self, secret_hash):
        with pytest.raises(ValueError) as exc_info:
            PasswordHash(secret_hash)
        assert secret_hash not in str(exc_info.value)

    def test_fingerprint_is_stable_and_non_reversible(self):
        secret_hash = "pbkdf2_sha256$secret_hash"
        same = PasswordHash(secret_hash)
        duplicate = PasswordHash(secret_hash)
        different = PasswordHash("pbkdf2_sha256$other_hash")
        assert same.fingerprint().startswith("sha256:")
        assert secret_hash not in same.fingerprint()
        assert same.fingerprint() == duplicate.fingerprint()
        assert same.fingerprint() != different.fingerprint()


class TestTOTPSecret:
    def test_normalizes_to_uppercase(self):
        secret = TOTPSecret("abcdabcdabcdabcd")
        assert secret.reveal_for_totp_verification() == "ABCDABCDABCDABCD"

    def test_too_short_secret_is_rejected(self):
        with pytest.raises(ValueError, match="at least 16 characters"):
            TOTPSecret("ABCDABCD")

    @pytest.mark.parametrize(
        "secret",
        [
            "ABCDABCDABCDABC=",
            "ABCDABCDABCDABCD===",
            "JBSWY3DPEHPK3PX0",
        ],
    )
    def test_malformed_base32_secret_is_rejected(self, secret):
        with pytest.raises(ValueError, match="Invalid TOTP secret format"):
            TOTPSecret(secret)

    def test_str_and_repr_are_masked(self):
        secret = "JBSWY3DPEHPK3PXP"
        totp_secret = TOTPSecret(secret)
        assert str(totp_secret) == "******"
        assert secret not in repr(totp_secret)
        assert secret not in str(totp_secret)

    def test_purpose_specific_reveal_is_explicit(self):
        secret = "JBSWY3DPEHPK3PXP"
        totp_secret = TOTPSecret(secret)
        assert totp_secret.reveal_for_totp_verification() == secret

    @pytest.mark.parametrize(
        "secret",
        [
            "JBSWY3DPEHPK3PXP\n",
            "JBSWY3DPEHPK3PXP\r",
            "JBSWY3DPEHPK3PXP\t",
            "JBSWY3DPEHPK3PXP\x00",
        ],
    )
    def test_control_characters_are_rejected(self, secret):
        with pytest.raises(ValueError) as exc_info:
            TOTPSecret(secret)
        assert secret not in str(exc_info.value)

    def test_fingerprint_does_not_expose_secret(self):
        secret = "JBSWY3DPEHPK3PXP"
        totp_secret = TOTPSecret(secret)
        assert totp_secret.fingerprint().startswith("sha256:")
        assert secret not in totp_secret.fingerprint()


class TestPasswordPolicy:
    @pytest.mark.parametrize(
        "password",
        [
            "Password123!",  # normalizes to "password123"
            "Passw0rd!",  # normalizes to "passw0rd"
            "Qwerty1!",  # normalizes to "qwerty1"
            "Monkey1!",  # normalizes to "monkey1"
        ],
    )
    def test_common_passwords_are_rejected_even_with_variant_casing(self, password):
        with pytest.raises(WeakPasswordError, match="common"):
            PasswordPolicy.validate(PlainPassword(password))

    def test_non_common_strong_password_is_accepted(self):
        PasswordPolicy.validate(PlainPassword("V3ryStr0ng!Pass"))

    def test_password_containing_account_email_local_part_is_rejected(self):
        with pytest.raises(WeakPasswordError, match="email"):
            PasswordPolicy.validate(
                PlainPassword("User2024!"), email="user@example.com"
            )

    def test_password_containing_full_email_is_rejected(self):
        with pytest.raises(WeakPasswordError, match="email"):
            PasswordPolicy.validate(
                PlainPassword("Ab@Example.com1!"), email="ab@example.com"
            )

    def test_short_local_part_does_not_block_unrelated_password(self):
        # Two- and three-character local parts are too short to be meaningful
        # similarity signals ("Anderson2024!" is fine for and@example.com).
        PasswordPolicy.validate(PlainPassword("XyZ2024!"), email="ab@example.com")
        PasswordPolicy.validate(PlainPassword("Anderson2024!"), email="and@example.com")

    def test_email_check_is_skipped_when_no_email_provided(self):
        PasswordPolicy.validate(PlainPassword("User2024!"))


class TestOAuthTokenValues:
    @pytest.mark.parametrize("token_cls", [OAuthAccessToken, OAuthRefreshToken])
    def test_str_and_repr_are_masked(self, token_cls):
        secret = "oauth-secret"
        token = token_cls(secret)
        assert str(token) == "******"
        assert secret not in str(token)
        assert secret not in repr(token)
        assert token.reveal_for_provider_sync() == secret

    @pytest.mark.parametrize("token_cls", [OAuthAccessToken, OAuthRefreshToken])
    def test_empty_values_are_rejected(self, token_cls):
        with pytest.raises(ValueError, match="cannot be empty"):
            token_cls("")

    @pytest.mark.parametrize("token_cls", [OAuthAccessToken, OAuthRefreshToken])
    @pytest.mark.parametrize(
        "secret", ["oauth\nsecret", "oauth\rsecret", "oauth\tsecret", "oauth\x00secret"]
    )
    def test_control_characters_are_rejected(self, token_cls, secret):
        with pytest.raises(ValueError) as exc_info:
            token_cls(secret)
        assert secret not in str(exc_info.value)

    @pytest.mark.parametrize("token_cls", [OAuthAccessToken, OAuthRefreshToken])
    def test_fingerprint_is_stable_and_non_reversible(self, token_cls):
        secret = "oauth-secret"
        same = token_cls(secret)
        duplicate = token_cls(secret)
        different = token_cls("different-oauth-secret")
        assert same.fingerprint().startswith("sha256:")
        assert secret not in same.fingerprint()
        assert same.fingerprint() == duplicate.fingerprint()
        assert same.fingerprint() != different.fingerprint()


class TestSinglePurposeSecretAccessors:
    """Each secret type exposes exactly ONE purpose-named accessor.

    The deprecated generic aliases (``raw_value``/``reveal``) were removed so
    there is no second name for the same value that could be misused in logs
    or serialization (T5). ``SecretValue`` (the base) is now accessor-free by
    design — each subclass must define its own purpose-named accessor, which
    is what keeps the reveal path explicit.
    """

    @pytest.mark.parametrize(
        "factory,purpose_accessor",
        [
            (
                lambda: PasswordHash("pbkdf2_sha256$hash"),
                "reveal_for_password_verification",
            ),
            (lambda: TOTPSecret("JBSWY3DPEHPK3PXP"), "reveal_for_totp_verification"),
            (lambda: OAuthAccessToken("oauth-secret"), "reveal_for_provider_sync"),
            (lambda: OAuthRefreshToken("oauth-secret"), "reveal_for_provider_sync"),
            (
                lambda: EmailVerificationToken("evt-secret"),
                "reveal_for_email_verification",
            ),
        ],
    )
    def test_purpose_named_accessor_is_the_only_reveal_path(
        self, factory, purpose_accessor
    ):
        value = factory()
        assert getattr(value, purpose_accessor) is not None
        # The generic aliases must be gone — two names for one value invite a
        # logging mistake.
        assert not hasattr(value, "raw_value")
        assert not hasattr(value, "reveal")

    def test_plain_password_never_exposes_generic_aliases(self):
        # PlainPassword reads its plaintext through the public ``value`` field
        # (never stored) and has no purpose-named reveal; it must not grow the
        # generic aliases either.
        assert not hasattr(PlainPassword, "raw_value")
        assert not hasattr(PlainPassword, "reveal")

    def test_secret_value_base_class_has_no_generic_reveal_alias(self):
        from domain.identity.shared import SecretValue

        assert not hasattr(SecretValue, "raw_value")
        assert not hasattr(SecretValue, "reveal")


class TestSecurityReason:
    def test_reason_is_normalized(self):
        reason = SecurityReason(" User requested account closure ")
        assert str(reason) == "User requested account closure"

    @pytest.mark.parametrize(
        "reason",
        [
            "",
            "   ",
            "contains password",
            "contains passphrase",
            "contains token",
            "contains secret",
            "contains credential",
            "contains totp",
            "contains otp",
            "contains 2fa",
            "contains refresh",
            "contains recovery",
            "contains backup",
            "contains grant",
        ],
    )
    def test_empty_or_secret_like_reason_is_rejected(self, reason):
        with pytest.raises(InvalidSecurityReasonError):
            SecurityReason(reason)

    @pytest.mark.parametrize(
        "reason",
        [
            "Password reset requested",
            "Recovery codes reissued",
            "2FA disabled by support",
            "Otp verification failed",
            "Backup codes generated",
            "Grant approval needed",
            "TOTP re-enrollment",
            "Refresh grant revoked",
            "Secret rotation incident",
            "Credential issue reported",
            "Passphrase change requested",
            "Api token leaked",
        ],
    )
    def test_secret_like_fragments_are_rejected_case_insensitively_and_anywhere(
        self, reason
    ):
        with pytest.raises(InvalidSecurityReasonError):
            SecurityReason(reason)

    @pytest.mark.parametrize(
        "reason",
        [
            "support request",
            "terms violation",
            "spam signup",
            "user requested account closure",
            "duplicate account",
            "fraud investigation",
        ],
    )
    def test_benign_reasons_are_accepted(self, reason):
        assert SecurityReason(reason).value == reason
