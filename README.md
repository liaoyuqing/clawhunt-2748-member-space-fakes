# 会员空间平台 · 外部依赖统一桩服务（e2e/fakes）

本仓库是「Stage iv 端到端联调与回归测试」阶段的外部依赖桩服务：把企业微信应用消息、短信、电子签、门禁访客码四类外部系统收敛成一个可编排、可断言、可重复的 FastAPI 服务。被测系统只改环境变量指向本服务，业务代码不改；桩本身不向任何真实第三方发请求，也不保存任何真实个人信息。

- 技术栈：Python 3.11、FastAPI、SQLAlchemy 2、Alembic、PostgreSQL 16、Redis 7
- 记录落库（PostgreSQL 16）：outbox、入站请求日志、编排故障、签署流程、访客码
- Redis：企业微信 access_token 缓存、Idempotency-Key 去重键、按前缀清理
- 全部样例数据均为虚构：张三 / 李四 / 示例科技 / 13800000000 / example.test
- 开票接口不在本桩内，复用回款与开票模块的 mock 实现（见第 10 节对接点）

## 1. 目录结构

    e2e/fakes/            服务源码（config、models、routers、signing、faults）
    alembic/              迁移脚本（0001_init 建 5 张表）
    tests/                pytest 用例 + 参考接收端 sut_app.py
    scripts/smoke.py      一行启动后的冒烟脚本
    Dockerfile            服务镜像
    docker-compose.yml    db + redis + fakes + sut-demo + smoke
    docs/checks/          AC 状态表与机器可读证据

## 2. 一键启动（Docker Compose）

    docker compose up -d --build

容器：db（postgres:16）、redis（redis:7.2-alpine）、fakes（本服务，容器内 8080，宿主机映射 18280）、sut-demo（参考接收端，用于验证回调签名）。

db 容器只服务本 compose 测试网络，使用容器内 trust 认证（不设口令）；若指向共享数据库，请自行覆盖 FAKES_DATABASE_URL。启动链路：等待 db/redis 健康 -> alembic upgrade head -> uvicorn 启动。就绪判定：

    curl "$FAKES_BASE_URL/healthz"

返回 200 且 status=ok 即就绪。compose 网络内 FAKES_BASE_URL 取 http://fakes:8080；从宿主机访问使用映射端口 18280。清空 outbox：

    curl -X POST "$FAKES_BASE_URL/__fake/reset"

冒烟脚本（compose 网络内执行，逐项打印 PASS/FAIL）：

    docker compose --profile smoke run --rm smoke

## 3. 不用 Docker 的本地启动

    python -m venv .venv
    .venv/bin/pip install -r requirements-dev.txt
    export FAKES_DATABASE_URL=postgresql+psycopg://<user>:<password>@<host>:<port>/<db>
    export FAKES_REDIS_URL=redis://<host>:<port>/0
    export ESIGN_CALLBACK_URL=http://<sut-host>:<sut-port>/callbacks/esign
    export ESIGN_CALLBACK_SECRET=<shared-secret>
    alembic upgrade head
    uvicorn e2e.fakes.app:app --host 0.0.0.0 --port 8080

Windows 下把 .venv/bin/pip 换成 .venv\Scripts\pip.exe，export 换成 $env:NAME="value"。

## 4. 环境变量

服务自身：

| 变量 | 必填 | 说明 |
| --- | --- | --- |
| FAKES_DATABASE_URL | 是 | PostgreSQL 16 连接串（SQLAlchemy 格式），迁移与运行共用 |
| FAKES_DB_SCHEMA | 否 | 独立 schema；测试用 fakes_ci 隔离，避免污染业务库 |
| FAKES_REDIS_URL | 是 | Redis 连接串，例如 redis://<host>:<port>/0 |
| FAKES_REDIS_PREFIX | 否 | 键前缀，默认 fakes；reset 只删本前缀下的键 |
| FAKES_WECOM_CORP_ID | 否 | 企业微信 corpid；配置后 gettoken 强校验 |
| FAKES_WECOM_CORP_SECRET | 否 | 企业微信 corpsecret；配置后 gettoken 强校验 |
| FAKES_SMS_TOKEN | 否 | 短信 Bearer 令牌；配置后发送接口校验 Authorization |
| FAKES_VISITOR_TTL_SECONDS | 否 | 访客码默认有效期（秒），默认 3600 |
| FAKES_REQUEST_LOG_LIMIT | 否 | 入站请求日志保留上限，默认 200 |
| ESIGN_CALLBACK_URL | 是 | 签署回调投递地址，由被测系统提供 |
| ESIGN_CALLBACK_SECRET | 是 | 回调 HMAC-SHA256 密钥，与业务系统共享 |
| ESIGN_SIGNATURE_TOLERANCE | 否 | 签名时间戳容忍窗口（秒），默认 300 |

