# PlantMatch 采样数据协议

**协议版本** `1.0` · **文档状态** 初稿，待 A（硬件）与 B（软件）共同确认 · **日期** 2026-11-30  
**项目路径** `common/data_schema.md`

## 1. 一条记录代表什么

一条记录对应一台设备在一个地点的一次采样。Nano 读取传感器，ESP8266 将同轮读数组成一条 JSON；B 的模拟设备使用相同格式。A 的测试接收器与 B 的 Flask 服务按同一套规则验收。正式采样周期为 60 秒，演示可设为 3 秒，运行时采用的周期记入配置或采集日志。

每次向 `POST /api/v1/readings` 发送一个 JSON 对象，请求头为 `Content-Type: application/json`。主机地址和端口可配置。下文的质量判定、错误示例及 CSV 空值写法是供双方试用的初版约定。

## 2. 上传字段

下表每个键均须出现。“可空”表示可以发送 JSON 字面值 `null`。数值使用有限的 JSON 数字，布尔值使用 `true` 或 `false`。接收器遇到漏键或错误类型时返回 400。

| 字段 | JSON 类型 | 可空 | 含义与约束 |
|---|---|---|---|
| `schema_version` | string | 否 | 固定为字符串 `"1.0"`。 |
| `source` | string | 否 | `real` 为实测，`mock` 为模拟。按来源分别查询、汇总。 |
| `device_id` | string | 否 | 非空设备编号，如 `node_01`，设备搬动后仍沿用。 |
| `location_id` | string | 否 | 非空采集地点编号，如 `balcony_01`。移动后，新记录使用新地点。 |
| `run_id` | string | 否 | 非空运行编号，同一设备在同一来源下每次重新启动采样都使用新值。 |
| `sequence_id` | integer | 否 | 本次运行内的非负采样序号。建议从 0 开始，每采一次加 1，重发沿用原值。 |
| `captured_at` | string | 是 | 可信采集时间，采用带时区的 ISO 8601，例如 `2026-11-30T02:15:00Z`。时间来源见第 4 节。 |
| `temperature_c` | number | 是 | AHT10 空气温度，单位 °C。实物量程待核对。 |
| `humidity_pct` | number | 是 | AHT10 空气相对湿度，单位 % RH，范围 0–100，含端点。 |
| `light_lux` | number | 是 | BH1750 光照，单位 lux，范围 ≥ 0。实测为 0 时保留 0。 |
| `soil_raw` | integer | 是 | C15 土壤模块的非负 ADC 原始读数。上限按实际采样板与 ADC 配置确认。 |
| `soil_relative_pct` | number | 是 | 根据同类土壤干、湿参考值换算的相对指标，范围 0–100，含端点。校准完成前可只传 `soil_raw`，本字段填 `null`。 |
| `lamp_status` | boolean | 是 | 已知补光灯开为 `true`，关为 `false`，未知或未安装为 `null`。 |
| `quality_flag` | string | 否 | 取 `ok`、`partial`、`invalid`，判定见下节。 |

## 3. 缺测与数据质量

初稿按五个读数字段判定质量，即温度、空气湿度、光照、土壤原始值和土壤相对湿度。发送端将读取失败的值填为 `null`，接收端核对标记与内容。灯状态未知及采集时间未知均不影响读数质量。

| 条件 | 发送端标记 | 接收与使用 |
|---|---|---|
| 五项均有效 | `ok` | 保存，供分析。 |
| 一至四项有效 | `partial` | 保存。仅使用对应的有效字段计算特征，注明缺测。 |
| 五项均为 `null` | `invalid` | 建议保存为一次采样失败，供排查。计算有效采样数和推荐时排除。 |
| 请求漏键、类型错误、值越界或标记与内容冲突 | — | 返回 400，指出原因，不写入。 |

例如，读到 0 lux 是一次有效测量。传感器没有响应时填 `light_lux: null`。若请求传入 −5 lux，接收器返回 400，便于发现发送端错误。

## 4. 时间、身份与重发

