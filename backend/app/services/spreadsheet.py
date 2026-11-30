def safe_csv_cell(text: str) -> str:
    """Keep text literal in spreadsheet applications without removing whitespace."""
    trimmed = text.lstrip()
    leading_whitespace = text[:len(text) - len(trimmed)]
    if trimmed.startswith(("=", "+", "-", "@")) or any(
        character in leading_whitespace for character in "\t\r\n"
    ):
        return f"'{text}"
    return text