被测系统需要设置的变量（只改这些即可切到桩，业务代码不改）：

| 变量 | 指向 |
| --- | --- |
| WECOM_API_BASE | 本桩地址，替换 qyapi.weixin.qq.com |
| SMS_API_BASE | 本桩地址，替换短信服务商域名 |
| ESIGN_API_BASE | 本桩地址，替换电子签服务域名 |
| VISITOR_API_BASE | 本桩地址，替换门禁服务域名 |
| ESIGN_CALLBACK_SECRET | 与本桩一致的回调验签密钥 |

## 5. 四类桩接口

### 5.1 企业微信应用消息

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | /cgi-bin/gettoken | 返回 access_token，写入 Redis 并设 7200 秒 TTL |
| POST | /cgi-bin/message/send | 记录 touser、msgtype、agentid、文本或卡片内容、按钮链接 |
| GET | /cgi-bin/messages | 按 touser 回看已记录消息（联调便利接口） |

    curl -X POST "$FAKES_BASE_URL/cgi-bin/message/send?access_token=<token>" \
      -H "Content-Type: application/json" \
      -H "Idempotency-Key: visit-1001-notify" \
      -d '{"touser":"zhangsan","msgtype":"text","agentid":1000012,"text":{"content":"访客张三已到访 A 座前台"}}'

返回 {"errcode":0,"errmsg":"ok","msgid":"wcmsg_..."}；凭据非法返回 errcode 40014，msgtype 不支持返回 40006。template_card 消息会把 jump_list 与 card_action 展平成 outbox 的 buttons 数组，卡片标题写入 subject。

### 5.2 短信（不真实发送）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | /sms/v1/send | 记录 mobile、template_id、variables 与渲染后文本，返回 biz_id |
| GET | /sms/v1/templates | 预置模板清单（SMS_VISIT_PASS、SMS_SIGN_REMINDER） |

    curl -X POST "$FAKES_BASE_URL/sms/v1/send" \
      -H "Authorization: Bearer <token>" -H "Content-Type: application/json" \
      -d '{"mobile":"13800000000","template_id":"SMS_VISIT_PASS","variables":{"code":"K7QP-3M9X","expires_at":"2026-12-08 21:30"}}'

校验：Bearer 令牌不符返回 401 UNAUTHORIZED；手机号不匹配 11 位返回 400 INVALID_MOBILE；渲染结果保留在 outbox 的 body.rendered，模板变量原样保留在 body.variables。

### 5.3 电子签（含 HMAC-SHA256 签名回调）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | /esign/v1/flows | 创建流程，返回 flow_id 与每位签署人的签署链接 |
| GET | /esign/v1/flows/{flow_id} | 查询流程状态 |
| GET | /__fake/esign/{flow_id}/sign | 模拟签署页（不做真实渲染） |
| POST | /__fake/esign/{flow_id}/complete | 触发签署完成并投递回调；?replay=true 可重投同一事件 |
| POST | /__fake/esign/{flow_id}/reject | 触发拒签并投递拒绝回调 |

回调头：X-Fake-Signature: t=<unix 秒>,v1=<hex hmac-sha256>，签名原文是 "t." + 原始请求体（canonical JSON，键排序、无空格），密钥取 ESIGN_CALLBACK_SECRET；同时带 X-Fake-Event-Id 与 X-Fake-Event-Type。接收端必须验签并按 event_id 去重，时间戳超出 ESIGN_SIGNATURE_TOLERANCE 即拒收。

### 5.4 门禁访客码

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | /visitor/v1/passes | 生成 4+4 位访客码，返回有效期与 qr_payload |
| POST | /visitor/v1/passes/{code}/redeem | 核销：首次 200，重复 409 PASS_ALREADY_REDEEMED，过期 410 PASS_EXPIRED，未知 404 PASS_NOT_FOUND |
| GET | /__fake/visitor/passes | 按 code / site_id / status 查询访客码 |

