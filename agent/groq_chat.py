"""Groq chat model (open-weight models), with the same errors as the Gemini client."""

import groq
from langchain_core.exceptions import (
    ModelAPIError,
    ModelAuthenticationError,
    ModelConnectionError,
    ModelError,
    ModelInvalidRequestError,
    ModelNotFoundError,
    ModelPermissionDeniedError,
    ModelRateLimitError,
    ModelTimeoutError,
)
from langchain_groq import ChatGroq

ERRORS_BY_STATUS = {
    401: ModelAuthenticationError,
    403: ModelPermissionDeniedError,
    404: ModelNotFoundError,
    413: ModelRateLimitError,  # more tokens than the per-minute limit allows
    429: ModelRateLimitError,
}


def to_model_error(error: groq.APIError) -> ModelError:
    """Translate a Groq error; keep the server's suggested wait in the text."""
    if isinstance(error, groq.APITimeoutError):
        return ModelTimeoutError(str(error))
    if not isinstance(error, groq.APIStatusError):
        return ModelConnectionError(str(error))
    wait = error.response.headers.get("retry-after")
    text = f"{error} 'retryDelay': '{wait}s'" if wait else str(error)
    if error.status_code >= 500:
        return ModelAPIError(text)
    return ERRORS_BY_STATUS.get(error.status_code, ModelInvalidRequestError)(text)


class GroqChat(ChatGroq):
    """ChatGroq that raises LangChain errors and always follows the JSON schema."""

    def _generate(self, *args, **kwargs):
        """Call Groq (the raw client errors never leave this class)."""
        try:
            return super()._generate(*args, **kwargs)
        except groq.APIError as error:
            raise to_model_error(error) from error

    def with_structured_output(self, schema, **kwargs):
        """Strict JSON schema: the server cannot return another shape."""
        options = {"method": "json_schema", "strict": True, **kwargs}
        return super().with_structured_output(schema, **options)
