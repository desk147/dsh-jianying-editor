# 请求 JSON 格式

`build --request <file>` 读取的 JSON。路径尽量使用绝对路径；支持正斜杠或反斜杠。

```json
{
  "draftName": "My_Edit_20261219",
  "draftRoot": "D:/jianying/JianyingPro Drafts",
  "referenceVideo": "D:/reference/look.mp4",
  "clips": [
    { "path": "D:/clips/a.mp4", "in": 0, "out": 5.0, "label": "开场" },
    { "path": "D:/clips/b.mp4", "in": "00:00:02.000", "out": "00:00:08.500" }
  ],
  "subtitles": "D:/clips/subtitles.srt",
  "color": { "enabled": true, "strength": 0.8 },
  "width": 1920,
  "height": 1080,
  "fps": 30
}
```

## 字段

| 字段 | 必填 | 说明 |
|---|---|---|
| `draftName` | 否 | 新草稿名称/文件夹名。默认自动生成 `JY_Edit_<日期时间>`。非法字符会被替换；同名草稿会被拒绝，不会覆盖。建议用户明确给出。 |
| `draftRoot` | 否 | 剪映 5.9 草稿根目录。省略时自动检测，本机优先 `D:\jianying\JianyingPro Drafts`。可被 CLI `--draft-root` 覆盖。 |
| `referenceVideo` | 启用调色时必填 | 参考视频路径。只分析视频，不使用其音轨。 |
| `clips` | 是 | 非空数组；按数组顺序放入时间线。 |
| `clips[].path` | 是 | 目标视频路径。 |
| `clips[].in` | 否 | 入点，默认 0；单位秒，也可写 `HH:MM:SS.mmm`。 |
| `clips[].out` | 否 | 出点（不含），默认整段时长。必须大于入点且不超过素材时长。 |
| `clips[].label` | 否 | 仅用于报告，方便识别。 |
| `subtitles` | 否 | 现有 SRT 路径，从时间线 0 秒导入到名为 `subtitle` 的文本轨。不自动生成或识别字幕。 |
| `color.enabled` | 否 | 布尔。省略时：有 `referenceVideo` 就为 true，否则 false。 |
| `color.strength` | 否 | 0–1，默认 0.8；越大越接近参考统计特征，也更容易让高饱和画面过曝/偏色。 |
| `width` / `height` | 否 | 草稿画布。默认取第一段素材尺寸。 |
| `fps` | 否 | 草稿帧率。默认取第一段素材帧率（四舍五入）。 |

`jobDir` 由命令行 `--job-dir` 指定；请求的 `jobDir` 只在没有传 `--job-dir` 时作为后备。

## CLI

```powershell
& "<skillBase>\scripts\jy.cmd" doctor [--draft-root <dir>]
& "<skillBase>\scripts\jy.cmd" probe <video> [<video> ...]
& "<skillBase>\scripts\jy.cmd" build --request <json> --job-dir <dir> [--draft-root <dir>]
```

- `doctor`：只读检查 Python 依赖、ffmpeg、旧版 5.9 和草稿目录。
- `probe`：只读返回素材时长、尺寸、帧率、旋转和音轨信息。
- `build`：分析参考视频、给每段生成 LUT、烘焙调色后的 MP4、生成新草稿。会在 `jobDir` 写入中间文件，在草稿根目录新建草稿文件夹。

## 输出

成功时返回 JSON（也写到 `jobDir/manifest.json`）：

- `draftPath`：新草稿目录；优先用它在旧版剪映里定位。
- `jobDir`：中间文件目录；`graded/` 被草稿引用，导出前不要删除。
- `clips[]`：每段时间、LUT、目标/生成后统计。
- `beforeMeanGapLab` / `afterMeanGapLab`：各段与参考帧平均 Lab 的平均绝对差，数值越小通常越接近；仅作辅助，不代表视觉审美。
- `verification`：脚本能确认的检查项；`jianyingOpened` 始终为 false，最终打开/导出需要用户确认。

失败时返回 `{"ok": false, "error": "..."}`，退出码非 0。
