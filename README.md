# 剪映简单剪辑（DSH skill）

一个 DeepSeek Harness（DSH）本地 skill：把素材变成可在旧版剪映专业版 **5.9** 中继续编辑的新草稿，支持简单裁剪/排序、可选 SRT 字幕，以及按参考视频做全局参考调色。

> 当前版本：`0.1.0` 原型。推荐环境：Windows + 旧版剪映专业版 5.9 + DSH。
> 不依赖新版剪映 MCP、剪映 AI 色彩克隆或云端 API；所有分析在本机完成。
> 仓库：<https://github.com/desk147/dsh-jianying-editor>

**English summary:** A local DeepSeek Harness skill that generates editable Jianying Pro 5.9 drafts from source clips. It supports trims, ordering, optional SRT subtitles, and reference-video color matching via global CIELAB statistics baked into intermediate clips. It is a Windows-first v0.1 prototype; it does not use Jianying's AI color clone/MCP and does not auto-export.

## 项目描述

剪映专业版的草稿可以通过本地文件生成，而不一定需要操作界面或调用官方 MCP。这个 skill 就是围绕这条路线做的：

- 输入：多个目标视频（可指定入点/出点）、一个参考视频、可选的 SRT 字幕、草稿名称；
- 处理：抽帧分析参考视频与每段素材的 CIELAB 均值/标准差，为每段生成 3D LUT 并烘焙调色后的中间视频，再生成新的剪映草稿；
- 输出：一个剪映 5.9 可打开、可继续编辑的草稿，加上调色前后的统计指标、LUT 和中间文件；
- 交给用户在剪映里完成最终检查、微调和导出。

它更像一个“本地剪辑流水线生成器”，而不是剪映 AI 助手的替代品。

## 功能

- 多段素材按指定顺序拼接
- 每段素材设置入点/出点
- 可选导入已有 SRT 字幕（不做语音识别或自动字幕）
- 参考视频全局统计调色：每段独立生成 LUT，并烘焙到中间视频
- 不修改原素材、不覆盖已有草稿；同名草稿会被拒绝
- 输出 JSON 报告和 `manifest.json`，包含每段调色前后与参考的 Lab 均值差

## 工作流程

```text
素材 + 参考视频 + 请求 JSON
         │
         ├─ 旧版剪映 5.9 草稿库 / Python 运行环境检查（doctor）
         ├─ 参考视频抽帧 → LAB 统计
         ├─ 目标片段抽帧 → LAB 统计 → 每段 3D LUT
         ├─ ffmpeg 烘焙调色 → jobDir/graded/*.mp4
         └─ pyJianYingDraft 生成新草稿 → 旧版剪映打开、检查、导出
```

## 环境要求

- Windows（v0.1 在 Windows 11 + DSH Desktop 环境验证）
- 旧版剪映专业版 **5.9.0**（新版的草稿格式/注册机制不同）
- Python 3.12 64 位（其他版本未充分验证）
- 依赖见 [requirements.txt](requirements.txt)：

  - `pyJianYingDraft==0.3.1`
  - `pymediainfo==8.0.0`
  - `numpy==2.5.5`
  - `Pillow==13.0.0`
  - `imageio-ffmpeg==0.8.2`

## 安装

### 1. 准备运行时

`scripts\jy.cmd` 会按以下顺序寻找 Python 运行环境：

1. 环境变量 `JY_SKILL_PYTHON` 指向的 Python 可执行文件；
2. 包内 `runtime\venv\Scripts\python.exe`；
3. 包目录同级的 `..\runtime\venv\Scripts\python.exe`。

推荐在仓库根目录创建自包含运行时：

```powershell
cd <仓库目录>
python -m venv runtime\venv
runtime\venv\Scripts\python.exe -m pip install -r requirements.txt
```

如果 `python` 不在 PATH 中，可以改用具体 Python 解释器，或设置：

```powershell
$env:JY_SKILL_PYTHON = 'D:\path\to\python.exe'
```

开发机上现有运行时位于 `D:\deepseek\jianying-skill\runtime\venv`（包目录的同级目录），脚本会自动回退到那里。

### 2. 安装到 DSH

本仓库是一个本地 DSH Host bundle（`package.json` 中声明了 `dsh.bundle.patch`）。在 DSH 的插件管理中使用本地目录/bundle 安装入口选择仓库目录，安装后会注册技能 `jianying-editor`，并在插件列表中显示“剪映简单剪辑”。如果你的 DSH CLI 可用，也可以用本地插件安装命令添加该目录。

