# originite-scanner

《明日方舟》源石缺口巡检工具（工作稿，2027-01-02）。

思路：**只读**地看「乐章收录」里每个合集的关卡地图 + 关卡面板的星数，
算出这个账号还能拿多少源石，并留下一张张截图 / OCR 作为证据。
不作战、不领奖、不兑换。

> ⚠️ 本仓库只包含脚本，没有任何账号数据。
> 自己跑脚本会在本地生成 `shots/`、`maps/`、`*summary*.md` 等含账号/进度信息的文件——
> 这些已写进 `.gitignore`，请勿提交/上传。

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
| `events-*.md` / `FINAL-REPORT-*.md` | 这次账号巡检的结果/口径/证据索引 |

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
- 源石写在各合集 total / claimed / missing 里，口径见 `events-summary.md`。

## 现在还不能“全自动”的地方（待办）

1. 每场要手工配 title/xy/pattern/tabs；没有配置队列、没有自动找卡。
2. 识别主要靠整屏 OCR（~1.2s/页）。AALC 那种 cv2 模板匹配还没做。
3. 特殊活动界面（愚人号自由探索、叙拉古人城市列表、密码画面等）不适用。
4. 扫完只输出观测 JSON，没有自动汇总成数字的脚本。
5. 坐标/路径/分辨率全写死了 → 要开源得先参数化。