- **采样与接收分开记录。** 第一版若未验证设备校时，实测记录发 `captured_at: null`。接收器在首次接收并保存时生成 UTC 时间 `received_at`。图表可用它作横轴，标注“接收时间”。模拟历史数据可填入场景内的采样时间。
- **校时后的记录。** 若已验证设备时钟，可在采集时填写 `captured_at`。若由 ESP8266 收到 Nano 新鲜读数后立即打时间戳，在采集日志注明“网关时间，近似采集时间”。延迟送达网关且原时间未知的记录保留 `null`。
- **唯一键。** 接收器用 `(source, device_id, run_id, sequence_id)` 识别一次采样，确保并发或重复请求只保存一行。首次写入生成 `record_id`。相同记录重发时返回原 ID，并保留首次 `received_at`。
- **重试与重启。** 超时或收到 5xx 时，可重发原始 JSON。新采样使用新序号。设备重启且序号重新开始时须换 `run_id`。若实现断网缓存，补传保留原键、地点和时间。断网期间未保存的记录按缺口统计。

## 5. 请求与响应示例

**正常请求（模拟设备）**

```json
{
  "schema_version": "1.0", "source": "mock",
  "device_id": "node_01", "location_id": "balcony_01",
  "run_id": "boot_001", "sequence_id": 42,
  "captured_at": "2026-11-30T02:15:00Z",
  "temperature_c": 25.4, "humidity_pct": 62.0, "light_lux": 420.0,
  "soil_raw": 580, "soil_relative_pct": 49.1,
  "lamp_status": null, "quality_flag": "ok"
}
```

**缺测请求（模拟未校时、光照读取失败、土壤尚未校准）**

```json
{
  "schema_version": "1.0", "source": "mock",
  "device_id": "node_01", "location_id": "balcony_01",
  "run_id": "boot_001", "sequence_id": 43, "captured_at": null,
  "temperature_c": 25.4, "humidity_pct": 62.0, "light_lux": null,
  "soil_raw": 580, "soil_relative_pct": null,
  "lamp_status": null, "quality_flag": "partial"
}
```

| 情形 | HTTP | 示例响应 JSON |
|---|---|---|
| 首次保存（含符合规则的缺测记录） | 201 | `{"status":"created","record_id":101}` |
| 重发相同记录 | 200 | `{"status":"duplicate","record_id":101}` |
| 读数越界 | 400 | `{"status":"error","error":"light_lux must be non-negative"}` |
| 唯一键相同但内容不同（初稿约定保留原记录） | 400 | `{"status":"error","error":"record key reused with different data"}` |
| 服务端写入失败 | 5xx | `{"status":"error","error":"storage unavailable"}` |

## 6. 历史 CSV 交接与验收

A 的接收器导出 UTF-8 CSV，表头采用第 2 节的全部字段名，另加 `received_at`。空单元格表示 JSON 的 `null`，灯状态写为 `true`、`false` 或空单元格。B 导入时恢复对应类型，保留原始时间和来源，使用同一唯一键去重。A 与 B 的数据库可各自产生本地 `record_id`。

| 联调输入 | 双方应观察到的结果 |
|---|---|
| 依次发送上面两个请求，再重发第一个 | 201、201、200。共两条记录，第二条光照显示缺测。 |
| 将首例换成新序号并把光照改为 −5 | 400，记录数不变。 |
| 重启设备，以新的运行编号发送已用过的序号 | 201，保存为新采样。 |
| 以相同设备、运行编号、序号各发送一条 real 和 mock | 两条记录可分别查到，实测统计仅计 real。测试在独立测试库进行。 |
| 重连并上传新样本，再导入含已接收样本的 CSV | 新样本可见，重复行不增加。对断网期间的数据按实际缓存和补传结果统计。 |

## 7. 冻结 v1.0 前确认

| 负责人 | 需要确认 | 当前草案的处理 |
|---|---|---|
| A | 实际设备是否能校时，时间戳在哪一步生成 | 设备时间未经验证时填 `null`。 |
| A | 重启时如何产生唯一 `run_id`，断网是否缓存 | 先验证连续两次启动的运行编号不同，另记录补传测试结果。 |
| A + B | C15 的 ADC 配置、校准公式和参考值 | 保留原始值，双方引用同一版本校准文件。 |
| A + B | 是否采用第 3 节质量判定及同键异值返回 400 | 两端使用相同样例核对保存条数、质量标记和响应。 |

双方确认后，在 `common/sample_payload.json` 和 `common/test_cases.csv` 中同步样例与预期结果。后续协议变更同步更新版本和测试。
