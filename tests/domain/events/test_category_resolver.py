"""Comprehensive category resolver tests.

Covers:
- Every supported category with representative task names
- Ambiguous names (first-match wins)
- Unknown names (falls back to OTHER)
- Case differences (case-insensitive)
- Whitespace handling
- Repeated execution (deterministic)
- None/empty category with valid name
- Explicit valid category override
- Explicit invalid category falls back to auto-resolve
"""

import pytest

from domain.events.checklists.category_resolver import resolve_category
from domain.events.checklists.value_objects import ChecklistCategory


class TestCategoryResolverVenues:
    @pytest.mark.parametrize(
        "name",
        [
            "Book wedding venue",
            "Reserve reception hall",
            "Book venue",
            "Venue visit",
            "Site scouting",
            "Reserve banquet hall",
        ],
    )
    def test_venue_keywords(self, name):
        assert resolve_category(name) == ChecklistCategory.VENUE


class TestCategoryResolverCatering:
    @pytest.mark.parametrize(
        "name",
        [
            "Book caterer",
            "Catering service",
            "Menu selection",
            "Food tasting",
            "Dinner arrangement",
            "Lunch setup",
            "Buffet planning",
            "Dietary requirements",
        ],
    )
    def test_catering_keywords(self, name):
        assert resolve_category(name) == ChecklistCategory.CATERING


class TestCategoryResolverPhotography:
    @pytest.mark.parametrize(
        "name",
        [
            "Hire photographer",
            "Book video shoot",
            "Portrait session",
            "Photo album design",
            "Videographer booking",
        ],
    )
    def test_photography_keywords(self, name):
        assert resolve_category(name) == ChecklistCategory.PHOTOGRAPHY


class TestCategoryResolverDecor:
    @pytest.mark.parametrize(
        "name",
        [
            "Buy decorations",
            "Floral arrangements",
            "Centerpiece design",
            "Lighting setup",
            "Decoration purchase",
        ],
    )
    def test_decor_keywords(self, name):
        assert resolve_category(name) == ChecklistCategory.DECOR


class TestCategoryResolverEntertainment:
    @pytest.mark.parametrize(
        "name",
        [
            "Book DJ",
            "Hire band",
            "Karaoke setup",
            "Sound system rental",
            "Playlist creation",
            "Emcee booking",
        ],
    )
    def test_entertainment_keywords(self, name):
        assert resolve_category(name) == ChecklistCategory.ENTERTAINMENT


class TestCategoryResolverTransportation:
    @pytest.mark.parametrize(
        "name",
        [
            "Arrange transport",
            "Car rental booking",
            "Shuttle service",
            "Parking arrangements",
            "Valet service",
        ],
    )
    def test_transportation_keywords(self, name):
        assert resolve_category(name) == ChecklistCategory.TRANSPORTATION


class TestCategoryResolverGuestManagement:
    @pytest.mark.parametrize(
        "name",
        [
            "Prepare guest list",
            "Send invitations",
            "Manage RSVPs",
            "Seating arrangement",
            "Table assignments",
            "Headcount confirmation",
            "Invitation mailing",
        ],
    )
    def test_guest_management_keywords(self, name):
        assert resolve_category(name) == ChecklistCategory.GUEST_MANAGEMENT


class TestCategoryResolverFinance:
    @pytest.mark.parametrize(
        "name",
        [
            "Pay vendor invoice",
            "Settle budget",
            "Cost tracking",
            "Expense report",
            "Payment processing",
            "Receipt collection",
        ],
    )
    def test_finance_keywords(self, name):
        assert resolve_category(name) == ChecklistCategory.FINANCE


class TestCategoryResolverLogistics:
    @pytest.mark.parametrize(
        "name",
        [
            "Confirm timeline",
            "Rehearsal coordination",
            "Setup schedule",
            "Event logistics",
            "Cleanup planning",
            "Schedule event",
        ],
    )
    def test_logistics_keywords(self, name):
        assert resolve_category(name) == ChecklistCategory.LOGISTICS


class TestCategoryResolverFallback:
    @pytest.mark.parametrize(
        "name",
        [
            "Do the thing",
            "Random task with no keywords",
            "xyzzy",
            "12345",
        ],
    )
    def test_unrecognized_falls_back_to_other(self, name):
        assert resolve_category(name) == ChecklistCategory.OTHER

    def test_empty_name_returns_other(self):
        assert resolve_category("") == ChecklistCategory.OTHER

    def test_whitespace_only_returns_other(self):
        assert resolve_category("   ") == ChecklistCategory.OTHER


class TestCategoryResolverCaseInsensitivity:
    @pytest.mark.parametrize(
        "name",
        [
            "BOOK VENUE",
            "book venue",
            "Book Venue",
            "bOoK vEnUe",
        ],
    )
    def test_case_insensitive(self, name):
        assert resolve_category(name) == ChecklistCategory.VENUE


class TestCategoryResolverWhitespaceHandling:
    def test_leading_trailing_whitespace(self):
        assert resolve_category("  Book venue  ") == ChecklistCategory.VENUE

    def test_extra_internal_whitespace(self):
        assert resolve_category("Book  venue") == ChecklistCategory.VENUE


class TestCategoryResolverDeterminism:
    """Same input must always produce the same output."""

    @pytest.mark.parametrize(
        "name",
        [
            "Book wedding venue",
            "Send invitations",
            "Pay photographer",
            "Random task",
        ],
    )
    def test_same_input_same_output(self, name):
        results = [resolve_category(name) for _ in range(10)]
        assert len(set(results)) == 1


class TestCategoryResolverExplicitCategory:
    def test_explicit_valid_category_used(self):
        result = resolve_category("anything", "venue")
        assert result == ChecklistCategory.VENUE

    def test_explicit_invalid_category_falls_back_to_auto(self):
        result = resolve_category("Book wedding venue", "invalid_cat")
        assert result == ChecklistCategory.VENUE

    def test_none_category_auto_resolves(self):
        result = resolve_category("Book wedding venue", None)
        assert result == ChecklistCategory.VENUE

    def test_empty_string_category_auto_resolves(self):
        result = resolve_category("Book wedding venue", "")
        assert result == ChecklistCategory.VENUE


class TestCategoryResolverBoundary:
    """Edge cases at the boundary of keyword matching."""

    def test_partial_keyword_in_longer_word(self):
        """'decor' should match in 'decorations'."""
        assert resolve_category("Buy decorations") == ChecklistCategory.DECOR

    def test_multiple_potential_categories_first_match_wins(self):
        """When name contains keywords from multiple categories, first match wins."""
        # 'venue' comes before 'catering' in the pattern list
        result = resolve_category("Book venue catering")
        assert result == ChecklistCategory.VENUE
