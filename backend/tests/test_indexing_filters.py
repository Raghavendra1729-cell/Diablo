import time

import pytest
import yaml

from src.config import BASE_DIR
from src.indexing.filters import is_indexable, looks_like_secret


@pytest.mark.parametrize(
    "path",
    [
        "src/app.py",
        "README.md",
        "web/index.html",
        "a/b/Dockerfile",
        "Makefile",
        "cfg/settings.yaml",
        "x/y/main.cpp",
        "docs/notes.txt",
        "package.json",
        "terraform/main.tf",
        "Tool.JAVA",
    ],
)
def test_normal_source_files_are_indexed(path):
    assert is_indexable(path, 100, None)


@pytest.mark.parametrize("path", ["logo.png", "data.csv", "app.exe", "notes", "Dockerfile.bak", "run.pyc", "a.tfvars"])
def test_other_extensions_are_skipped(path):
    assert not is_indexable(path, 100, None)


@pytest.mark.parametrize(
    "directory",
    [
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
    ],
)
def test_files_inside_skipped_directories_are_skipped(directory):
    assert not is_indexable(f"{directory}/mod.py", 100, None)
    assert not is_indexable(f"src/{directory}/deep/mod.py", 100, None)


def test_a_file_named_like_a_skipped_directory_is_still_indexed():
    assert is_indexable("src/build.py", 100, None)
    assert is_indexable("docs/out.md", 100, None)


@pytest.mark.parametrize("path", ["package-lock.json", "pnpm-lock.yaml", "web/package-lock.json", "a/pnpm-lock.yaml"])
def test_lock_files_are_skipped(path):
    assert not is_indexable(path, 100, None)


def test_minified_js_is_skipped():
    assert is_indexable("static/app.js", 100, None)
    assert not is_indexable("static/app.min.js", 100, None)


@pytest.mark.parametrize(
    "path", ["secrets.yaml", "config/secrets.json", "secrets.toml", "credentials.json", "credentials-prod.json"]
)
def test_secret_looking_names_are_skipped(path):
    assert not is_indexable(path, 100, None)


def test_txt_files_are_indexed():
    assert is_indexable("notes.txt", 100, None)


def test_credentials_rule_only_matches_json():
    assert is_indexable("docs/credentials.md", 100, None)


def test_size_limits():
    assert is_indexable("a.py", 200 * 1024, None)
    assert not is_indexable("a.py", 200 * 1024 + 1, None)
    assert not is_indexable("a.py", 0, None)


def test_include_paths_keep_only_matching_prefixes():
    assert is_indexable("backend/data/resume.md", 100, ["backend/data/"])
    assert not is_indexable("backend/src/app.py", 100, ["backend/data/"])
    assert is_indexable("backend/src/app.py", 100, [])
    assert is_indexable("backend/src/app.py", 100, None)
    assert is_indexable("docs/a.md", 100, ["backend/data/", "docs/"])


@pytest.mark.parametrize(
    "text",
    [
        "-----BEGIN RSA PRIVATE KEY-----\nabc",
        "-----BEGIN PRIVATE KEY-----\nabc",
        "-----BEGIN OPENSSH PRIVATE KEY-----",
        "key = AKIAABCDEFGHIJKLMNOP",
        "token: ghp_" + "a" * 36,
        "pat = github_pat_" + "A1b2" * 8,
        "HF_TOKEN=hf_" + "x" * 34,
        "key = AIza" + "Ab1_-" * 7,
        "OPENAI_API_KEY=sk-" + "a1B2" * 6,
        "OPENAI_API_KEY=sk-proj-" + "a1B2_" * 6,
        "rzp_live_" + "A1b2C3d4E5f6G7",
        "rzp_test_" + "A1b2C3d4E5f6G7",
        "MONGO_URL=mongodb+srv://admin:" + "hunter2" + "@cluster0.example.net/db",
        "postgres://u:p@db.example.com:5432/app",
        "GROQ_API_KEY=gsk_" + "a1B2" * 6,
        "stripe = sk_live_" + "a1B2" * 6,
        "SLACK_TOKEN=xoxb-1234567890-abcdefghij",
    ],
)
def test_secret_content_is_detected(text):
    assert looks_like_secret(text)


@pytest.mark.parametrize(
    "text",
    [
        "-----BEGIN PUBLIC KEY-----",
        "AKIA is a prefix",
        "ghp_short",
        "hf_short_name",
        "AIza is the start of a Google key",
        "sk-short",
        "task-list-of-things-to-do-today-please",
        "rzp_live_short",
        "rzp_prod_" + "A1b2C3d4E5f6G7",
        "https://example.com:8080/docs@latest",
        "postgres://localhost:5432/app",
        "gsk_short",
        "sk_live_short",
        "xoxb-1",
        "def main():\n    print('hello')\n",
    ],
)
def test_ordinary_text_is_not_a_secret(text):
    assert not looks_like_secret(text)


def test_placeholder_passwords_in_connection_strings_are_not_secrets():
    assert not looks_like_secret("MONGODB_URI=mongodb+srv://username:password@cluster.mongodb.net/db")
    assert not looks_like_secret("postgres://user:<password>@localhost/db")
    assert looks_like_secret("mongodb+srv://admin:" + "Xk29fLq" + "@cluster0.abc.mongodb.net")


@pytest.mark.parametrize(
    "text",
    [
        "DATABASE_URL=postgresql://postgres:postgres@localhost:5432/app",
        "mongodb://admin:hunter2@127.0.0.1:27017/db",
        "redis://default:s3cret@0.0.0.0:6379",
    ],
)
def test_example_connection_strings_to_the_local_machine_are_not_secrets(text):
    assert not looks_like_secret(text)


def test_a_password_url_to_a_host_that_only_starts_with_localhost_is_a_secret():
    assert looks_like_secret("postgres://u:hunter2@localhost.evil.example.com/app")


@pytest.mark.parametrize("config", ["repos.yaml", "eval/corpus.yaml"])
def test_persona_prompts_are_marked_third_party_instead_of_left_out(config):
    entries = yaml.safe_load((BASE_DIR / config).read_text())["repos"]
    entry = next(e for e in entries if e["repo"] == "Raghavendra1729-cell/Persona-Ai")
    assert "include_paths" not in entry
    assert set(entry["third_party_paths"]) == {
        "prompts.md",
        "persona ai backend/prompts.py",
        "persona ai frontend/src/data/personas.ts",
    }


def test_a_long_run_of_letters_is_checked_quickly():
    started = time.perf_counter()
    assert not looks_like_secret("a" * 200_000)
    assert time.perf_counter() - started < 1
    assert looks_like_secret("a" * 1000 + "://u:hunter2@db.example.com/app")
