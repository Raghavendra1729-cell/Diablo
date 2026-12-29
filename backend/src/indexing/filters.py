import re
from fnmatch import fnmatch

INDEX_EXTENSIONS = {
    ".py",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".mjs",
    ".java",
    ".c",
    ".h",
    ".cpp",
    ".cc",
    ".hpp",
    ".go",
    ".rs",
    ".kt",
    ".rb",
    ".swift",
    ".md",
    ".mdx",
    ".txt",
    ".html",
    ".css",
    ".scss",
    ".sql",
    ".sh",
    ".yaml",
    ".yml",
    ".toml",
    ".json",
    ".tf",
}
INDEX_NAMES = {"dockerfile", "makefile"}
SKIP_DIRS = {
    ".git",
    "node_modules",
    "venv",
    ".venv",
    "__pycache__",
    "dist",
    "build",
    ".next",
    "target",
    "out",
    "coverage",
    "vendor",
    ".idea",
    ".vscode",
    "__MACOSX",
}
SKIP_NAMES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "cargo.lock",
    "go.sum",
}
SKIP_NAME_PATTERNS = ["*.min.js", "*.map"]
SECRET_NAME_PATTERNS = [".env", ".env.*", "*.pem", "*.key", "id_rsa*", "credentials*.json", "secrets.*"]
MAX_FILE_BYTES = 200 * 1024

_SECRET_TEXT = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----"
    r"|\bAKIA[0-9A-Z]{16}\b"
    r"|\bghp_[A-Za-z0-9]{20,}"
    r"|\bgithub_pat_[A-Za-z0-9_]{20,}"
    r"|\bhf_[A-Za-z0-9]{30,}"
    r"|\bAIza[0-9A-Za-z_-]{35}"
    r"|\bsk-[A-Za-z0-9_-]{20,}"
    r"|\brzp_(?:live|test)_[A-Za-z0-9]{14,}"
    r"|\bgsk_[A-Za-z0-9]{20,}"
    r"|\bsk_live_[A-Za-z0-9]{20,}"
    r"|\bxoxb-[A-Za-z0-9-]{10,}"
    # The lookbehind lets a match start only where the letters start: without it a long run of letters is slow.
    r"|(?<![a-z+])[a-z+]+://[^/\s:@]+:(?!(?i:<?(?:password|pass|pwd|your_password|secret|xxx+|\*+)>?)@)[^/\s@]+"
    r"@(?!(?:localhost|127\.0\.0\.1|0\.0\.0\.0)(?![\w.-]))"
)


def is_indexable(path: str, size: int, include_paths: list[str] | None) -> bool:
    if size <= 0 or size > MAX_FILE_BYTES:
        return False
    parts = path.split("/")
    name = parts[-1]
    lower = name.lower()
    if any(d in SKIP_DIRS for d in parts[:-1]):
        return False
    if lower in SKIP_NAMES or any(fnmatch(lower, p) for p in SKIP_NAME_PATTERNS):
        return False
    if any(fnmatch(lower, p) for p in SECRET_NAME_PATTERNS):
        return False
    dot = lower.rfind(".")
    extension = lower[dot:] if dot > 0 else ""
    if extension not in INDEX_EXTENSIONS and lower not in INDEX_NAMES:
        return False
    if include_paths and not any(path.startswith(prefix) for prefix in include_paths):
        return False
    return True


def looks_like_secret(text: str) -> bool:
    return _SECRET_TEXT.search(text) is not None
