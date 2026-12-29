import fnmatch
import json
import re
import tomllib

MAX_SYMBOLS = 40
MAX_DEPENDENCIES = 30
MAX_NOTABLE = 12
MAX_TOP_LEVEL = 20
NOT_HIS = "It is not his own project."

LANGUAGES = {
    ".py": "Python",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".mjs": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".java": "Java",
    ".kt": "Kotlin",
    ".c": "C",
    ".h": "C",
    ".cpp": "C++",
    ".cc": "C++",
    ".hpp": "C++",
    ".go": "Go",
    ".rs": "Rust",
    ".rb": "Ruby",
    ".swift": "Swift",
    ".html": "HTML",
    ".css": "CSS",
    ".scss": "SCSS",
    ".sql": "SQL",
    ".sh": "Shell",
    ".yaml": "YAML",
    ".yml": "YAML",
    ".toml": "TOML",
    ".json": "JSON",
    ".tf": "Terraform",
    ".txt": "Text",
    ".md": "Markdown",
    ".mdx": "Markdown",
}
NAMED_LANGUAGES = {"dockerfile": "Dockerfile", "makefile": "Makefile"}
NOT_PROGRAMMING = {"Markdown", "Text", "JSON", "YAML", "TOML", "Other"}

_MODIFIERS = (
    r"(?:(?:export|default|async|public|private|protected|internal|abstract|final|static|open|data|sealed)\s+)*"
)
_JS = [
    rf"^{_MODIFIERS}function\*?\s+(\w+)",
    rf"^{_MODIFIERS}(?:class|interface|enum|type)\s+(\w+)",
    rf"^{_MODIFIERS}(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s*)?(?:function\b|\([^)]*\)\s*(?::[^=]+)?=>|\w+\s*=>)",
]
_JAVA = [
    rf"^{_MODIFIERS}(?:class|interface|enum|record|object)\s+(\w+)",
    r"^(?: {4}|\t)(?:public|protected|private)\s+(?:static\s+)?[\w<>\[\],.? ]+?\s+(\w+)\s*\(",
    rf"^{_MODIFIERS}fun\s+(?:<[^>]*>\s*)?(?:[\w.]+\.)?(\w+)",
]
_C = [
    r"^(?:typedef\s+)?(?:class|struct|namespace|enum|union)\s+(\w+)",
    r"^(?:[A-Za-z_][\w:<>,*&]*\s+)+[*&]*([A-Za-z_]\w*)\s*\([^;]*$",
]
_C_NOT_NAMES = {"if", "for", "while", "switch", "catch", "return", "sizeof", "else"}
_C_NOT_TYPES = {"return", "else", "new", "delete", "throw", "case", "using", "goto", "typedef"}
_SYMBOL_PATTERNS = {
    "Python": [r"^(?:async\s+)?def\s+(\w+)", r"^class\s+(\w+)"],
    "JavaScript": _JS,
    "TypeScript": _JS,
    "Java": _JAVA,
    "Kotlin": _JAVA,
    "C": _C,
    "C++": _C,
    "Go": [r"^func\s+(?:\([^)]*\)\s*)?(\w+)", r"^type\s+(\w+)"],
    "Rust": [r"^(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?(?:unsafe\s+)?(?:fn|struct|enum|trait|mod)\s+(\w+)"],
}
_COMPILED = {lang: [re.compile(p) for p in patterns] for lang, patterns in _SYMBOL_PATTERNS.items()}

_NOTABLE_NAMES = {
    "package.json",
    "pyproject.toml",
    "requirements.txt",
    "pom.xml",
    "dockerfile",
    "docker-compose.yml",
    "docker-compose.yaml",
    "makefile",
    "main.py",
    "app.py",
    "manage.py",
    "index.js",
    "server.js",
    "app.js",
    "index.ts",
    "main.ts",
    "main.go",
    "main.rs",
    "main.c",
    "main.cpp",
    "app.jsx",
    "app.tsx",
    "main.java",
}


def language_of(path: str) -> str:
    name = path.rsplit("/", 1)[-1].lower()
    if name in NAMED_LANGUAGES:
        return NAMED_LANGUAGES[name]
    dot = name.rfind(".")
    return LANGUAGES.get(name[dot:] if dot > 0 else "", "Other")


def symbols(path: str, text: str) -> list[dict]:
    patterns = _COMPILED.get(language_of(path))
    if not patterns:
        return []
    found: list[dict] = []
    seen: set[str] = set()
    for number, line in enumerate(text.splitlines(), start=1):
        for pattern in patterns:
            match = pattern.match(line)
            if match and match.group(1) not in seen and _plausible(line, match.group(1)):
                seen.add(match.group(1))
                found.append({"name": match.group(1), "line": number})
                break
        if len(found) == MAX_SYMBOLS:
            break
    return found


def _plausible(line: str, name: str) -> bool:
    if name in _C_NOT_NAMES:
        return False
    return line.split(None, 1)[0] not in _C_NOT_TYPES


def _dependency_name(spec: str) -> str | None:
    match = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", spec)
    return match.group(1) if match else None


def _requirements(text: str) -> list[str]:
    lines = (line.split("#", 1)[0].strip() for line in text.splitlines())
    return [n for line in lines if line and not line.startswith("-") and (n := _dependency_name(line))]


