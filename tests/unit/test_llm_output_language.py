"""Every prompt whose text a reader sees says which language to write it in.

The UI is Chinese-first and the engines now state their sentences in Chinese;
an LLM writing prose for a reader follows its prompt's language, so a prompt
written in English hands an English paragraph to a Chinese page.
"""

from pathlib import Path

import pytest

from app.utils.llm_language import OUTPUT_LANGUAGE_RULE, report_language

ROOT = Path(__file__).resolve().parents[2] / "app"

# A module that asks the LLM for prose a reader sees, and the function holding it.
PROMPT_SITES = {
    "agents/report_agent.py": "_generate_llm_report",
    "agents/decision_agent.py": "_llm_decision_synthesis",
    "react_agent/prompts.py": "REASONING_SYSTEM_PROMPT",
    "research/analysts.py": "_SYSTEM_PROMPT",
    "research/narrator.py": "_SYSTEM_PROMPT",
}


@pytest.mark.parametrize(
    ("module", "holder"), sorted(PROMPT_SITES.items()), ids=lambda value: str(value)
)
def test_reader_facing_prompt_states_the_output_language(module: str, holder: str) -> None:
    source = (ROOT / module).read_text(encoding="utf-8")
    assert "from app.utils.llm_language import OUTPUT_LANGUAGE_RULE" in source
    assert source.count("OUTPUT_LANGUAGE_RULE") >= 2, holder


def test_rule_defaults_to_chinese_and_follows_the_query() -> None:
    assert "Simplified Chinese" in OUTPUT_LANGUAGE_RULE
    assert "user's query" in OUTPUT_LANGUAGE_RULE


def test_a_report_own_sentences_read_the_language_the_rule_names() -> None:
    # Words beside the symbols are a cue; a code alone, or no query, is none.
    assert report_language("Analyze Apple stock", ["AAPL"]) == "en"
    assert report_language("AAPL vs MSFT, which is better?", ["AAPL", "MSFT"]) == "en"
    assert report_language("600519 和 AAPL", ["600519", "AAPL"]) == "zh"
    assert report_language("NVDA", ["NVDA"]) == "zh"
    assert report_language("", ["NVDA"]) == "zh"


def test_the_synthesis_prompts_name_the_language_of_the_report_they_write() -> None:
    # The two prompts were written in Chinese, so an LLM answered in Chinese
    # on a report asked for in English; each now states the report's language.
    from app.research.analysts import _SYSTEM_PROMPT as PANEL_PROMPT
    from app.research.narrator import _SYSTEM_PROMPT as NARRATOR_PROMPT
    from app.utils.llm_language import OUTPUT_LANGUAGE_RULE, write_in

    for prompt in (PANEL_PROMPT, NARRATOR_PROMPT):
        assert OUTPUT_LANGUAGE_RULE in prompt
    assert write_in("en") == "Write in English."
    assert write_in("zh") == "Write in Simplified Chinese."


def test_report_template_titles_the_report_for_a_chinese_reader() -> None:
    from app.react_agent.prompts import REASONING_SYSTEM_PROMPT

    assert (
        '"title": "个股研究报告:SYMBOL (Research Report:SYMBOL when the query is in English)"'
        in REASONING_SYSTEM_PROMPT
    )
