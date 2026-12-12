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
| reconcile | window | 当前不支持 |

可选expected_revision对整个写事务做CAS。失败不修改状态、不增加提交记录。
相同(window,sample,revision)内容必须一致，较旧修订可迟到。选择各逻辑样本最高修订；有效样本必须覆盖窗口计划，禁止有效的计划外样本。运输批身份为(sender,serial)，重复身份必须具有相同载荷摘要。

归约对有效逻辑样本按其实际权重计算加权平均，不能平均运输微批的均值。所有坐标联合做全局范数裁剪，然后 v = momentum*v + clipped_gradient，p = p - learning_rate*v。每个完整窗口对应一个训练步。末尾非满运输批不构成缩小分母的理由。没有有效质量的窗口不能消费。

receipt保存window/evidence/aggregate/before/after/diagnostics/token/trajectory。令牌绑定发布时完整状态。未修订时重复apply返回同一receipt和applied=false。消费顺序必须是计划前缀。

## 读动作

status返回当前优化器、消费头和已归约窗口。read需要token，返回active receipt或retired及替代信息；unknown拒绝。inspect需要window，可给sample查看修订历史。export输出带摘要检查点；history返回提交轨迹。diagnostics验证数值轨迹、证据漂移与待解决义务。preview加requests数组，只在副本中运行，不提交。

## 合法边界

已消费窗口允许收到更高修订。接入成功只表示存档，不代表新证据已进入训练轨迹。
当前产品保留已发布轨迹，并在diagnostics报告drift；重新reduce后再次apply会拒绝证据不一致。
未来reconcile需明确给出修订采用范围与令牌后果，不能悄悄把新证据标记成旧参数的来源。
