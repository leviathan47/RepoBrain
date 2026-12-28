import pytest

from repodossier.core.config import AnalysisConfig


@pytest.mark.parametrize(
    ("option", "value"),
    [
        ("max_file_size", 0),
        ("max_important_files", 0),
        ("max_context_chars", 0),
        ("max_tree_entries", 0),
    ],
)
def test_analysis_config_rejects_nonpositive_limits(option, value):
    with pytest.raises(ValueError):
        AnalysisConfig(**{option: value})