旧版剪映草稿目录默认会自动检测；本机当前使用的目录是 `D:\jianying\JianyingPro Drafts`，也可以在请求里用 `draftRoot` 覆盖。

## 使用

安装后，在 DSH 里直接提出剪辑需求，例如：

> 用剪映 5.9 把 `D:\素材\A.mp4`、`D:\素材\B.mp4` 按顺序拼接，参考 `D:\参考\look.mp4` 的色调，草稿名叫“社团招新”。

技能会先确认缺失的输入，然后生成草稿。通常需要：

- 目标素材路径；如要裁剪，可给每段入点/出点；
- 参考视频路径；
- 草稿名；
- 可选 SRT 字幕。

技能内部会生成请求 JSON，调用 `jy.cmd build`。完整请求字段见 [skills/jianying-editor/references/request-format.md](skills/jianying-editor/references/request-format.md)。

生成完成后：

1. 打开旧版剪映 5.9，刷新草稿列表（进入并返回一个草稿，或重启剪映）；
2. 打开新草稿。第一次打开时剪映会自动补全元数据并注册，首次自动保存是正常的；
3. 在剪映里检查画面、音频和总体节奏，手动微调并导出。

`jobDir` 中的 `graded/` 是草稿实际引用的中间素材，**导出确认前不要删除该目录**。

## 验证状态

- 已确认旧版剪映 5.9.0 能识别当前库生成的草稿；第一次打开时自动保存/补全元数据符合预期。
- 已在合成素材上跑通裁剪/排序、SRT 导入、参考帧统计、LUT 生成、ffmpeg 烘焙和草稿创建。
- 已用真实素材生成过测试草稿并产出 Lab 指标；最终视觉效果、音频表现和导出结果仍需人工验收。
- 尚未完成：多版本/多机器安装矩阵、长时间素材/旋转/可变帧率/HDR 测试、插件页在浏览器中的实际显示检查。

## 已知缺点

- **调色是全局近似**：只做每段素材与参考视频的 CIELAB 均值/标准差迁移；高饱和画面可能在色域转换时被裁切，结果会小于目标强度。它不是剪映 AI 色彩克隆，不按镜头、肤色或局部区域分别处理。
- **调色不可原生编辑**：调色烘焙到 `graded/` 中间视频，无法在剪映的调色面板里单独改参数；想改强度要重跑，并使用新的草稿名。
- **只针对旧版 5.9**：6.0+ 的 `draft_info.json`、加密和注册机制不同，官方 8.9 不能走这条流程。
- **剪辑功能较浅**：不支持转场、特效、关键帧、BGM/音效轨、自动字幕、自动挑镜头和自动导出。
- **安装门槛和平台限制**：Windows、需手动准备 Python 运行时；运行时位置、ffmpeg 和草稿根目录都依赖本机路径。
- **中间产物依赖**：草稿引用 `jobDir/graded/` 的绝对路径，中间目录被清理后草稿会缺素材。
- **验证范围有限**：真实素材上的调色观感、声音行为和其他机器的可移植性还没有充分实测。

更完整的优先级和改进路线见 [ROADMAP.md](ROADMAP.md)。

## 改进方向（摘要）

- **P0 使用门槛与验证**：一键运行时安装脚本、自动化测试、可复现测试素材、跨机器安装验证。
- **P1 调色与剪辑**：更稳的 LUT（色域压缩、肤色保护、按镜头匹配）、参考/原片/调色后对比预览、转场/BGM/关键帧、可选自动导出。
- **P2 兼容与工程化**：适配新版剪映草稿格式、自包含草稿媒体、CI、版本变更记录、可安装 bundle。
- **P3 产品体验**：DSH 内对比预览、交互式调色强度探索、风格预设、批量处理。

## 仓库结构

```text
.
├─ skills/jianying-editor/
│  ├─ SKILL.md                   技能指令
│  ├─ references/                请求格式与验证边界
│  └─ scripts/jy.py, jy.cmd      主脚本和启动器
├─ index.js                      注册 skill 的 DSH Host 插件入口
├─ package.json                  DSH bundle 清单
├─ locale/                       插件页面中英文标题/描述
├─ icon.svg                      原创图标
├─ README.md
├─ ROADMAP.md
└─ requirements.txt
```

## 第三方依赖与声明

- 草稿生成依赖 [pyJianYingDraft 0.3.1](https://github.com/GuanYixuan/pyJianYingDraft)，通过 PyPI 安装，未在本仓库内打包。
- 本项目与剪映 / CapCut 官方无关联，也不代表其认可。
- 图标为本项目原创 SVG。

## 许可证

本项目使用 [MIT License](LICENSE)。Copyright (c) 2026 desk147。
