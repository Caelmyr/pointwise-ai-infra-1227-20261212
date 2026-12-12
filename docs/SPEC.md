# 接口与数据契约

所有输入为JSON对象。数值以Python binary64解释；有限数范围内计算，不承诺任意精度优化器。梯度维度1至256，正有限权重，正整数修订号。窗口名和样本名保持字符串身份。掩码为false时不读取梯度和权重，不参与分母。窗口成员集合非空，训练顺序取显式sequence，序号可不连续但不可重复。

## 写动作

| action | 字段 | 结果 |
|---|---|---|
| init | parameters, config | 初始参数、零动量，config含learning_rate/momentum/clip_norm |
| define | window: name/sequence/members/dimension | 不可变逻辑窗口 |
| ingest | records: 样本数组 | inserted/duplicates |
| transport | batches: sender/serial/records/digest | 运输批去重与逻辑样本接入 |
| reduce | window | gradient/mass/count/evidence |
| apply | window | applied/receipt |
| reconcile | window | 采用策略、受影响窗口、实际采用与未采用的修订证据（见下） |

可选expected_revision对整个写事务做CAS。失败不修改状态、不增加提交记录。
相同(window,sample,revision)内容必须一致，较旧修订可迟到。选择各逻辑样本最高修订；有效样本必须覆盖窗口计划，禁止有效的计划外样本。运输批身份为(sender,serial)，重复身份必须具有相同载荷摘要。

归约对有效逻辑样本按其实际权重计算加权平均，不能平均运输微批的均值。所有坐标联合做全局范数裁剪，然后 v = momentum*v + clipped_gradient，p = p - learning_rate*v。每个完整窗口对应一个训练步。末尾非满运输批不构成缩小分母的理由。没有有效质量的窗口不能消费。

receipt保存window/evidence/aggregate/before/after/diagnostics/token/trajectory。令牌绑定发布时完整状态。未修订时重复apply返回同一receipt和applied=false。消费顺序必须是计划前缀。

## 读动作

status返回当前优化器、消费头和已归约窗口。read需要token，返回active receipt或retired及替代信息；unknown拒绝。inspect需要window，可给sample查看修订历史。export输出带摘要检查点；history返回提交轨迹。diagnostics验证数值轨迹、证据漂移与待解决义务。preview加requests数组，只在副本中运行，不提交。

## 合法边界

已消费窗口允许收到更高修订。接入成功只表示存档，不代表新证据已进入训练轨迹。
本中继实现唯一策略 **retain_trajectory_with_evidence_debt（保留已发布轨迹+证据债务）**：

- 未消费窗口的 `reconcile` 只刷新待消费归约，下次 `apply` 消费最新证据，不产生债务。
- 已消费窗口的 `reconcile` 永不改变已发布训练步：参数、动量、令牌发布结果保持原样，
  旧令牌 `read` 仍为 `active` 并指向原始结果；更高修订被明确登记为该窗口的证据债务。
- 裁决结果同时给出 `adopted`（实际采用证据指纹/逐样本修订/令牌/步号）与
  `latest_received`（最新接收证据及重算归约）；二者不一致时 `unadopted_debt` 非空。
- 对同一已裁决证据重复 `reconcile` 是幂等的：不增加训练步、轨迹、债务或裁决事件，
  只重述既有裁决；再次收到更高合法修订时，同一窗口的债务就地更新为仍未采用的新证据。
- 重复 `apply` 已消费窗口只返回原回执且 `applied=false`，绝不产生第二个训练步；
  未经裁决的证据漂移仍在交付层事务性拒绝（"reconciliation required"）。
- 每次裁决与参数/令牌/债务在同一个SQLite WAL事务提交；裁决前若参数链校验失败，
  整个动作回滚，不留下半套令牌、债务或参数。进程重启后承诺保持。
- 新窗口从裁决后的参数与动量继续；保留策略下轨迹未被改动，因此动量天然延续。

`status` 返回 `adjudications`、`evidence_debts`、`adjudication_events`；
`diagnostics` 的 `delivery.evidence_accounts` 逐窗口区分最新接收证据、实际采用证据和
已声明债务，保证参数来源与证据声称始终一致。
未来若改用重放策略，需要退役旧后缀令牌并在 `retired` 中登记替代关系；当前不实现该策略。
