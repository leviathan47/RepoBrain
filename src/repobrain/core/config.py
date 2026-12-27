from dataclasses import dataclass, field


@dataclass(frozen=True)
class AnalysisConfig:
    max_file_size: int = 1_000_000
    exclude: tuple[str, ...] = field(default_factory=tuple)
    max_important_files: int = 25
    max_context_chars: int = 12_000
    max_tree_entries: int = 500

    def __post_init__(self) -> None:
        if self.max_file_size <= 0:
            raise ValueError("max_file_size must be greater than zero")
        if self.max_important_files <= 0:
            raise ValueError("max_important_files must be greater than zero")
        if self.max_context_chars <= 0:
            raise ValueError("max_context_chars must be greater than zero")
        if self.max_tree_entries <= 0:
            raise ValueError("max_tree_entries must be greater than zero")
