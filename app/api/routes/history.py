"""
分析历史记录 API 路由

提供以下接口：
- GET /api/history - 获取历史记录列表
- GET /api/history/{thread_id} - 获取单条记录详情
- DELETE /api/history/{thread_id} - 删除记录
- GET /api/history/search - 搜索记录
"""

import asyncio
import json
import logging
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict

from app.config import get_settings
from app.services.directional_replay_v2 import evaluate_direction_v2, replay_window_start
from app.services.ic_service import (
    evaluate_calibration_groups,
    evaluate_confidence_calibration,
    evaluate_decision_ic,
    evaluate_ic_decay,
    evaluate_regime_conditional_ic,
    evaluate_topk_portfolio,
)
from app.services.research.report_access import (
    completed_history,
    require_run,
    shared_visit,
    visible_history,
)
from app.services.research.report_evidence import project
from app.storage.database import AnalysisRecord, get_database
from app.tools.data.directional_history import fetch_directional_history, replay_window_end
from app.tools.data.exchange_sessions import SUPPORTED_WINDOWS

logger = logging.getLogger(__name__)
router = APIRouter()


# ============ 响应模型 ============


class HistoryListItem(BaseModel):
    """历史记录列表项"""

    id: int
    thread_id: str
    symbols: list[str]
    query: str
    status: str
    created_at: str
    updated_at: str
    execution_time: float

    can_delete: bool = True
    model_config = ConfigDict(from_attributes=True)


class HistoryDetail(BaseModel):
    """历史记录详情"""

    id: int
    thread_id: str
    symbols: list[str]
    query: str
    status: str
    result: dict
    reading: dict
    created_at: str
    updated_at: str
    execution_time: float


class HistoryListResponse(BaseModel):
    """历史记录列表响应"""

    items: list[HistoryListItem]
    total: int
    page: int
    page_size: int
    has_more: bool


class HistoryStatsResponse(BaseModel):
    """历史统计响应"""

    total_analyses: int
    completed: int
    failed: int
    pending: int
    running: int


# ============ 辅助函数 ============


def record_to_list_item(record: AnalysisRecord) -> HistoryListItem:
    """将数据库记录转换为列表项"""
    try:
        symbols = json.loads(record.symbols) if record.symbols else []
    except json.JSONDecodeError:
        symbols = []

    return HistoryListItem(
        can_delete=not shared_visit(),
        id=record.id,
        thread_id=record.thread_id,
        symbols=symbols,
        query=record.query or "",
        status=record.status,
        created_at=record.created_at,
        updated_at=record.updated_at,
        execution_time=record.execution_time or 0.0,
    )


def record_to_detail(record: AnalysisRecord) -> HistoryDetail:
    """将数据库记录转换为详情"""
    try:
        symbols = json.loads(record.symbols) if record.symbols else []
    except json.JSONDecodeError:
        symbols = []

    try:
        result = json.loads(record.result) if record.result else {}
    except json.JSONDecodeError:
        result = {}

    return HistoryDetail(
        id=record.id,
        thread_id=record.thread_id,
        symbols=symbols,
        query=record.query or "",
        status=record.status,
        result=result,
        reading=project(record.thread_id, result, status=record.status, query=record.query, symbols=symbols),
        created_at=record.created_at,
        updated_at=record.updated_at,
        execution_time=record.execution_time or 0.0,
    )


# ============ API 端点 ============


@router.get("", response_model=HistoryListResponse)
async def list_history(
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=100, description="每页数量"),
    status: str | None = Query(None, description="状态过滤"),
):
    """
    获取分析历史记录列表

    Args:
        page: 页码（从1开始）
        page_size: 每页数量
        status: 可选的状态过滤

    Returns:
        分页的历史记录列表
    """
    logger.info(f"[History API] 获取列表: page={page}, page_size={page_size}, status={status}")

    db = get_database()

    # 计算偏移量
    offset = (page - 1) * page_size

    # 获取记录
    records, total = visible_history(db, limit=page_size, offset=offset, status=status)

    # 转换为响应格式
    items = [record_to_list_item(r) for r in records]

    logger.info(f"[History API] 返回 {len(items)} 条记录，总计 {total} 条")

    return HistoryListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        has_more=(offset + len(items)) < total,
    )


