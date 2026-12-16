import pytest

from src.indexing import cards


def names(path, text):
    return [s["name"] for s in cards.symbols(path, text)]


@pytest.mark.parametrize(
    "path,language",
    [
        ("a/b.py", "Python"),
        ("x.jsx", "JavaScript"),
        ("x.tsx", "TypeScript"),
        ("Main.java", "Java"),
        ("x.cc", "C++"),
        ("go/x.go", "Go"),
        ("notes.txt", "Text"),
        ("deploy/Dockerfile", "Dockerfile"),
        ("blob.xyz", "Other"),
    ],
)
def test_language_of(path, language):
    assert cards.language_of(path) == language


def test_python_symbols_are_top_level_only_with_line_numbers():
    text = "import os\n\nclass Pool:\n    def run(self):\n        pass\n\nasync def start():\n    pass\n\ndef _stop():\n    pass\n"
    assert cards.symbols("a.py", text) == [
        {"name": "Pool", "line": 3},
        {"name": "start", "line": 7},
        {"name": "_stop", "line": 10},
    ]


def test_javascript_symbols():
    text = (
        "const express = require('express');\n"
        "export default function initSocket(io) {}\n"
        "const handleMessage = async (socket, msg) => {};\n"
        "export const joinRoom = function (room) {};\n"
        "const PORT = 5000;\n"
        "class Hub {}\n"
        "  function inner() {}\n"
    )
    assert names("server/socket.js", text) == ["initSocket", "handleMessage", "joinRoom", "Hub"]


def test_typescript_interfaces_and_types():
    assert names("a.ts", "export interface User {}\ntype Id = string;\nexport function f(): void {}\n") == [
        "User",
        "Id",
        "f",
    ]


def test_java_class_and_public_methods():
    text = "public class OrderService {\n    private int count;\n    public void place(Order o) {\n    }\n}\n"
    assert names("OrderService.java", text) == ["OrderService", "place"]


def test_kotlin_functions():
    assert names("a.kt", "data class Point(val x: Int)\nfun distance(a: Point): Double = 0.0\n") == [
        "Point",
        "distance",
    ]


def test_c_and_cpp_symbols_skip_control_flow():
    text = (
        "struct Node {\n};\n"
        "int main(int argc, char** argv) {\n"
        "    if (argc > 1) {}\n"
        "}\n"
        "static void worker_loop(void* arg)\n{\n}\n"
        "int declared_only(int x);\n"
    )
    assert names("a.cpp", text) == ["Node", "main", "worker_loop"]


def test_go_and_rust_symbols():
    assert names("a.go", "func (s *Server) Serve() {}\nfunc main() {}\ntype Config struct {}\n") == [
        "Serve",
        "main",
        "Config",
    ]
    assert names("a.rs", "pub struct Hub;\npub async fn run() {}\nfn helper() {}\n    fn nested() {}\n") == [
        "Hub",
        "run",
        "helper",
    ]


def test_symbols_are_capped_and_not_repeated():
    text = "".join(f"def f{i}():\n    pass\n" for i in range(60)) + "def f0():\n    pass\n"
    found = cards.symbols("a.py", text)
    assert len(found) == cards.MAX_SYMBOLS and len({s["name"] for s in found}) == cards.MAX_SYMBOLS


def test_languages_without_a_table_have_no_symbols():
    assert cards.symbols("style.css", "body { color: red; }") == []


def test_requirements_names_only():
    text = "# web\nfastapi==0.110\nuvicorn[standard]>=0.2  # server\n-r base.txt\n\nhttpx\n"
    assert cards.dependencies("backend/requirements-dev.txt", text) == ["fastapi", "uvicorn", "httpx"]


def test_package_json_dependencies_and_dev_dependencies():
    text = '{"dependencies": {"express": "^4", "mongoose": "^7"}, "devDependencies": {"jest": "^29"}}'
    assert cards.dependencies("server/package.json", text) == ["express", "mongoose", "jest"]


def test_pyproject_dependencies():
    text = '[project]\nname = "x"\ndependencies = ["fastapi>=0.1", "pydantic"]\n[project.optional-dependencies]\ndev = ["pytest"]\n'
    assert cards.dependencies("pyproject.toml", text) == ["fastapi", "pydantic", "pytest"]


def test_pom_artifact_ids_of_dependencies_only():
    text = (
        "<project><artifactId>demo</artifactId><dependencies>"
        "<dependency><groupId>g</groupId><artifactId>spring-boot-starter-web</artifactId></dependency>"
        "<dependency><groupId>g</groupId><artifactId>lombok</artifactId></dependency>"
        "</dependencies></project>"
    )
    assert cards.dependencies("pom.xml", text) == ["spring-boot-starter-web", "lombok"]


def test_other_files_and_broken_manifests_have_no_dependencies():
    assert cards.dependencies("app.py", "import os") is None
    assert cards.dependencies("package.json", "{not json") is None
    assert cards.dependencies("package.json", "{}") is None


