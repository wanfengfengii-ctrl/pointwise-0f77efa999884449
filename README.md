# 石湾社区电台播出与返听服务

编导登记节目素材并定稿。导播检查话筒与连线，经校听确认增益后逐拍公播。返听台把已接纳的公播拍交给主持席和连线席。场务根据冻结节目、实际公播和两席首执核对欠项，齐备后签存。

## 运行

需要 Python 3.11。项目目录中运行完整回归和工作日演示：

```console
python3 -B check_project.py
python3 -B -m tests.support
```

演示在临时目录内开两个独立 SQLite 库和两个环回 HTTP 服务，退出时清理。演示会短暂停止导播服务，在这期间由返听台领取，随后恢复导播并签存报告。请求或业务断言失败会以非零状态退出。

手动开台时在两个终端分别运行：

```console
python3 -B -m monitor.service --db monitor.sqlite3 --port 8766
python3 -B -m desk.service --db director.sqlite3 --monitor-db monitor.sqlite3 --monitor-url http://127.0.0.1:8766 --port 8765
```

首次开台载入 `samples/weeknight.json`。再次开台只补缺项。若示例素材号已经登记，保留实际登记的样值。已有冻结版和走线保持原值。两项普通席号为 `host`、`line`，默认登记导播来源为 `stonebay`。两个服务均绑定 `127.0.0.1`。

## 导播请求

所有请求和结果均为 JSON。路径中的编号须进行 URL 百分号编码。编号为非空字符串。拍号是正整数，样值和增益是带符号整数，布尔值不属于整数样值。

| 请求 | 正常输入和结果 |
| --- | --- |
| `POST /sources` | `{"source_id":"station-id","samples":[3,-2,0]}`。返回已登记记录。同号同内容沿用，同号异内容冲突。 |
| `GET /sources/{source_id}` | 查询实际登记的有序样例。 |
| `POST /programs` | `{"program_id":"night","source_ids":["station-id","guest-id"],"limit":10}`。所有素材存在后一次冻结，以节目号作为版号。返回 `revision`、`limit`、`beats`。 |
| `GET /programs/{revision}` | 查冻结上限、有序拍位和素材出处。 |
| `PUT /routes` | `{"port":"mic_a","person":"A","gain":2}`。端口和人员须已登记。返回新走线。 |
| `GET /routes` | 查当前走线。 |
| `POST /preview` | `{"revision":"night","beat":1,"inputs":{"mic_a":8,"line_b":-9}}`。返回 `sample`、该拍素材及参与路线的原值、人员、增益和贡献。 |
| `POST /frames` | 校听参数加 `show`，例如 `"show":"monday"`。合法首拍建场。返回冻结公播拍，含 `sample`、`receipt`、`inputs` 和当时的 `routes`。 |
| `GET /shows/{show}` | 查场次绑定的冻结版和下一拍。最后一拍完成后，下一拍指向本版末拍之后的位置。 |
| `GET /frames/{show}/{beat}` | 查询已冻结公播原件。 |
| `POST /transfers` | `{"show":"monday","beat":1}`。从冻结原件预送公播样值、来源和公播首执，返回返听台实收确认。 |
| `POST /reports` | `{"report_id":"monday-close","show":"monday"}`。齐备时固定节目、公播和两席首执。欠项返回 `unbroadcast` 和 `unclaimed`。 |
| `GET /reports/{report_id}` | 读签存原件。请求待办期间查不到报告。 |

有效端口贡献为原样值乘增益。已接线的零增益和零样值照样记录。未接线路的整数输入不参与混音。任一路缺失整数值、整个输入为空或没有有效路线均拒绝。所有贡献相加后一次削顶到 `[-limit, limit]`。增益为 2 和 1 时，输入 8 和 -9 得到 16 与 -9，上限为 10 时结果为 7。

公播只在指定版的下一拍首次提交。重试按冻结版和完整输入映射比较，键顺序不影响比较。之后改线只影响校听和新拍。收场按冻结拍序检查，未播拍列在欠播中，已播拍才逐席列欠领。一个席拍有多次领取时采用第一笔与真实公播匹配的首执。

## 返听请求

`PUT /monitor/frames/{show}/{beat}` 接收 `origin`、`sample` 与 `receipt`。公播首执包含 `receipt_id`、`show`、`revision`、`beat` 和 `source_id`。返听台核对已登记的来源及路径场拍，提交后回 `accepted` 及原拍号。同场同拍原件可以复投，异件返回冲突。正常预送可从导播 HTTP 接口发起，也可运行：

```console
python3 -B -m air.transfer --db director.sqlite3 --monitor-url http://127.0.0.1:8766 --show monday --beat 1
```

`POST /claims` 接收 `{"request_id":"monday-host-1","seat":"host","show":"monday","beat":1}`。接纳拍可离线领取。首次成功保存本地 `receipt_id`、`sequence`、请求、席号、样值和原公播出处。同号同参原样复领，同号异参返回冲突。待收返回 `202` 和 `status: pending`，可用原号续办。`GET /claims/{request_id}` 按原号查首执，无新增交付。

HTTP `400` 表示非法请求或无有效输入，`404` 表示未知资源，`409` 表示不可覆盖的业务冲突或错误拍序，`202` 表示待收或待办，`503` 表示依赖服务或库暂不可用。导播收到无法核对的实收确认时返回 `502`。异件预送冲突或失答后，可按冻结原拍重新发起预送。已经签存的报告和交付首执可按原号查回。

## 两拍增益试音

导播以刚播完的原拍为参考登记一次试音，指定一个已接通的端口及甲乙两档整数增益。返回冻结的 `revision`、`first_beat`、`last_beat` 和 `reference`；`reference` 含原拍首执及按该拍输入与走线算出的 `sample_a`、`sample_b`。

| 服务 | 请求 | 结果 |
| --- | --- | --- |
| 导播 | `POST /gain-trials` | 登记试音，返回冻结信息。同号同参复领，改参返回 `409`。 |
| 导播 | `POST /gain-trials/{id}/offer` | 下发到返听台并实收；返回 `accepted` 回执。 |
| 导播 | `POST /gain-trials/{id}/withdraw` | 撤成，返回 `{"kind":"withdraw","choice":"a"}`。 |
| 返听 | `POST /gain-trials/{id}/choose` | 按 `request_id` 与 `choice` 选定一档。 |
| 两端 | `GET /gain-trials/{id}` | 查冻结信息与本端 `decision`；导播端另有 `common_beats`。 |

撤试截止以下发为准：下发回执一经保存即不可撤成，返听台此后仍可选定一档，即使实收回执曾丢失。未下发时撤成即甲档，此后下发与选档都返回 `409`。未知试音号返回 `404`。待核返回 `202`。

窗内两拍以当拍相同的实际输入与走线分别计算两档，只替换指定端口的增益，未参与端口不增加贡献。限幅后同值照播，并在查单登记为 `common_beats`；异值且未核实时待核，返回 `202`，不写首执、不推进。核实后按定档补播未播拍，已播原件不变。窗外按普通走线播出。
