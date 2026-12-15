from dataclasses import dataclass
from typing import Any


@dataclass
class ToolResult:
    success: bool
    data: dict[str, Any] | None = None
    error: str | None = None
    message: str = ""
