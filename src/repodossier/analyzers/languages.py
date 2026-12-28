from pathlib import Path
from collections import Counter

LANGUAGE_MAP = {
    ".py": "Python",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".java": "Java",
    ".c": "C",
    ".cpp": "C++",
    ".h": "C/C++",
    ".cs": "C#",
    ".go": "Go",
    ".rs": "Rust",
    ".rb": "Ruby",
    ".php": "PHP",
    ".swift": "Swift",
    ".kt": "Kotlin",
    ".html": "HTML",
    ".css": "CSS",
    ".scss": "SCSS",
    ".json": "JSON",
    ".yaml": "YAML",
    ".yml": "YAML",
    ".toml": "TOML",
    ".md": "Markdown",
    ".sh": "Shell",
    ".bat": "Batch",
    ".ps1": "PowerShell",
    ".sql": "SQL",
    ".vue": "Vue",
    ".svelte": "Svelte",
    ".dart": "Dart",
    ".lua": "Lua",
    ".ex": "Elixir",
    ".exs": "Elixir",
}

SPECIAL_FILES = {
    "Dockerfile": "Dockerfile",
    "Makefile": "Makefile",
    "Jenkinsfile": "Groovy",
}


def detect_languages(files: list[Path]) -> dict:
    counts = Counter()

    for file in files:
        if file.name in SPECIAL_FILES:
            language = SPECIAL_FILES[file.name]
        else:
            language = LANGUAGE_MAP.get(file.suffix.lower())

        if language:
            counts[language] += 1

    total = sum(counts.values())

    results = [
        {
            "language": language,
            "files": count,
            "percentage": round(count / total * 100, 2),
        }
        for language, count in counts.most_common()
    ]

    return {
        "total_files": total,
        "languages": results,
    }