"""Tests for the shared LLM structured-output helper."""

from typing import Literal

import pytest
from langchain_core.messages import AIMessage
from pydantic import BaseModel, Field

from app.utils.llm_json import ainvoke_json, extract_json


class _Panel(BaseModel):
    sentiment: Literal["positive", "negative", "neutral"] = "neutral"
    confidence: int = Field(default=50, ge=0, le=100)


class _FakeLLM:
    """Plain chat model stub: returns fixed content from ainvoke."""

    def __init__(self, content):
        self.content = content
        self.calls = []

    async def ainvoke(self, messages):
        self.calls.append(messages)
        return AIMessage(content=self.content)


class _StructuredLLM:
    """Native-path stub: with_structured_output returns a schema instance."""

    def __init__(self, result):
        self.result = result

    def with_structured_output(self, schema):
        self.schema = schema
        return self

    async def ainvoke(self, messages):
        return self.result


class _BrokenStructuredLLM:
    """Native path raises; plain ainvoke serves fenced JSON."""

    def __init__(self, content):
        self.content = content
        self.plain_calls = 0

    def with_structured_output(self, schema):
        raise RuntimeError("tool calling unsupported")

    async def ainvoke(self, messages):
        self.plain_calls += 1
        return AIMessage(content=self.content)


class TestExtractJson:
    def test_plain_object(self):
        assert extract_json('{"a": 1}') == {"a": 1}

    def test_fenced_json(self):
        assert extract_json('```json\n{"a": 1}\n```') == {"a": 1}

    def test_chatter_with_trailing_brace(self):
        # The old first-{-to-last-} slice would grab "} and { more" as JSON.
        text = 'Here you go: {"a": 1, "b": {"c": 2}} — hope that helps {ok}'
        assert extract_json(text) == {"a": 1, "b": {"c": 2}}

    def test_braces_inside_strings(self):
        assert extract_json('{"note": "contains } brace", "x": 1}') == {
            "note": "contains } brace",
            "x": 1,
        }

    def test_escaped_quotes_inside_strings(self):
        assert extract_json('{"note": "say \\"hi\\"", "x": 1}') == {"note": 'say "hi"', "x": 1}

    def test_array_payload(self):
        assert extract_json("prefix [1, 2, 3] suffix") == [1, 2, 3]

    def test_closers_only_truncation_is_repaired(self):
        """glm-5.3-flash intermittently drops trailing closing braces on
        longer generations (live 2026-11-28: a 753-char panel payload one
        '}' short dropped the whole analyst panel on ~1/3 of runs). The scan
        ends between tokens with open depth — append exactly the missing
        closers and retry."""
        assert extract_json('{"a": 1') == {"a": 1}
        assert extract_json('{"a": {"b": [1, 2]') == {"a": {"b": [1, 2]}}

    def test_truncated_mid_string_still_none(self):
        assert extract_json('{"a": "unclosed') is None

    def test_truncated_mid_value_still_none(self):
        assert extract_json('{"a": 1, "b":') is None

    def test_no_json_returns_none(self):
        assert extract_json("no json here") is None

    def test_empty_returns_none(self):
        assert extract_json("") is None
        assert extract_json(None) is None

    def test_invalid_json_returns_none(self):
        assert extract_json("{not valid json}") is None


class TestAinvokeJson:
    @pytest.mark.asyncio
    async def test_plain_prompt_path(self):
        llm = _FakeLLM('```json\n{"a": 1}\n```')
        result = await ainvoke_json(llm, system="s", user="u")
        assert result == {"a": 1}
        assert len(llm.calls) == 1

    @pytest.mark.asyncio
    async def test_schema_validated_prompt_path(self):
        llm = _FakeLLM('{"sentiment": "positive", "confidence": 80}')
        result = await ainvoke_json(llm, system="s", user="u", schema=_Panel)
        assert result == {"sentiment": "positive", "confidence": 80}

    @pytest.mark.asyncio
    async def test_schema_violation_degrades_to_none(self):
        llm = _FakeLLM('{"sentiment": "positive", "confidence": 500}')
        assert await ainvoke_json(llm, system="s", user="u", schema=_Panel) is None

    @pytest.mark.asyncio
    async def test_native_structured_output_path(self):
        llm = _StructuredLLM(_Panel(sentiment="negative", confidence=70))
        result = await ainvoke_json(llm, system="s", user="u", schema=_Panel)
        assert result == {"sentiment": "negative", "confidence": 70}

    @pytest.mark.asyncio
    async def test_native_failure_falls_back_to_prompt_json(self):
        llm = _BrokenStructuredLLM('verdict: {"sentiment": "neutral"}')
        result = await ainvoke_json(llm, system="s", user="u", schema=_Panel)
        assert result == {"sentiment": "neutral", "confidence": 50}
        assert llm.plain_calls == 1

    @pytest.mark.asyncio
    async def test_none_llm_returns_none(self):
        assert await ainvoke_json(None, system="s", user="u") is None

    @pytest.mark.asyncio
    async def test_ainvoke_failure_returns_none(self):
        class _Exploding:
            async def ainvoke(self, messages):
                raise RuntimeError("endpoint down")

        assert await ainvoke_json(_Exploding(), system="s", user="u") is None

    @pytest.mark.asyncio
    async def test_unparsable_content_returns_none(self):
        llm = _FakeLLM("the model rambled and never produced JSON")
        assert await ainvoke_json(llm, system="s", user="u") is None

    @pytest.mark.asyncio
    async def test_unparsable_content_log_carries_the_head(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A parse failure must quote the response head — the 2026-11-28
        flaky panel drop was undiagnosable because the boundary logged only
        the fact, never the content."""
        import app.utils.llm_json as llm_json_mod

        warnings: list[str] = []
        monkeypatch.setattr(llm_json_mod.logger, "warning", lambda msg: warnings.append(str(msg)))

        llm = _FakeLLM("sorry, here is prose instead")
        await ainvoke_json(llm, system="s", user="u")

        assert any("sorry, here is prose" in w for w in warnings)

    @pytest.mark.asyncio
    async def test_list_content_is_joined(self):
        class _MultiPart:
            async def ainvoke(self, messages):
                return AIMessage(content=['{"a": ', "1}"])

        assert await ainvoke_json(_MultiPart(), system="s", user="u") == {"a": 1}