def _pyproject(text: str) -> list[str]:
    data = tomllib.loads(text)
    specs = list(data.get("project", {}).get("dependencies", []))
    for group in data.get("project", {}).get("optional-dependencies", {}).values():
        specs += group
    poetry = data.get("tool", {}).get("poetry", {}).get("dependencies", {})
    specs += [name for name in poetry if name.lower() != "python"]
    return [n for spec in specs if (n := _dependency_name(spec))]


def _package_json(text: str) -> list[str]:
    data = json.loads(text)
    return [*data.get("dependencies", {}), *data.get("devDependencies", {})]


def _pom(text: str) -> list[str]:
    return re.findall(r"<dependency>.*?<artifactId>\s*([^<\s]+)\s*</artifactId>", text, re.DOTALL)


def dependencies(path: str, text: str) -> list[str] | None:
    name = path.rsplit("/", 1)[-1].lower()
    if fnmatch.fnmatch(name, "requirements*.txt"):
        read = _requirements
    elif name == "pyproject.toml":
        read = _pyproject
    elif name == "package.json":
        read = _package_json
    elif name == "pom.xml":
        read = _pom
    else:
        return None
    try:
        names = read(text)
    except (ValueError, AttributeError, TypeError):
        return None
    return list(dict.fromkeys(names)) or None


def file_card_text(
    short_repo: str,
    path: str,
    language: str,
    lines: int,
    symbols: list[dict],
    dependencies: list[str] | None = None,
) -> str:
    text = f"File {path} in the {short_repo} repository. {language}, {lines} line{'s' if lines != 1 else ''}."
    if symbols:
        text += f" Defines: {', '.join(s['name'] for s in symbols)}."
    if dependencies:
        text += f" Dependencies: {', '.join(dependencies[:MAX_DEPENDENCIES])}."
    return text


def origin_of(path: str, is_fork: bool, own_work: bool, third_party_paths: list[str] | None) -> str:
    if third_party_paths and any(path.startswith(prefix) for prefix in third_party_paths):
        return "third_party"
    return "third_party" if is_fork and not own_work else "own"


def _language_shares(files: list[dict]) -> str:
    sizes: dict[str, int] = {}
    for f in files:
        language = f.get("language")
        if language and language not in NOT_PROGRAMMING:
            sizes[language] = sizes.get(language, 0) + f.get("size", 0)
    total = sum(sizes.values())
    ranked = sorted(sizes.items(), key=lambda item: (-item[1], item[0]))
    shares = [f"{name} {round(100 * size / total)}%" for name, size in ranked[:5]] if total else []
    return ", ".join(s for s in shares if not s.endswith(" 0%"))


def _top_level(paths: list[str]) -> str:
    folders = sorted({p.split("/")[0] + "/" for p in paths if "/" in p})
    files = sorted(p for p in paths if "/" not in p)
    return ", ".join((folders + files)[:MAX_TOP_LEVEL])


def _notable(paths: list[str]) -> str:
    def is_notable(path: str) -> bool:
        name = path.rsplit("/", 1)[-1].lower()
        return name.startswith("readme") or name in _NOTABLE_NAMES

    ranked = sorted((p for p in paths if is_notable(p)), key=lambda p: (p.count("/"), p))
    return ", ".join(ranked[:MAX_NOTABLE])


def _intro(short_repo: str, is_fork: bool, own_work: bool) -> str:
    if not is_fork:
        return f"Repository {short_repo}, one of his own projects."
    if own_work:
        return f"Repository {short_repo}, a fork of another repository that he also worked on as his own project."
    return f"Repository {short_repo}, a fork of someone else's repository that he keeps on his GitHub. {NOT_HIS}"


def repo_card_text(
    repo: str,
    payloads: list[dict],
    description: str | None,
    is_fork: bool,
    own_work: bool,
    sha: str,
    commit_date: str | None,
    created_at: str | None = None,
) -> str:
    short_repo = repo.rsplit("/", 1)[-1]
    files = {p["path"]: p for p in payloads if p["path"]}
    paths = sorted(files)
    own = files
    if not is_fork or own_work:
        own = {path: f for path, f in files.items() if f.get("origin", "own") == "own"}
    lines = [f"{_intro(short_repo, is_fork, own_work)} https://github.com/{repo}"]
    if description:
        lines.append(f"Description: {description}")
    if languages := _language_shares(list(own.values())):
        lines.append(f"Languages: {languages}.")
    names = list(dict.fromkeys(d for p in paths for d in files[p].get("dependencies") or []))
    if names:
        lines.append(f"Dependencies: {', '.join(names[:MAX_DEPENDENCIES])}.")
    lines.append(f"Top level of the indexed files: {_top_level(paths)}")
    if notable := _notable(sorted(own)):
        lines.append(f"Notable files: {notable}")
    # No file count: it would count only the indexed files, which is not the size of the repo.
    summary = ""
    if created_at:
        summary += f" Repository created on GitHub on {created_at[:10]}."
    if commit_date:
        summary += f" Last commit {commit_date[:10]} ({sha[:7]})."
    if summary:
        lines.append(summary.strip())
    return "\n".join(lines)
