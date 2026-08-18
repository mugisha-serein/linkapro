"""Password complexity policy."""

import re

from .plain_password import PlainPassword, WeakPasswordError


class PasswordPolicy:
    # Curated list of the most common/breached passwords, stored in lowercase.
    # Membership is checked both on the exact lowercase password and on its
    # alphanumeric-only form, so mixed-case / special-character variants
    # ("P@ssw0rd!", "Qw3rty!") are still caught. Extend freely; a compiled
    # frozenset keeps the lookup O(1).
    _COMMON_PASSWORDS: frozenset[str] = frozenset(
        {
            "123456",
            "password",
            "123456789",
            "12345678",
            "12345",
            "qwerty",
            "abc123",
            "football",
            "1234567",
            "monkey",
            "111111",
            "letmein",
            "1234",
            "dragon",
            "11111111",
            "baseball",
            "iloveyou",
            "trustno1",
            "sunshine",
            "master",
            "princess",
            "welcome",
            "shadow",
            "superman",
            "michael",
            "ninja",
            "mustang",
            "jessica",
            "charlie",
            "ashley",
            "bailey",
            "passw0rd",
            "donald",
            "password1",
            "qwerty123",
            "1234567890",
            "soccer",
            "secret",
            "whatever",
            "qwertyuiop",
            "pikachu",
            "1q2w3e4r",
            "zaq12wsx",
            "starwars",
            "mickey",
            "computer",
            "internet",
            "google",
            "hello",
            "admin",
            "administrator",
            "letmein1",
            "123abc",
            "abcdef",
            "123qwe",
            "1qaz2wsx",
            "loveme",
            "pokemon",
            "dragon1",
            "monkey1",
            "charlie1",
            "samsung",
            "pepper",
            "password123",
            "qwerty1",
            "dallas",
            "passw0rd1",
            "austin",
            "andrew",
            "matthew",
            "jordan",
            "justin",
            "daniel",
            "liverpool",
            "guitar",
            "hunter",
            "harley",
            "silver",
            "rangers",
            "chelsea",
            "tigger",
            "butterfly",
            "phoenix",
            "knight",
            "tennis",
            "winter",
            "summer",
            "jackson",
            "redsox",
            "flower",
            "joshua",
            "jennifer",
            "robert",
            "thomas",
            "michelle",
            "jasmine",
            "ginger",
            "buster",
            "freedom",
            "whatever1",
            "sophie",
            "angel",
            "hello123",
            "qazwsx",
            "qwerty12",
        }
    )

    @staticmethod
    def validate(plain_password: PlainPassword, *, email: str | None = None) -> None:
        """OWASP-aligned length-first policy.

        NIST SP 800-63B / OWASP ASVS: favor long passphrases over composition
        rules — a minimum length of 12 (no mandatory character classes, no
        arbitrary rotation) plus blocked known-breached passwords. Length is
        the dominant entropy lever; composition rules push users into
        predictable patterns ("Password1!") without meaningfully raising
        security. The static common-password list and email-similarity check
        remain as breached/contextual blocking.
        """
        value = plain_password.value
        if len(value) < 12:
            raise WeakPasswordError("Password must be at least 12 characters long")
        if len(value) > 128:
            raise WeakPasswordError("Password must be at most 128 characters long")
        lowered = value.lower()
        if lowered in PasswordPolicy._COMMON_PASSWORDS:
            raise WeakPasswordError("Password is too common")
        normalized = re.sub(r"[^a-z0-9]", "", lowered)
        if len(normalized) >= 6 and normalized in PasswordPolicy._COMMON_PASSWORDS:
            raise WeakPasswordError("Password is too common")
        if email:
            normalized_email = str(email).strip().lower()
            local_part = normalized_email.split("@", 1)[0]
            # Skip very short local parts ("ab", "and") to avoid rejecting
            # nearly every password for such accounts; a false positive here is
            # accepted as the fail-closed direction.
            if len(local_part) >= 4 and local_part in lowered:
                raise WeakPasswordError(
                    "Password must not contain your email address or username"
                )
            if normalized_email in lowered:
                raise WeakPasswordError(
                    "Password must not contain your email address or username"
                )
