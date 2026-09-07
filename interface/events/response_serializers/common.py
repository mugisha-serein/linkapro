"""Shared response helpers used across multiple response serializer modules.

This module contains presentation-only helpers with zero ORM/database access.
Vendor counts are now populated by the Application layer (DashboardQueryHandler
and EventQueryHandlers) and passed through DTOs.
"""