## 6. 查询、断言与控制接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | /healthz | 检查 PG 与 Redis，两者都通返回 200，否则 503 degraded |
| GET | /__fake/outbox?channel=&to=&since=&limit= | 已发送记录，channel 取 wecom/sms/esign_callback，to 为收件人 |
| GET | /__fake/requests?channel=&path=&limit= | 入站请求日志（被测系统是否真的调用了桩） |
| GET | /__fake/assert/outbox?channel=&to=&count= | 一键断言，返回 ok/matched/expected |
| POST | /__fake/reset | 清空 5 张表与 redis 前缀键 |
| GET | /__fake/state | 服务版本与回调配置就绪状态 |
| POST | /__fake/faults | 编排下一次响应（见第 7 节） |
| GET | /__fake/faults | 当前未消费的故障队列 |
| DELETE | /__fake/faults | 清空故障队列 |

## 7. 可编程响应、签名与幂等

- 成功：默认路径，直接返回各渠道正常响应并写 outbox。
- 错误码：POST /__fake/faults {"channel":"wecom","mode":"error","errcode":45009} 返回企业微信风格 errcode；mode=http_status 可指定 HTTP 状态码。
- 超时：mode=timeout + delay_ms 先挂起再返回 504，用于验证被测系统自己的超时与重试。
- 重复回调：mode=duplicate 让一次 complete 连投两次同 event_id 的回调，用于验证接收端幂等。
- 幂等：发送接口支持 Idempotency-Key 头，重复请求返回首次响应并带 X-Fake-Idempotent-Replay: true，outbox 不新增。电子签重复 complete 返回 409 FLOW_ALREADY_CLOSED，只有显式 ?replay=true 才会重投同一事件。
- 签名：所有回调都带 HMAC-SHA256 头；篡改请求体、错密钥、过期时间戳三种失败都能被接收端区分。

## 8. 测试

测试跑真实 PostgreSQL 16 + 真实 Redis，不依赖 SQLite 或 fakeredis：

    export FAKES_DATABASE_URL=postgresql+psycopg://<user>:<password>@<host>:<port>/<db>
    export FAKES_REDIS_URL=redis://<host>:<port>/0
    python -m pytest -v

- 会话级 fixture 先 DROP/CREATE 独立 schema 再执行 alembic upgrade head，用例之间调用 /__fake/reset 归零
- 回调走进程内 ASGI 传输（httpx.ASGITransport），生产与 compose 场景走真实 HTTP
- sut_app.py 是参考接收端：验签失败返回 401，重复 event_id 返回 duplicate=true

覆盖：AC1 企业微信记录（文本/卡片/按钮/非法令牌/幂等）、AC2 签名回调（通过/篡改/过期/重投）、AC3 健康检查与 reset、AC4 README 契约、短信、访客码、故障编排、请求日志与断言接口。

## 9. 从零复现（对应验收标准）

| AC | 命令 | 期望 |
| --- | --- | --- |
| AC1 | python -m pytest tests/test_ac1_wecom.py -v | 4 passed；outbox 仅 1 条且收件人、正文、msgid 齐全 |
| AC2 | python -m pytest tests/test_ac2_esign.py -v | 5 passed；正确签名 200，篡改签名 401 |
| AC3 | docker compose up -d --build 后 curl /healthz；再 POST /__fake/reset | healthz 200；reset 后 outbox count=0 |
| AC4 | python -m pytest tests/test_readme_ac4.py -v | 4 passed；README 覆盖四类桩与全部环境变量 |

## 10. 对接点与已知限制

- 开票：不在本桩范围，复用回款与开票（S4-FIN）模块的 mock 实现；本桩不实现发票接口。
- 电子签署页只是占位路由，不渲染合同，也不做 CA/时间戳；真实签署能力由外部电子签服务提供。
- 访问令牌只做存在性校验（Redis 键比对），不模拟企业微信的 IP 白名单与频率限制。
- 故障编排是进程级共享队列（按渠道 FIFO），并发用例需要各自 channel 或先清空队列。
- 短信与访客码的号码、姓名全部虚构，桩不发起任何外呼。
