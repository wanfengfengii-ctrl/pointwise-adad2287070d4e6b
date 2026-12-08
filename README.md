# 社区舞蹈队灯牌领拍服务

教练用校样确认动作段的拍点，值班员按首表开场并办理现场换速。灯牌独立保存实亮原执，记录员用原执核对计划和实际，齐拍且换速结清后封课。教练可凭原册号复领当时的结果。

## 运行

项目使用 Python 3.11 标准库。两个 HTTP 服务使用独立 SQLite 文件，在项目目录运行以下命令。各启动命令可分别在两个终端运行。

```sh
python3 -B -m app.lamp.http --db lamp.sqlite3 --port 8761
python3 -B -m app.session.http --db desk.sqlite3 --port 8760 --lamp http://127.0.0.1:8761
```

完整回归和端到端复演分别运行以下命令。复演用临时目录启动两项服务并通过 HTTP 请求业务入口。回归从 `tests` 发现测试，运行各场景时使用真实的 HTTP 和独立 SQLite 库。

```sh
python3 -B check_project.py
python3 -B -m unittest discover
python3 -B -m app.demo
```

## HTTP 接口

所有请求和响应使用 JSON。成功响应为 200，业务错误以 `error` 字段给出稳定代码。表、场次、换速请求和封课号可以在服务重开后使用。标识符为非空字符串，放入路径时应对其进行 URL 编码。

| 服务 | 请求 | 输入和结果 |
| --- | --- | --- |
| 值班 | `POST /scores/preview` | 提交 `start` 和 `segments`。每段含 `name`、正整数 `gap` 和有序的 `beats` 拍号数组。返回 `table`，内含修订、起始刻度、稳定表引用及谱序拍点。坏谱返回 400。 |
| 值班 | `POST /sessions` | 提交 `session` 及校样返回的完整 `table`。返回已确认的 `initial` 首表。同场同参复领，异参返回 409。灯牌未能确认装载时可按原参数重试。 |
| 灯牌 | `POST /lamps/{session}/advance` | 提交整数 `target` 并领取 `lights` 新实亮。同刻重投为空，时钟倒退返回 409。 |
| 值班 | `POST /sessions/{session}/tempo` | 提交 `request` 和按拍号给定的 `ticks` 整数映射。必须覆盖首表的每个拍号。返回 `status`、`confirmed` 确认表和可取得的 `ruling` 裁决。同号异参返回 409，拍号错误返回 400。 |
| 值班 | `GET /sessions/{session}/tempo/{request}` | 按原号查询并在必要时向灯牌核回。未知请求返回 404。 |
| 值班 | `GET /sessions/{session}/review` | 领取谱序核对项 `beats`、现场实亮序 `lights`、分段核对 `segments` 和 `pending_requests`。未知场次返回 404。 |
| 值班 | `POST /sessions/{session}/close` | 提交 `seal` 封课号，返回 `receipt` 和 `book`。以该号作为全局册号，同场同号复领。欠拍、待核或封课号冲突时返回 409。已封场次可复领已登记的换速结果。 |
| 值班 | `GET /books/{id}` | 直接按册号领取冻结原件。未知册号返回 404。 |

灯牌还有用于值班交接和现场复演的内部接口。`PUT /lamps/{session}/initial` 装载首表，`GET /lamps/{session}/run` 读取同一事务内的时钟、执行表与实亮，`POST /lamps/{session}/tempo` 受理提案，`GET /lamps/{session}/tempo/{request}` 核回本地裁决。`POST /lamps/{session}/deliveries` 接收带有 `beat_id`、`tick`、`table_ref` 及可选 `delivery_id` 的现场投递。迟到旧表的投递返回 `stale`，同一个有效来源的实亮重投返回 `duplicate` 和原执。

## 计算和恢复

校样从 `start` 起按谱序逐拍加上所在段间距，跨段承接前一拍的末刻。例如起始刻度为 0，两段各两拍，间距依次为 10 和 6，结果是 10、20、26、32。相同谱面复用修订，不同起始刻度分别绑定首表引用。重复启动保留已登记的谱和运行记录。

推进灯牌时钟会依次处理旧时钟之后至目标时钟的到点拍。同刻的拍按谱序执行。每笔实亮带执行序、稳定亮牌号、实际刻度、该拍约定刻度和表出处。灯牌以生效时的本地时钟和实亮裁决换速。已亮拍保留原执，未亮新时刻全部严格晚于当前时钟时才确认。换速尚未生效或被拒绝时，旧表照常实亮。灯牌提交后若回包失联，值班台保持 `pending` 和上一确认表。恢复后可查到 `confirmed` 或 `rejected` 及原裁决，历史裁决仍可按原号领取。

核对偏差等于实际刻度减实亮原表的约定刻度。欠拍以 `missing` 标记，偏差为 `null`。分段偏差合计仅累计有原执的拍。即使全部实亮，待核的换速也会阻断封课。封课在单次值班库提交中保存原册和回执，历史读取直接返回首次封存的 JSON，重开服务或复用同一谱开设新场都可按旧号领取。