def test_file_card_text():
    assert cards.file_card_text(
        "Lost-n-Found", "server/services/socket_service.js", "JavaScript", 212, [{"name": "initSocket", "line": 3}]
    ) == (
        "File server/services/socket_service.js in the Lost-n-Found repository. JavaScript, 212 lines. "
        "Defines: initSocket."
    )
    assert cards.file_card_text("r", "a.txt", "Text", 1, []) == "File a.txt in the r repository. Text, 1 line."
    assert "Dependencies: express, mongoose." in cards.file_card_text(
        "r", "package.json", "JSON", 9, [], ["express", "mongoose"]
    )


@pytest.mark.parametrize(
    "path,is_fork,own_work,third_party,expected",
    [
        ("a.py", False, False, None, "own"),
        ("a.py", True, False, None, "third_party"),
        ("a.py", True, True, None, "own"),
        ("prompts.md", False, False, ["prompts.md"], "third_party"),
        ("scaler-clone/index.html", False, False, ["huggingface_clone/", "scaler-clone/"], "third_party"),
        ("src/scaler-clone/x.html", False, False, ["scaler-clone/"], "own"),
        ("scaler-clone/x.html", True, True, ["scaler-clone/"], "third_party"),
    ],
)
def test_origin_of(path, is_fork, own_work, third_party, expected):
    assert cards.origin_of(path, is_fork, own_work, third_party) == expected


PAYLOADS = [
    {"path": "", "kind": "repo_card"},
    {"path": "README.md", "kind": "doc"},
    {"path": "README.md", "kind": "doc"},
    {"path": "server/index.js", "kind": "file_card", "language": "JavaScript", "size": 780},
    {"path": "client/src/App.jsx", "kind": "file_card", "language": "JavaScript", "size": 0},
    {"path": "client/style.css", "kind": "file_card", "language": "CSS", "size": 200},
    {"path": "server/package.json", "kind": "file_card", "language": "JSON", "size": 300, "dependencies": ["express"]},
    {
        "path": "client/package.json",
        "kind": "file_card",
        "language": "JSON",
        "size": 300,
        "dependencies": ["react", "express"],
    },
]


def test_repo_card_text():
    text = cards.repo_card_text(
        "me/Lost-n-Found",
        PAYLOADS,
        "Lost and found.",
        False,
        False,
        "cdce5720ef",
        "2026-03-21T10:00:00Z",
        "2025-09-23T08:00:00Z",
    )
    assert text.splitlines() == [
        "Repository Lost-n-Found, one of his own projects. https://github.com/me/Lost-n-Found",
        "Description: Lost and found.",
        "Languages: JavaScript 80%, CSS 20%.",
        "Dependencies: react, express.",
        "Top level of the indexed files: client/, server/, README.md",
        "Notable files: README.md, client/package.json, server/index.js, server/package.json, client/src/App.jsx",
        "Repository created on GitHub on 2025-09-23. Last commit 2026-03-21 (cdce572).",
    ]


def test_repo_card_statistics_count_only_own_files():
    payloads = [
        {"path": "app.py", "kind": "file_card", "origin": "own", "language": "Python", "size": 10},
        {"path": "README.md", "kind": "doc", "origin": "own"},
        {"path": "clone/app.js", "kind": "file_card", "origin": "third_party", "language": "JavaScript", "size": 90},
        {"path": "clone/README.md", "kind": "doc", "origin": "third_party"},
    ]
    text = cards.repo_card_text("me/X", payloads, None, False, False, "s", None)
    assert "Languages: Python 100%." in text
    assert "Notable files: README.md" in text and "clone/README.md" not in text.split("Notable")[1]
    assert "files." not in text


def test_repo_card_for_a_fork_says_it_is_not_his_own():
    text = cards.repo_card_text("me/X", PAYLOADS, None, True, False, "HEAD", None)
    assert text.startswith(
        "Repository X, a fork of someone else's repository that he keeps on his GitHub. It is not his own project."
    )
    assert "Description" not in text and "Last commit" not in text


def test_repo_card_for_a_fork_still_counts_its_files():
    payloads = [{**p, "origin": "third_party"} for p in PAYLOADS]
    text = cards.repo_card_text("me/X", payloads, None, True, False, "HEAD", None)
    assert "files." not in text


def test_repo_card_for_a_fork_he_worked_on_does_not_say_it_is_not_his():
    text = cards.repo_card_text("me/X", PAYLOADS, None, True, True, "HEAD", None)
    assert "not his own" not in text and "also worked on" in text


def test_repo_card_never_names_the_owner():
    assert (
        "me" not in cards.repo_card_text("me/X", PAYLOADS, None, False, False, "HEAD", None).split("https")[0].split()
    )


def test_notable_files_and_dependencies_are_capped():
    many = [{"path": f"d{i}/README.md", "kind": "doc"} for i in range(30)]
    many += [
        {"path": f"p{i}.py", "kind": "file_card", "language": "Python", "size": 1, "dependencies": [f"dep{i}"]}
        for i in range(50)
    ]
    text = cards.repo_card_text("me/X", many, None, False, False, "s", None)
    notable = next(line for line in text.splitlines() if line.startswith("Notable"))
    deps = next(line for line in text.splitlines() if line.startswith("Dependencies"))
    assert len(notable.removeprefix("Notable files: ").split(", ")) == cards.MAX_NOTABLE
    assert len(deps.removeprefix("Dependencies: ").rstrip(".").split(", ")) == cards.MAX_DEPENDENCIES
