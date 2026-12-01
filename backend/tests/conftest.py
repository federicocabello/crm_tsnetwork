from datetime import date

import pytest


@pytest.fixture
def hoy():
    return date(2026, 12, 1)
