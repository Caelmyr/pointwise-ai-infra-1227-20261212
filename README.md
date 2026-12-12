# GradRelay 梯度窗口训练中继

## 本机 Python 测试与 CLI 探测

Python 3.11 纯标准库，本地直接运行：

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 -m gradrelay demo
PYTHONPATH=src python3 -m gradrelay bench --size 1000
PYTHONPATH=src python3 -m gradrelay fuzz --rounds 20 --seed 17
PYTHONPATH=src python3 -m gradrelay --db relay.db action '{"action":"init"}'
PYTHONPATH=src python3 -m gradrelay --db relay.db serve --port 24241
```

所有写请求通过 `action` 或 `POST /api/action`。JSON 可写在文件中，以 `action @request.json` 读取。
`GET /healthz` 检查SQLite，`GET /routes` 列出路由，另有 `/api/status`、`/api/history`、`/api/export`。
CLI失败输出error并返回2；HTTP业务拒绝返回409。只读状态检查不会推进训练。

输入包含逻辑窗口、样本、修订、梯度、权重和有效掩码。运输批号不决定训练步边界。
先定义窗口，再接入数据、归约、消费；重复接入和重复消费不会重复更新参数。
数据库将样本、窗口、优化器参数/动量、训练步、发布令牌保存在同一事务中。
`demo`使用临时数据库，不会污染指定的数据库。

## 消费后修订的轨迹交接（retain 策略）

实现策略为 **保留已发布轨迹 + 明确证据债务（retain_trajectory_with_evidence_debt）**，
不提供策略开关，也不实现重放策略。业务代价：已消费窗口收到的更高合法修订不会改写参数，
轨迹继续使用原梯度，纠正数据作为可查询的证据债务保留；收益是训练步恰好一次、发布令牌
永不被悄悄改写。采用边界：未消费窗口的裁决只刷新待消费归约；已消费窗口的裁决保持训练步、
参数、动量和令牌不变并登记债务；同一证据重复裁决幂等，更高修订再次到达时债务就地更新。

主流程（CLI 形式，HTTP 用 `POST /api/action` 等价）：

```sh
PYTHONPATH=src python3 -m gradrelay --db /tmp/relay-case.db action '{"action":"init","parameters":[10],"learning_rate":1,"momentum":0.5,"clip_norm":100}'
# define w0=[a,b]/w1=[c]，ingest a=2,b=4,c=1（权重1、修订1），分别 reduce/apply
# 正常训练末态：参数 4.5、动量 2.5、step 2，保存两枚 receipt token
PYTHONPATH=src python3 -m gradrelay --db /tmp/relay-case.db action '{"action":"ingest","records":[{"window":"w0","sample":"b","revision":2,"gradient":[8],"weight":1}]}'
PYTHONPATH=src python3 -m gradrelay --db /tmp/relay-case.db action '{"action":"reduce","window":"w0"}'   # 均值 5
PYTHONPATH=src python3 -m gradrelay --db /tmp/relay-case.db action '{"action":"reconcile","window":"w0"}' # 保留轨迹并声明债务
```

裁决后重启进程：旧令牌 `read` 仍为 `active` 且指向原结果；`status` 的参数/动量不变，
`evidence_debts` 列出未采用修订；重复 `apply` 返回原回执 `applied=false`，重复 `reconcile`
不新增事件/债务/训练步。随后 define/ingest/reduce/apply 新窗口会从裁决后的动量继续
（例如 grad=0 时 v=0.5·2.5=1.25、p=4.5-1.25=3.25）。`diagnostics` 的
`delivery.evidence_accounts` 逐窗口对照最新接收证据、实际采用证据与债务。

## 可选 Docker Compose 部署

```sh
docker compose up --build
```

容器仅运行一个app，无第三方服务；数据保存在命名卷。离线测试只需Python和源码，不需要联网安装依赖。
