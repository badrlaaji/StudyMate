"""Failures the student can fix: a code for the web page, a message for the logs."""


class AppError(RuntimeError):
    """An error with a stable code; the page shows the matching advice.

    Codes: quota, overload, llm_key, llm_network, llm, offline, not_indexed. The API
    adds database and unknown, Next.js adds api (texts: "problems" in frontend/i18n).
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
