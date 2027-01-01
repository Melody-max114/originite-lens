# Originite Lens

**写给人：这个库是 AI 扒的，拿来做参考就好。脚本是 AI 跑的，只在作者自己电脑上试过——分辨率、模拟器之类的条件一变，都可能出问题。**

《明日方舟》源石台账只读巡检（工作稿，2027-01-02）。

思路：**只读**地看「乐章收录」里每个合集的关卡地图 + 关卡面板的星数，
算出这个账号还能拿多少源石，并留下一张张截图 / OCR 作为证据。
不作战、不领奖、不兑换。

> ⚠️ 本仓库只包含脚本，没有任何账号数据。
> 自己跑脚本会在本地生成 `shots/`、`maps/`、`*summary*.md` 等含账号/进度信息的文件——
> 这些已写进 `.gitignore`，请勿提交/上传。

## 功能

- **合集列表找未满合集**：`scroll_find.py` 在「乐章收录」列表里滚着 OCR 找标题。
- **逐关地图扫描**：`map_ocr.py` / `autoscan.py scan-map`
  - 短步横滑翻页 + OCR 读关卡代码（可传 `--code-pattern` 正则）
  - 量每个代码左侧六边形的蓝比例（`blue_ratio`），回扫用低分辨率图像差自动夹边
  - 翻页 OCR 与下一张截图并行（thread pipeline），`--settle` 可调等待
- **关卡面板星数**：`auto_panels.py` / `autoscan.py panels`
  - 逐关点开面板，量右上 4 格里的 cyan / white 像素 →
    `both`（普通+突袭都过）/ `normal_only`（只过普通）/ `not_cleared` / `review`
  - 返回后重新 OCR 重定位（地图会重新居中）
- **全流程**：`autoscan.py flow`
  列表 → 详情 → 进入活动 → 扫主图 → 点面板 → 切页签（EX / S / MO 等）→ 扫 → 回列表
- **主线逐章复核**：EP03–EP17 逐关面板复测（详见本仓库外的 `main-review-20270102.md`）
  - 发现「地图徽章颜色 ≠ 星数」：旧章 3-1..3-8 徽章是灰的却全部普通+突袭通关；
    而 M8-8 徽章是蓝的、面板却只有 2 星（源石没拿到）
- **证据留档**：每页 `maps/<tag>/pan_00.png` + `observations.json`；
  每个面板 `shots/event_<tag>_<code>_panel.png` + `maps/panels_<tag>.json`
- **速度**：MuMu 原生截图（`mumucap.py`，`nemu_capture_display`，一帧 ~0.01s）代替
  adb 截图（~0.9s）；RapidOCR 调优（`fastocr.py`：不做角度分类 + det 480，整屏 2.75→1.2s）；
  取图便宜后用自适应等待（`wait_change`/`wait_still`）

## 可联动：自动抄作业（MAA / PRTS 作业站等）

这套脚本管的是「**查缺**」这一半；查出来的缺口清单可以接着交给已有的「自动抄作业」工具。

- 扫描出的缺口是「关卡代码 + 缺哪一档」：普通没三星（`normal`）、突袭/磨难没过（`raid`/`extra`）。
  例如：`EP06 6-14 突袭`、`WB-EX-2 突袭`、`H9-1 普通`。
- **MAA（MaaAssistantArknights）**：https://github.com/MaaAssistantArknights/MaaAssistantArknights
  （Releases、文档都在这里）——它自带「自动抄作业（Copilot）」，支持导入 **Copilot 作业 JSON**。
  - Copilot 战斗流程协议文档：
    https://github.com/MaaAssistantArknights/MaaAssistantArknights/blob/master/docs/zh-cn/protocol/copilot-schema.md
  - 作业来源：**PRTS 作业站** https://prts.plus ·
    **明日方舟一图流** https://ark.yituliu.cn/ ·
    干员-作业匹配 https://ark.yituliu.cn/tools/operator-zoot-matcher ·
    **ArkRec** https://www.arkrec.com/
  - 按缺口关卡搜对应作业 → 下载 JSON → MAA「自动抄作业」→ 导入 → 让它自动按作业打
