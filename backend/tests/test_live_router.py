import pytest

from src.tools.live_router import route

REPOS = ["me/Multithreaded-Http-Server", "me/Persona-Ai", "me/ecommerce"]


@pytest.mark.parametrize(
    "question,tool,arguments",
    [
        ("What is his Codeforces rating?", "get_cp_profiles", {"site": "codeforces"}),
        ("how many problems has he solved on leetcode", "get_cp_profiles", {"site": "leetcode"}),
        ("What is his AtCoder rating", "get_cp_profiles", {"site": "atcoder"}),
        ("Is he rated on CodeChef?", "get_cp_profiles", {"site": "codechef"}),
        ("Tell me about his competitive programming", "get_cp_profiles", {"site": "all"}),
        ("Has he taken part in any contests lately?", "get_cp_profiles", {"site": "all"}),
        ("What were his last submissions?", "get_cp_profiles", {"site": "all"}),
        ("how many problems did he solve", "get_cp_profiles", {"site": "all"}),
        ("What is he building right now?", "list_my_repos", {}),
        ("What is he working on currently?", "list_my_repos", {}),
        ("Show his latest repos", "list_my_repos", {}),
        ("any new projects recently?", "list_my_repos", {}),
        ("What are the latest commits on Persona AI?", "get_repo_activity", {"repo": "Persona-Ai"}),
        ("Was multithreaded http server updated recently", "get_repo_activity", {"repo": "Multithreaded-Http-Server"}),
    ],
)
def test_live_questions_are_routed(question, tool, arguments):
    found = route(question, None, REPOS)
    assert found is not None and (found.tool, found.arguments) == (tool, arguments)


@pytest.mark.parametrize(
    "question",
    [
        "What is his education?",
        "What is his CGPA?",
        "Which skills does he have?",
        "How does the multithreaded http server handle connections?",
        "Tell me about Persona AI",
        "Can I book a meeting tomorrow?",
        "Where did he do his internship?",
        "What is his recent work experience?",
        "Tell me about his projects",
    ],
)
def test_other_questions_are_not_routed(question):
    assert route(question, None, REPOS) is None


@pytest.mark.parametrize(
    "question,tool,arguments",
    [
        ("What is his LeetCode profile link?", "get_cp_profiles", {"site": "leetcode"}),
        ("give me his codeforces link", "get_cp_profiles", {"site": "codeforces"}),
        ("What are his profile links?", "get_cp_profiles", {"site": "all"}),
        ("Where can I see his profiles?", "get_cp_profiles", {"site": "all"}),
        ("send me his coding profiles", "get_cp_profiles", {"site": "all"}),
        ("his github and leetcode links please", "get_cp_profiles", {"site": "all"}),
        ("What is his GitHub link?", "list_my_repos", {}),
        ("what's his github profile url", "list_my_repos", {}),
        ("Compare his Codeforces and AtCoder progress over time", "get_cp_profiles", {"site": "all"}),
        ("How has his coding improved?", "get_cp_profiles", {"site": "all"}),
        ("what is his rating history on codeforces", "get_cp_profiles", {"site": "codeforces"}),
        ("Is there a trend in his DSA contests?", "get_cp_profiles", {"site": "all"}),
        ("What contests has he won or placed in?", "get_cp_profiles", {"site": "all"}),
    ],
)
def test_link_and_progress_questions_are_routed(question, tool, arguments):
    found = route(question, None, REPOS)
    assert found is not None and (found.tool, found.arguments) == (tool, arguments)


@pytest.mark.parametrize(
    "question",
    [
        "What is his LinkedIn profile link?",
        "Where can I find his profile on LinkedIn?",
        "What is his email link or resume link?",
        "How has his CGPA improved over time?",
        "What is the history of his projects?",
        "How did his career progress?",
        "Show the GitHub link of Persona AI",
        "Did he win any hackathon?",
    ],
)
def test_other_link_and_progress_questions_are_not_routed(question):
    assert route(question, None, REPOS) is None


def test_the_route_no_longer_hides_his_notes():
    assert not hasattr(route("What is his Codeforces rating?", None, REPOS), "drop_profile_notes")


def test_a_short_follow_up_keeps_the_route_and_the_site_of_the_question_before():
    before = "What is his Codeforces rating?"
    assert route("and the latest ones?", before, REPOS).arguments == {"site": "codeforces"}
    assert route("what about LeetCode?", before, REPOS).arguments == {"site": "leetcode"}


def test_a_follow_up_to_a_question_that_was_not_live_is_not_routed():
    assert route("and the latest ones?", "What is his education?", REPOS) is None


def test_a_long_unrelated_message_after_a_live_question_is_not_routed():
    long = "Thanks, now tell me in detail how he designed the connection handling in his server and why"
    assert route(long, "What is his Codeforces rating?", REPOS) is None
