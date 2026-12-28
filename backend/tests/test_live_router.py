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
    found = route(question, [], REPOS)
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
    assert route(question, [], REPOS) is None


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
    found = route(question, [], REPOS)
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
    assert route(question, [], REPOS) is None


def test_the_route_no_longer_hides_his_notes():
    assert not hasattr(route("What is his Codeforces rating?", [], REPOS), "drop_profile_notes")


def test_a_short_follow_up_keeps_the_route_and_the_site_of_the_question_before():
    before = "What is his Codeforces rating?"
    assert route("and the latest ones?", [before], REPOS).arguments == {"site": "codeforces"}
    assert route("what about LeetCode?", [before], REPOS).arguments == {"site": "leetcode"}


def test_a_follow_up_to_a_question_that_was_not_live_is_not_routed():
    assert route("and the latest ones?", ["What is his education?"], REPOS) is None


def test_a_long_unrelated_message_after_a_live_question_is_not_routed():
    long = "Thanks, now tell me in detail how he designed the connection handling in his server and why"
    assert route(long, ["What is his Codeforces rating?"], REPOS) is None


MORE = ["me/llm-gateway", "me/Khaao", "me/Typeahead-System", "me/sasta-ollama", "me/HostelHub", *REPOS]
RATING = "What is his Codeforces rating?"


@pytest.mark.parametrize(
    "question",
    [
        "How does Khaao push live order updates to students?",
        "How does HostelHub show changes to other users?",
        "What is the last step of the Typeahead-System pipeline?",
        "Why does the llm-gateway stop after the last provider?",
        "Which project of his helps with coding contests or problem sets?",
        "What does the submission page of Khaao show?",
        "How are search results rated in Typeahead-System?",
        "What problem is solved by his gateway?",
        "Does Diablo index the repo again after a new push?",
        "Would he like to build new things at a startup?",
    ],
)
def test_a_question_about_how_an_app_works_is_not_live(question):
    assert route(question, [], MORE) is None


@pytest.mark.parametrize(
    "question,tool,arguments",
    [
        ("codefroces ratng", "get_cp_profiles", {"site": "codeforces"}),
        ("leetcod rating??", "get_cp_profiles", {"site": "leetcode"}),
        ("his code chef", "get_cp_profiles", {"site": "codechef"}),
        ("leet code count", "get_cp_profiles", {"site": "leetcode"}),
        ("LC?", "get_cp_profiles", {"site": "leetcode"}),
        ("which problems is he solving this week", "get_cp_profiles", {"site": "all"}),
        ("wat did he comit latly", "list_my_repos", {}),
        ("Has he started anything new?", "list_my_repos", {}),
        ("What did he build recently?", "list_my_repos", {}),
        ("what project is he on at the moment", "list_my_repos", {}),
        ("aaj kal kya bana raha hai", "list_my_repos", {}),
        ("ippudu em chestunnadu", "list_my_repos", {}),
        ("When was the gateway last updated?", "get_repo_activity", {"repo": "llm-gateway"}),
        ("What changed in the gateway lately?", "get_repo_activity", {"repo": "llm-gateway"}),
        ("Who committed to Khaao last?", "get_repo_activity", {"repo": "Khaao"}),
        ("What did he change last in Khaao?", "get_repo_activity", {"repo": "Khaao"}),
        ("Is Khaao still maintained?", "get_repo_activity", {"repo": "Khaao"}),
        ("when did he last touch sasta ollama", "get_repo_activity", {"repo": "sasta-ollama"}),
    ],
)
def test_typos_short_forms_and_mixed_languages_are_routed(question, tool, arguments):
    found = route(question, [], MORE)
    assert found is not None and (found.tool, found.arguments) == (tool, arguments)


@pytest.mark.parametrize("question", ["How does it handle requests concurrently?", "Is he racing against time?", "ok"])
def test_a_normal_word_is_not_taken_for_a_typo(question):
    assert route(question, [], MORE) is None


@pytest.mark.parametrize(
    "question",
    [
        "Thanks, that helps!",
        "What did he study there?",
        "What about his education?",
        "and how does it work?",
        "How is that related to his job?",
        "What about his projects?",
    ],
)
@pytest.mark.parametrize("before", [RATING, "What is he building right now?"])
def test_a_new_subject_after_a_live_question_is_not_live(question, before):
    assert route(question, [before], MORE) is None


def test_a_chain_of_follow_ups_goes_back_to_the_question_that_named_the_site():
    asked = [RATING, "and his highest?"]
    assert route("when was that?", asked, MORE).arguments == {"site": "codeforces"}
    assert route("and the latest?", [RATING, "Where does he study?"], MORE) is None


def test_a_follow_up_about_activity_takes_the_repo_that_was_asked_about():
    asked = ["Tell me about Khaao"]
    for question in ("When did he last update it?", "What were the latest commits?", "Is it still maintained?"):
        found = route(question, asked, MORE)
        assert found is not None and (found.tool, found.arguments) == ("get_repo_activity", {"repo": "Khaao"})
    assert route("How does it work?", asked, MORE) is None
    assert route("What are his latest repositories?", asked, MORE).tool == "list_my_repos"


@pytest.mark.parametrize(
    "question,tool",
    [
        ("How does the gateway fail over? And what did he push last?", "list_my_repos"),
        ("Why did he choose Qdrant, and what is he building now?", "list_my_repos"),
        ("How does Khaao work and when was it last updated?", "get_repo_activity"),
        ("How does the search work, and what is his LeetCode rating?", "get_cp_profiles"),
    ],
)
def test_the_live_half_of_a_double_question_is_found(question, tool):
    found = route(question, [], MORE)
    assert found is not None and found.tool == tool
