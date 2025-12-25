"""Shared test fixtures for TicketHive tests."""

import pytest
from hypothesis import settings

# Configure Hypothesis for CI
settings.register_profile("ci", max_examples=100)
settings.load_profile("ci")
