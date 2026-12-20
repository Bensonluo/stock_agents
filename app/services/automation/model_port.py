"""Model interface; documents passed to a model are untrusted data."""

from typing import Protocol


class ModelPort(Protocol):
    def complete(self, system: str, user: str) -> str: ...


class ModelUnavailableError(RuntimeError):
    pass


class LLMModel:
    def __init__(self, client):
        self.client = client

    def complete(self, system: str, user: str) -> str:
        if self.client is None:
            raise ModelUnavailableError("model_unavailable")
        response = self.client.invoke([("system", system), ("user", user)])
        return response.content


class ScriptedModel:
    def __init__(self, responses: list[str]):
        self.responses = iter(responses)

    def complete(self, system: str, user: str) -> str:
        return next(self.responses)
