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

当前支持完整窗口的正常训练及只读诊断。消费后的样本修订可存档和重新归约，但尚不支持裁决轨迹及交接已发布令牌，`reconcile`目前明确拒绝。详情见设计与接口文档。

## 可选 Docker Compose 部署

```sh
docker compose up --build
```

容器仅运行一个app，无第三方服务；数据保存在命名卷。离线测试只需Python和源码，不需要联网安装依赖。
