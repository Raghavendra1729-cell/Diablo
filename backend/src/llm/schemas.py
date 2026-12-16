from typing import Literal, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator

DATE_PATTERN = r"^\d{4}-\d{2}-\d{2}$"
TIME_PATTERN = r"^(?:[01]\d|2[0-3]):[0-5]\d$"


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class CheckAvailabilityArguments(StrictModel):
    date: str = Field(pattern=DATE_PATTERN, description="Day to check, YYYY-MM-DD")


class BookMeetingArguments(StrictModel):
    date: str = Field(pattern=DATE_PATTERN, description="Day of the meeting, YYYY-MM-DD")
    time: str = Field(pattern=TIME_PATTERN, description="Start time, 24-hour HH:MM, IST")
    email: str = Field(min_length=3, max_length=254, description="The visitor's email address")
    name: str = Field(min_length=1, max_length=120, description="The visitor's full name")

    @field_validator("email")
    @classmethod
    def validate_email_shape(cls, value: str) -> str:
        local, separator, domain = value.rpartition("@")
        if not separator or not local or "." not in domain or domain.startswith("."):
            raise ValueError("email must be a valid address")
        return value


class ReadFileArguments(StrictModel):
    repo: str = Field(min_length=1, max_length=120, description="Repository name as shown in the context")
    path: str = Field(min_length=1, max_length=300, description="File path exactly as shown in a file card")
    start_line: int = Field(default=1, ge=1, description="First line to read")


class GetCpProfilesArguments(StrictModel):
    site: str = Field(
        default="all",
        max_length=30,
        description="The one coding platform the visitor named, in lowercase, or all when none or several are named",
    )


class ListMyReposArguments(StrictModel):
    limit: int = Field(default=6, ge=1, le=10, description="How many repositories to list, 1 to 10")


class GetRepoActivityArguments(StrictModel):
    repo: str = Field(min_length=1, max_length=120, description="Repository name only, as the visitor wrote it")


class CheckAvailabilityCall(StrictModel):
    name: Literal["check_availability"]
    arguments: CheckAvailabilityArguments


class BookMeetingCall(StrictModel):
    name: Literal["book_meeting"]
    arguments: BookMeetingArguments


class ReadFileCall(StrictModel):
    name: Literal["read_file"]
    arguments: ReadFileArguments


class GetCpProfilesCall(StrictModel):
    name: Literal["get_cp_profiles"]
    arguments: GetCpProfilesArguments


class ListMyReposCall(StrictModel):
    name: Literal["list_my_repos"]
    arguments: ListMyReposArguments


class GetRepoActivityCall(StrictModel):
    name: Literal["get_repo_activity"]
    arguments: GetRepoActivityArguments


ToolCallSchema = Union[
    ReadFileCall,
    CheckAvailabilityCall,
    BookMeetingCall,
    GetCpProfilesCall,
    ListMyReposCall,
    GetRepoActivityCall,
]
