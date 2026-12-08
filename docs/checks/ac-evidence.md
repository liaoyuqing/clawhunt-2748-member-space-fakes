# 验收状态与机器可读证据

本文件记录四类桩的验收映射与最近一次实测结果（服务、测试与桩代码同仓库）。

## 环境

| 组件 | 版本 / 来源 |
| --- | --- |
| Python | 3.11 |
| FastAPI | 0.115.6 |
| SQLAlchemy | 2.0.36 |
| Alembic | 1.14.0 |
| PostgreSQL | 16（真实实例，非 SQLite） |
| Redis | 7（真实实例） |
| Docker Compose | v5.8.1 |

## AC 映射

| AC | 断言 | 用例 | 实测 |
| --- | --- | --- | --- |
| AC1 | 一次企业微信发送后 outbox 恰好 1 条，收件人与内容完整 | tests/test_ac1_wecom.py | 4 passed |
| AC2 | 正确签名被测系统 200 验签通过；篡改签名 401 | tests/test_ac2_esign.py | 5 passed |
| AC3 | compose up 后 /healthz 200；reset 后 outbox 为空 | tests/test_ac3_health_reset.py + scripts/smoke.py | 3 passed，冒烟 11 项 PASS |
| AC4 | README 覆盖四类桩接口与环境变量 | tests/test_readme_ac4.py | 4 passed |

## 全量测试

    41 passed in 103.61s

## 冒烟（compose 网络内真实 HTTP）

    [PASS] AC3 /healthz status=ok checks={db:ok, redis:ok}
    [PASS] AC1 wecom outbox=1 recipient=zhangsan
    [PASS] AC2 signed callback accepted by SUT (200)
    [PASS] AC2 tampered signature rejected with 401
    [PASS] Visitor pass issued, redeemed once, second redeem 409
    [PASS] Programmable timeout makes the caller time out
    SMOKE PASSED (exit 0)

## 已知限制

- 开票不在本桩范围，复用回款与开票模块的 mock。
- 访客码核销只做单次幂等，不模拟闸机硬件心跳。
- 故障队列为进程级共享，并发用例需按渠道隔离。