@router.get("/stats", response_model=HistoryStatsResponse)
async def get_history_stats():
    """
    获取历史统计信息

    Returns:
        各状态的记录数量统计
    """
    logger.info("[History API] 获取统计信息")

    db = get_database()

    return HistoryStatsResponse(
        total_analyses=visible_history(db)[1],
        completed=visible_history(db, status="completed")[1],
        failed=visible_history(db, status="failed")[1],
        pending=visible_history(db, status="pending")[1],
        running=visible_history(db, status="running")[1],
    )


@router.get("/search")
async def search_history(
    keyword: str = Query(..., min_length=1, description="搜索关键词"),
    limit: int = Query(20, ge=1, le=50, description="返回数量"),
):
    """
    搜索历史记录

    Args:
        keyword: 搜索关键词（匹配股票代码或查询内容）
        limit: 返回数量

    Returns:
        匹配的记录列表
    """
    logger.info(f"[History API] 搜索: keyword={keyword}, limit={limit}")

    db = get_database()
    records, _ = visible_history(db, keyword=keyword, limit=limit)
    items = [record_to_list_item(r) for r in records]

    logger.info(f"[History API] 搜索到 {len(items)} 条记录")

    return {"items": items, "keyword": keyword, "count": len(items)}


@router.get("/ic")
async def decision_layer_ic(
    horizon_bars: int = Query(20, ge=1, le=250, description="前向窗口（交易日数）"),
    limit: int = Query(200, ge=1, le=1000, description="检查的最近完成记录数"),
):
    """
    决策层信号质量：历史推荐的秩 IC / ICIR

    把已完成运行的每 symbol 复合分与实现的前向收益做 Spearman 秩相关
    （逐运行 IC），聚合为 ICIR 与 t 统计量 —— 「过去的推荐到底准不准」
    从自评变成可测量。历史不足时如实返回 insufficient_history。
    """
    from time import time

    start = time()
    try:
        result = await evaluate_decision_ic(horizon_bars=horizon_bars, limit=limit)
        result["execution_time"] = round(time() - start, 3)
        return result
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except Exception as e:  # noqa: BLE001
        logger.error(f"[History API] IC 评估失败: {e}")
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.get("/ic/decay")
async def decision_ic_decay(
    horizons: str = Query("5,10,20,60", description="逗号分隔的前向窗口列表（交易日，最多 6 个）"),
    limit: int = Query(200, ge=1, le=1000, description="检查的最近完成记录数"),
):
    """
    决策层信号质量：IC 衰减曲线

    一次重放内对多个前向窗口分别算秩 IC——信号排序能力随持有期拉长
    如何衰减、自然持有期在哪，从不可见变成一条曲线。每个窗口独立
    判定成熟度（5 日成熟的 run 在 60 日可能仍未成熟）。
    """
    from time import time

    start = time()
    try:
        parsed = [int(h) for h in horizons.split(",") if h.strip()]
        result = await evaluate_ic_decay(horizons=parsed, limit=limit)
        result["execution_time"] = round(time() - start, 3)
        return result
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except Exception as e:  # noqa: BLE001
        logger.error(f"[History API] IC 衰减评估失败: {e}")
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.get("/ic/calibration")
async def decision_confidence_calibration(
    horizon_bars: int = Query(20, ge=1, le=250, description="前向窗口（交易日数）"),
    limit: int = Query(200, ge=1, le=1000, description="检查的最近完成记录数"),
):
    """
    决策置信度校准：Brier / 可靠性曲线

    把历史运行里 buy/sell 的 confidence 当作「方向判对的概率」来对账：
    Brier 分、对基准率的 Brier skill score、按置信度分桶的实证正确率
    （可靠性图）。hold 无方向主张、不参与校准。历史不足时如实返回
    insufficient_history。
    """
    from time import time

    start = time()
    try:
        result = await evaluate_confidence_calibration(horizon_bars=horizon_bars, limit=limit)
        result["execution_time"] = round(time() - start, 3)
        return result
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except Exception as e:  # noqa: BLE001
        logger.error(f"[History API] 置信度校准失败: {e}")
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.get("/ic/calibration/groups")
async def decision_calibration_groups(
    horizon_bars: int = Query(20, ge=1, le=250),
    limit: int = Query(200, ge=1, le=1000),
):
    """Legacy diagnostics separated by execution path and formula version."""
    return await evaluate_calibration_groups(horizon_bars=horizon_bars, limit=limit)


