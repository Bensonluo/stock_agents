# 严格时间回放接口

Phase 0 的研究接口使用独立的回放口径。原有 IC、校准和分组接口保留任务创建日期口径，不能将两类结果混算。

## 访问与范围

- `GET /api/history/direction-v2?horizon_bars=20&limit=20`
- `horizon_bars` 为 1 至 250 个交易日，`limit` 为 1 至 50 条最近完成记录。默认分别为 20。
- `DIRECTIONAL_REPLAY_V2_ENABLED` 默认 `false`。关闭时返回 `status=disabled`，不读取历史或请求行情。历史页面仅在用户点击检查时请求接口。
- 开启后每次最多尝试 10 个不同标的，并限制整个请求为 20 秒。未尝试的标的数由 `symbols_omitted_by_limit` 给出。超时不返回部分结论。

## 状态与数据边界

回放优先使用保存的判断快照及带时区的可见时间。样本必须具备同一口径价格和完整交易所收盘日历，起点是可见时刻之后的第一个收盘。旧记录若没有可信时间则排除。所需观察日价格缺失时不顺延或填补，尚未成熟时单列。方向判断、来源、公式版本和入退出日期保留在返回的 `observations` 中。

当前生产路径使用 `fetch_directional_history`。该适配器保留行情来源和部分元数据，但现阶段不能证明复权口径或完整交易日历，因此返回未验证状态。开启开关后，对此类数据的响应为 `status=unavailable`、`reason=price_or_calendar_unverified`，不会当成有效样本。`counts` 将超限、数据源失败和复权未确认分别计数，无结论时 `observations` 为空。没有方向性记录返回 `no_eligible_claims`，观察窗口未成熟返回 `pending_maturity`，数据源失败返回 `source_unavailable`，超时返回 `request_timed_out`。

NYSE 日历适配器目前只提供 2020-01-01 至 2026-12-31 的 XNYS 收盘时段。它未连接这一生产接口，也不证明价格完整或复权准确。未来接入之前，需要针对指定交易所的来源、复权、停牌缺价、公司行动和历史日历覆盖完成真实数据验证。

## 本地验证

```bash
.venv/bin/python -m pytest tests/unit/api/test_strict_direction_route.py tests/unit/services/test_directional_replay_v2.py tests/unit/tools/test_exchange_sessions.py tests/unit/tools/test_directional_history_metadata.py -q
cd frontend
npm test -- --run src/components/history/strict-direction-replay.test.tsx
```
