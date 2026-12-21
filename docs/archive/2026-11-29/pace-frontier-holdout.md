# 固定质量门 PRE holdout 结果

## 协议

- 阈值在开发集扫掠后预先固定为 `agreement < 0.15`。
- 使用统一数据集中的 12 道 PRE 题；这些题不参与开发阈值选择。
- 先冻结每题 baseline（BM25+向量 RRF）与 corrective facet context，再读取 gold。
- PRE facet embedding 独立生成：21 个 planned facets，复用 119 个已有兼容 facet 向量，新增 20 个 facet，3 批请求，未混用题目语义。
- 生产检索固定 `RRF(k=60)`，本轮无答案生成请求。

## 结果

- 题数：12
- 触发质量门：9/12
- 平均 proxy overlap：baseline `0.6377` → fixed-gate `0.6375`
- 整体 Δ：`-0.0003`
- 触发子集 Δ：`-0.0004`
- gold source recall：`0.7083`

逐题机器结果见 [pace-frontier-holdout.json](pace-frontier-holdout.json)。`PU-L3-PRE010` 触发后 Δ `-0.1309`，说明仅凭 BM25/向量集合不一致触发补检索不足以保证证据覆盖。

## 决策

`agreement < 0.15` **不晋级生产**。开发集正向结果未在 PRE holdout 复现；当前保留为离线诊断。下一轮改进方向应加入可审计的“问题义务/证据覆盖”信号（数值、条件、比较双方、版本）后再触发一次补检索，并在新的未参与开发题集上重新验证。
