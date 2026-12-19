"""Tool registry for the ReAct agent."""

from langchain_core.tools import BaseTool

_TOOLS: dict[str, BaseTool] = {}

# How the UI names each tool, keyed by tool name. The result and progress
# responses carry it, so a page names a tool without a dictionary of its own.
TOOL_NAMES_ZH: dict[str, str] = {
    "fetch_stock_data_tool": "获取行情数据",
    "get_historical_prices": "获取历史价格",
    "analyze_technical": "技术分析",
    "analyze_fundamental": "基本面分析",
    "analyze_valuation": "估值分析",
    "analyze_sentiment": "情绪分析",
    "assess_risk": "风险评估",
    "get_stock_overview": "公司概览",
    "calculate_position_size": "计算建议仓位",
    "generate_report": "生成报告",
}


def register_tool(tool: BaseTool) -> None:
    _TOOLS[tool.name] = tool


def get_tool(name: str) -> BaseTool | None:
    return _TOOLS.get(name)


def get_all_tools() -> list[BaseTool]:
    return list(_TOOLS.values())


def clear_registry() -> None:
    _TOOLS.clear()
