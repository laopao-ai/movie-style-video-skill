# 原片字幕决策单

由 AI 填写 prepare 生成的 director_plan.json，保留机器转写原件。下表只描述字段，不预设题材、字幕数量、文案和版式。

| 范围 | 字段 | 填写依据 |
| --- | --- | --- |
| 全片 | theme、visualDirection | 观众需要理解的变化，以及与本片内容匹配的视觉方向 |
| 原声 | audioReview、audioNote | 是否存在需要呈现的对白，如何核对，是否已有可读硬字幕 |
| 对白轨 dialogue | start、end、text | 按原声记录起止秒数和原话，按真实停顿分句 |
| 编辑轨 decisions 每个区间 | start、end、action、evidence、reason | 记录可见或可听线索，以及此时保留原画或加字的具体作用。action 取 hold、L2 或 L3 |
| 只在 L2 或 L3 增加 | text、kind、source、alternative | 上屏文字、内容类型、创作依据或事实出处，以及和留白或其他版本对比的结论 |
| 只在 L2 或 L3 增加 | anchor、style、motion | 对应原画中的具体位置、排版与材质、随动作或声音出现及退出的方式。静止也需说明理由 |
| 只在 L2 或 L3 必填，L1 可选 | x、y、size、font、ink | 文本中心距左、距上占画幅百分比，字号占短边百分比，字体名和 CSS 字色。百分比填数字，范围在 0 与 100 之间 |

- audioReview 保持 pending 直到听辨完成。verified 表示确认保留的对白。none 表示没有需转录的说话声。titles_only 用于只做标题或原有字幕已够用。未听清不能填 none。
- dialogue 按时间排列，单行最多 18 字符。保留否定、数字和专名。可用 weight 调整字重，范围 100 到 900。跨镜有明暗变化时先检查可读性，避免逐帧跳位。
- decisions 从 0 秒连续覆盖到原片结束。可以合并或拆分区间，起止时间包含入场和退出。hold 不填文字，保留并行的 L1。
- kind 为 creative、fact 或 quote。事实和原话需给出具体 source，逐项核实后添加 "verified":true。创意文字不能暗含未经核实的事实。
- 预演只处理基础位置、字色、字形和时间。按 anchor、style、motion 把定制内容落实到工程。复审保留有字与原画的对比、改动及实测结果。