@router.get("/direction-v2")
async def strict_direction_replay(
    horizon_bars: int = Query(20, ge=1, le=250),
    limit: int = Query(20, ge=1, le=50),
):
    """Opt-in strict replay, isolated from legacy creation-date statistics."""
    if not get_settings().directional_replay_v2_enabled:
        return {
            "method": "direction_close_after_observation_v2",
            "status": "disabled",
            "reason": "feature_disabled",
            "horizon_bars": horizon_bars,
            "counts": {},
            "observations": [],
        }

    records = completed_history(get_database(), limit)
    now = datetime.now(UTC)
    # A record observed before the calendar's range is left out on its own; the
    # price request still starts at the earliest observation inside it.
    window = SUPPORTED_WINDOWS["XNYS"]
    start = replay_window_start(records, now, not_before=window[0])
    end = replay_window_end(now)
    attempted: set[str] = set()
    omitted: set[str] = set()
    source_use_confirmed = get_settings().directional_replay_source_use_confirmed

    async def bounded_history(symbol: str):
        if not source_use_confirmed:
            return {"status": "source_use_not_confirmed"}
        if symbol not in attempted and len(attempted) >= 10:
            omitted.add(symbol)
            return {"status": "request_budget_exhausted"}
        if start is None or start < window[0] or end < start:
            return {"status": "unavailable", "reason": "calendar_mismatch"}
        attempted.add(symbol)
        return await fetch_directional_history(symbol, start=start.isoformat(), end=end.isoformat())

    try:
        async with asyncio.timeout(20):
            result = await evaluate_direction_v2(
                records, bounded_history, horizon_bars=horizon_bars, calendar_window=window
            )
    except TimeoutError:
        return {
            "method": "direction_close_after_observation_v2",
            "status": "unavailable",
            "reason": "request_timed_out",
            "horizon_bars": horizon_bars,
            "counts": {},
            "observations": [],
            "records_examined": len(records),
            "symbols_attempted": len(attempted),
        }

    counts = result["counts"]
    if counts.get("evaluated"):
        status, reason = "ok", None
    elif counts.get("excluded_source_use_not_confirmed"):
        status, reason = "unavailable", "source_use_not_confirmed"
    elif counts.get("excluded_missing_price_convention") or counts.get("excluded_missing_calendar"):
        status, reason = "unavailable", "price_or_calendar_unverified"
    elif counts.get("excluded_source_unavailable"):
        status = "unavailable"
        reason = next((key.removeprefix("source_rejection_") for key in counts
                       if key.startswith("source_rejection_")), "source_unavailable")
    elif counts.get("pending_maturity") or counts.get("pending_entry"):
        status, reason = "unavailable", "pending_maturity"
    elif counts.get("records_outside_calendar_window"):
        status, reason = "unavailable", "outside_calendar_window"
    else:
        status, reason = "unavailable", "no_eligible_claims"
    return {
        **result,
        "status": status,
        "reason": reason,
        "records_examined": len(records),
        "symbols_attempted": len(attempted),
        "symbols_omitted_by_limit": len(omitted),
    }


