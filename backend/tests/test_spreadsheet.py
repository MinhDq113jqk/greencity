import pytest

from app.services.import_runs import _csv_safe
from app.services.spreadsheet import safe_csv_cell


@pytest.mark.parametrize("text", ["  =1+1", "  +1", "  -1", " @note", "\tname", " \rname", "\nname"])
def test_csv_cells_preserve_original_text_with_literal_prefix(text):
    assert _csv_safe(text) == safe_csv_cell(text) == f"'{text}"


def test_csv_cells_keep_ordinary_values():
    assert _csv_safe("  normal") == safe_csv_cell("  normal") == "  normal"
    assert _csv_safe(None) == ""
