import re

TOOL_PREFIX = "TOOL:"
_THINK_OPEN, _THINK_CLOSE = "<think>", "</think>"
_TOOL_START = re.compile(r"\n[ \t]*TOOL:|TOOL:[ \t]*\{")
_FENCE_BEFORE_TOOL = re.compile(r"[ \t]*```[A-Za-z]*\s*$")
_UNDECIDED_TAIL = re.compile(r"\s*(?:`{1,3}[A-Za-z]*\s*)?(?:T(?:O(?:O(?:L(?::[ \t]*)?)?)?)?)?$")


class ReplyStream:
    """Feed the model's deltas in; feed() returns the text that may be shown now.

    A leading <think> block is dropped. Trailing white space and anything that could still turn into a
    tool call (a TOOL: line, a code fence in front of one) is held back until the next characters decide.
    From the TOOL: that starts a line, or is followed by {, nothing is shown: it is the tool call.
    What feed() and finish() return, joined, is exactly self.text."""

    def __init__(self):
        self.text = ""
        self.tool_text = ""
        self._start = ""
        self._at_start = True
        self._held = "\n"

    def feed(self, delta: str) -> str:
        if self.tool_text:
            self.tool_text += delta
            return ""
        if self._at_start:
            self._start += delta
            delta = self._leave_start()
        return self._release(delta)

    def finish(self) -> str:
        if self._at_start and not self._start.lstrip().startswith(_THINK_OPEN):
            self._held += self._start
        if self.tool_text:
            return ""
        shown = self._show(self._held.rstrip())
        self._held = ""
        return shown

    def _leave_start(self) -> str:
        head = self._start.lstrip()
        if head.startswith(_THINK_OPEN):
            end = head.find(_THINK_CLOSE)
            if end == -1:
                return ""
            self._at_start = False
            return head[end + len(_THINK_CLOSE) :]
        if _THINK_OPEN.startswith(head):
            return ""
        self._at_start = False
        return self._start

    def _release(self, delta: str) -> str:
        pending = self._held + delta
        call = _TOOL_START.search(pending)
        if call:
            before = _FENCE_BEFORE_TOOL.sub("", pending[: call.start()]).rstrip()
            self.tool_text = pending[call.start() :].lstrip()
            self._held = ""
            return self._show(before)
        tail = _UNDECIDED_TAIL.search(pending).start()
        self._held = pending[tail:]
        return self._show(pending[:tail])

    def _show(self, text: str) -> str:
        if not self.text:
            text = text.lstrip()
        self.text += text
        return text