- 也可以把缺口清单丢给 **MAA 的接口 / 定时任务**，逐关排队打。
- 计划（还没实现）：
  - 一个 `gap_export.py`：把 `panels_*.json` / `observations.json` 汇总成
    `[{"code": "6-14", "missing": ["raid"]}, ...]` 的缺口 JSON，
  - 再按关卡号自动去作业站找 MAA 作业、或调用 MAA 的 API 开打。
- 注意：本仓库目前**只产出缺口证据/数字**，还没有实现自动下载作业或驱动 MAA。
  另外「只读巡检」是这里的承诺；真去抄作业/作战属于写操作，要你自己在 MAA 里按确认。

## 依赖

- Windows + MuMu 模拟器（实测 MuMuPlayer 15，实例路径 `E:\Games\MuMuPlayer`）
- Python 3.11+，包：`opencv-python`, `numpy`, `Pillow`, `rapidocr-onnxruntime`
- 分辨率 **2560×1440**（脚本里的坐标是按这个写的；换分辨率要改）

## 主要文件

| 文件 | 作用 |
|---|---|
| `autoscan.py` | 全流程：进合集 → 扫图 → 点面板 → 切页签 → 回列表 |
| `mumucap.py` | MuMu 原生截图/触摸（`external_renderer_ipc.dll`，一帧 ~0.01s） |
| `fastocr.py` | RapidOCR 调优（不做角度分类 + det 480）：整屏 2.75→1.2s |
| `map_ocr.py` | 旧版地图扫描（翻页 OCR + 回扫早停 + 蓝徽章测色） |
| `auto_panels.py` | 旧版批量面板：逐关点开 → 量 cyan/white → 返回重定位 |
| `ui_probe.py` | 截一张屏 + OCR（调试用） |
| `scroll_find.py` | 在合集列表里滚着找标题 |
| `events-*.md` / `FINAL-REPORT-*.md` | 这次账号巡检的结果/口径/证据索引（不进仓库） |

## 用法

目前假设游戏已经开在「乐章收录」列表、卡片在屏幕上可见。

```powershell
# 全流程：某个合集（--pattern 是关卡号正则，--tab 是页签坐标/文字）
python autoscan.py flow --title 墟 --xy 1450,350 ^
   --pattern "AT-(?:(?:EX|ST|TR|P|S|MO)-)?\d+" --tag at ^
   --tabs "xy:2197,1383" "xy:2412,1383" --pans 6

# 只扫当前地图
python autoscan.py scan-map --tag at-tab1 --pattern "..."

# 只点当前屏可见面板
python autoscan.py panels --tag at --pattern "..."
```

`flow` 在 `--xy` 给卡片坐标时跳过列表 OCR（书法体标题常认不出）；
页签用 `text:页签名` 或 `xy:X,Y`；画面没变 / 显示「尚未解锁」就跳过。
扫完会点两次 80,65 回到列表。

## 判定口径

- 关卡面板右上 4 格（crop 1900,110–2560,330）：
  - cyan ≈ 15000 = 3 颗青星，**普通三星已拿**
  - cyan ≈ 10200 = 只有 2 星（**不能算已拿**）
  - white > 5000（EX 的 4th 格）= 突袭也过
  - cyan = 0 = 未清
- 地图徽章“蓝”**不等于**已清/已拿：旧章里 3-1..3-8 徽章是灰的却全通；
  M8-8 徽章是蓝的却只有 2 星。→ 有疑问就点面板。
- 源石写在各合集 total / claimed / missing 里，口径见 `events-summary.md`（不在此仓库）。

## 现在还不能“全自动”的地方（待办）

1. 每场要手工配 title/xy/pattern/tabs；没有配置队列、没有自动找卡。
2. 识别主要靠整屏 OCR（~1.2s/页）。AALC 那种 cv2 模板匹配还没做。
3. 特殊活动界面（愚人号自由探索、叙拉古人城市列表、密码画面等）不适用。
4. 扫完只输出观测 JSON，没有自动汇总成数字的脚本；也还没有对接到 MAA/作业站。
5. 坐标/路径/分辨率全写死了 → 要开源得先参数化。