@router.get("/ic/regime")
async def decision_ic_by_regime(
    horizon_bars: int = Query(20, ge=1, le=250, description="前向窗口（交易日数）"),
    limit: int = Query(200, ge=1, le=1000, description="检查的最近完成记录数"),
):
    """
    决策层信号质量：按市场状态分桶的秩 IC

    同一份重放按 run 当时的市场状态（牛/熊/震荡，读基准分类）分桶
    聚合——「这套推荐在什么市场里更可信」。未记录状态的 run（regime
    上线前的历史、基准降级跑）单列 unknown 桶，绝不混入已测桶。
    桶内不足 MIN_IC_RUNS 个 run 时如实 insufficient_history。
    """
    from time import time

    start = time()
    try:
        result = await evaluate_regime_conditional_ic(horizon_bars=horizon_bars, limit=limit)
        result["execution_time"] = round(time() - start, 3)
        return result
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except Exception as e:  # noqa: BLE001
        logger.error(f"[History API] 状态条件 IC 评估失败: {e}")
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.get("/portfolio")
async def topk_portfolio(
    horizon_bars: int = Query(20, ge=1, le=250, description="前向窗口（交易日数）"),
    top_k: int = Query(1, ge=1, le=10, description="按复合分取前 k 名等权持有"),
    limit: int = Query(200, ge=1, le=1000, description="检查的最近完成记录数"),
):
    """
    决策层信号质量：top-k 等权组合 vs 全截面等权基准

    IC 回答「排序准不准」，这里回答「照着排序做会怎样」：每个历史 run
    按复合分取前 k 名等权持有 horizon_bars 个交易日，与等权持有全部
    有分标的的基准比较超额收益。截面不足 k+1 个标的的 run 记
    runs_narrow（排序无可执行空间），不伪造零超额。成本/滑点未计
    （caveat 披露）。历史不足时如实 insufficient_history。
    """
    from time import time

    start = time()
    try:
        result = await evaluate_topk_portfolio(top_k=top_k, horizon_bars=horizon_bars, limit=limit)
        result["execution_time"] = round(time() - start, 3)
        return result
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except Exception as e:  # noqa: BLE001
        logger.error(f"[History API] top-k 组合评估失败: {e}")
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.get("/{thread_id}/dependents")
async def get_history_dependents(thread_id: str):
    from app.services.research.events import dependents

    require_run(thread_id)
    if shared_visit():
        raise HTTPException(403, "公共环境仅可查看报告")
    return dependents(thread_id)


@router.get("/{thread_id}")
async def get_history_detail(thread_id: str):
    """
    获取单条历史记录详情

    Args:
        thread_id: 工作流线程 ID

    Returns:
        完整的分析记录详情
    """
    logger.info(f"[History API] 获取详情: thread_id={thread_id}")

    db = get_database()
    require_run(thread_id)
    record = db.get_record(thread_id)

    if not record:
        logger.warning(f"[History API] 记录不存在: thread_id={thread_id}")
        raise HTTPException(status_code=404, detail="记录不存在")

    logger.info(f"[History API] 返回详情: thread_id={thread_id}")
    return record_to_detail(record)


@router.delete("/{thread_id}")
async def delete_history(thread_id: str, mode: Literal["cancel", "report_only", "cascade"] | None = None):
    """
    删除历史记录

    Args:
        thread_id: 工作流线程 ID

    Returns:
        删除结果
    """
    logger.info(f"[History API] 删除记录: thread_id={thread_id}")

    from app.services.research.events import delete_report

    if shared_visit():
        raise HTTPException(403, "公共环境无法删除报告")
    result = delete_report(thread_id, mode)
    if mode != "cancel":
        from app.api.routes import agent, analysis, report_questions

        report_questions.forget_report(thread_id)
        agent._results.pop(thread_id, None)
        agent._progress_states.pop(thread_id, None)
        analysis.workflows.pop(thread_id, None)
    if mode is None:
        return {"success": True, "message": "记录已删除", "thread_id": thread_id}
    return result
