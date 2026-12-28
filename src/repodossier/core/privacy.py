import re
from pathlib import Path


_SENSITIVE_VALUE_PATTERNS = (
    re.compile(r"(?i)\b(?:https?|git\+https?|ssh)://[^\s,'\"]+"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+"),
    re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b"),
    re.compile(r"\bnpm_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(
        r"(?i)(password|passwd|secret|token|api[_-]?key|client[_-]?secret|access[_-]?key)"
        r"[A-Za-z0-9_-]*\s*[:=]\s*['\"]?[^,\s'\"]+"
    ),
)
_SECRET_TOKEN_IN_NAME = re.compile(
    r"(?i)(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[0-9A-Z]{16})"
)
_SECRET_FILENAMES = {
    ".env",
    ".netrc",
    ".npmrc",
    ".pypirc",
    ".git-credentials",
    "credentials",
    "secrets",
    "id_rsa",
    "id_dsa",
    "id_ecdsa",
    "id_ed25519",
    "terraform.tfstate",
}
_SECRET_SUFFIXES = {
    ".key",
    ".pem",
    ".p12",
    ".pfx",
    ".keystore",
    ".tfstate",
    ".tfvars",
}
_SECRET_DIRECTORIES = {
    ".aws",
    ".docker",
    ".gnupg",
    ".kube",
    ".secrets",
    ".ssh",
    "secrets",
}


def is_likely_secret_file(path: Path) -> bool:
    name = path.name.lower()
    return (
        name in _SECRET_FILENAMES
        or name.startswith(".env.")
        or name.startswith(("credentials.", "credentials-", "credentials_"))
        or "secret" in name
        or path.suffix.lower() in _SECRET_SUFFIXES
        or any(part.lower() in _SECRET_DIRECTORIES for part in path.parts)
        or any(_SECRET_TOKEN_IN_NAME.search(part) for part in path.parts)
    )


def sanitize_metadata(value: object) -> str:
    text = re.sub(r"[\r\n\t]+", " ", str(value))
    for pattern in _SENSITIVE_VALUE_PATTERNS:
        text = pattern.sub("[REDACTED]", text)
    return text
