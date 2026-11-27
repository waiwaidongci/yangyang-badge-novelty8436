# 展会周转证件夹滑扣回库复测

回展仓 9 名器材管理员回收会议和展览归还的可循环证件夹。不同版型的滑扣有各自的正常行程和空载复位范围。过去按统一上下限处理，容易把薄夹与宽夹的结构差异列为故障，还常漏掉同版型内启动力和复位时间一起偏离的留滞件。

## 启动与权限

```sh
cp .env.example .env
docker compose build backend
docker compose up -d --no-build --wait
curl -fsS http://127.0.0.1:19438/api/spec
```

`backend` 提供 FastAPI，`worker` 执行核边界筛查，PostgreSQL 16 保存台账、运行、复核和审计，Redis 用于唤醒 worker。数据库宿主端口为 `17938`，API 和数据库均绑定本机。`docker compose down` 保留具名卷。演示数据默认自动加载，也可执行 `docker compose exec -T backend python -m scripts.seed_demo` 检查。

| 演示账号 | 密码 | 权限 |
|---|---|---|
| `analyst@demo.local` | `Demo-2611!` | 导入台账、提交计算、查看未签核结果 |
| `admin@demo.local` | `Demo-2611!` | 审阅复测单、确认或拒绝签核、查看审计 |
| `viewer@demo.local` | `Demo-2611!` | 浏览台账与获批结果、导出交接单 |

`POST /api/auth/login` 接受电子邮件和密码，业务接口使用 `Authorization: Bearer <token>`。OpenAPI JSON 位于 `/api/openapi.json`。

1. `GET /api/spec` 查看字段及 `nu`、`reference_quantile` 的参数范围。`GET /api/datasets` 读取演示台账 ID。
2. `POST /api/datasets` 接收 `{"name":"本周证件夹回库","csv":"…"}`。CSV 依次填写 `part_id,bench_lot,partition,clip_variant,stroke_mm,slide_force_n,settle_ms,guide_gap_mm`。
3. `POST /api/runs` 提交 `{"label":"周五复测单","dataset_id":1,"settings":{"nu":0.12,"reference_quantile":0.92}}`。
4. `GET /api/runs/{id}` 检查优先复测、系列待查及记录区间。`POST /api/runs/{id}/review` 提交 `{"decision":"approved","note":"已确认同批复测安排"}`。
5. 从 `/api/runs/{id}/export/badge_retest` 下载扣件、原始读数、复测口径及最近历史参照件。`series_calibration` 和 `calibration_parts` 可单独导出。
6. 旧台架单元格可直接填写闭区间，例如 `3.1~3.4`、`[3.1,3.4]` 或 `3.1-3.4`。系统沿用同版型 SVM 与校准复测线核查整个取值盒：全部可能分数严格越线才排复测，全部不越线才留档；同时存在越线/不越线取值转人工，中断或预算内未查清的范围在交班单的 `manual_unresolved` 区单列。
7. `POST /api/runs/{id}/resume` 从已持久化的范围检查点续跑；`GET /api/runs/{id}/handover` 或 `/api/handovers/{id}` 查看分类交接单。复核签核会冻结当时已定下的结果与实物去向；签核后才落定的判定只进入 `post_sign_basis`，不回改已签交接单。

## 读数范围、续跑与签核并发

- 领域入口为 `src/domain/range_checks.py`：`investigate_range()` 返回 `all_above`、`all_below`、`mixed` 或 `unresolved`，检查点是 JSON 可序列化字典；`resume()`/`analyze(..., checkpoint=...)` 可从尚未查清的子区间继续。
- 交接报表同时提供 `shift_handover`、`handover_retest`、`handover_archive`、`handover_manual_mixed`、`handover_unresolved` 等导出键，便于交接单分类分写。
- 范围判定落库在 `range_findings`，签核快照在 `reviews.snapshot` 与 `handover_orders`。签核和判定都先争用 `analysis_runs` 行锁，以提交顺序作为“签前/签后”的并发边界。

## 模型与适用范围

整批区分参考、校准和待检。每个版型至少需要 12 条不同的参考测次。用参考件标准化四个读数并拟合 RBF 一类 SVM，新颖度取模型判别函数的相反数。数值越高，测件越偏离学习到的正常边界。最近参考件只用于追溯人工复测。各系列使用至少 10 条独立校准件，以 `higher` 规则取校准分位作为阈值。分数严格越线的待检件列为优先复测。未知夹体版型、参照或校准量不足时进入人工核查。参照数据、分位配置和版型覆盖共同决定结果。

业务算法、数据约束和报表在 `backend/src/domain`。`reference`、`calibration` 和 `pending` 在 `settings.py` 定义，并由 `records.py` 校验。`Role`、`RunStatus` 和 `Decision` 位于 `backend/src/constants/workflow.py`，供权限与运行签核流程共用。环境变量样例位于 `.env.example`。第三方依赖采用各自的许可证。
