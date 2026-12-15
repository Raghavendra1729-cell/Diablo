from pydantic import Field

from src.llm.schemas import StrictModel

NAME_PATTERN = r"^[A-Za-z0-9_-][A-Za-z0-9_.-]*/[A-Za-z0-9_-][A-Za-z0-9_.-]*$"


class RepoUpsert(StrictModel):
    full_name: str = Field(pattern=NAME_PATTERN, max_length=200)
    enabled: bool = True
    include_paths: list[str] | None = None
    third_party_paths: list[str] | None = None
    own_work: bool = False


class ReindexRequest(StrictModel):
    repo: str = Field(pattern=NAME_PATTERN, max_length=200)
