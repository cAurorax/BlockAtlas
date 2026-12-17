# 动态与截图画廊的图片预览

[文档目录](README.md) · [Web 入口](WEB_SHELL.md) · [世界存档](WORLDS.md)

从动态卡片、动态详情或截图画廊打开图片时，预览从点击的那一张开始。动态按附件顺序跳过视频，画廊按当前搜索结果切换。只有一张图片时隐藏切图按钮。浏览本地截图只读取图片，点击「发到广场」并提交表单后才会上传。

## 操作

| 目的 | 鼠标和触屏 | 键盘 |
| --- | --- | --- |
| 缩放 | 滚轮以指针位置为中心，双指以两指中点为中心。加减按钮每次调整 25 个百分点 | `+`、`=` 或 `-` |
| 查看边角 | 拖动放大后的图片，触屏用单指拖动 | 聚焦图片后用方向键，每次平移 64 像素 |
| 还原 | 点击「重置」。双击可以在放大和还原间切换 | `0` |
| 切图 | 点击「上一张」或「下一张」，首尾循环 | 左右方向键。图片获得焦点且可横向平移时，左右键用于平移 |
| 关闭 | 点击右上角关闭按钮 | `Esc` |

100% 表示图片按预览区域适配后的大小。缩放范围为 50% 到 350%。切图时重置到 100% 并居中。关闭后保留原页面的搜索和勾选状态。

## 模块与数据流

[玩家入口](../frontend/js/app.js)通过 `createPhotoPreview(openModal)` 创建一个 `openPhotos` 函数，传给动态和世界存档。两个入口各自决定图片范围，共享组件只接收图片地址、可选文件名和起始下标。

| 维护位置 | 负责的行为 |
| --- | --- |
| [动态图片](../frontend/js/social/post-photos.js) | 根据卡片的帖子 ID 查找完整相册。列表只显示首图也能切换同帖的其他图片。找不到匹配附件时只打开点击的图片 |
| [截图画廊](../frontend/js/worlds/gallery.js) | 同一份筛选结果用于卡片、预览和全选。发布和删除由存档页面传入回调 |
| [相册和控件](../frontend/js/shared/photo-preview/viewer.js) | 管理当前下标、标题、导航、快捷键和预览生命周期。文件名按纯文本显示 |
| [缩放与平移](../frontend/js/shared/photo-preview/viewport.js) | 处理鼠标、触摸和窗口尺寸变化。只改变图片的位移和缩放 |
| [共享样式](../frontend/css/shared/photo-preview.css) | 管理工具栏、窄屏尺寸、标题截断和拖动光标 |

接入其他页面时，把当前可见图片按显示顺序传入。`startIndex` 从 0 开始，默认打开第一张，空列表或无效下标会直接返回。`url` 使用当前用户有权查看的图片地址。缺少 `filename` 时标题显示「照片预览」。

```js
const photos = visible.map(({ url, filename }) => ({ url, filename }));
openPhotos(photos, startIndex);
```

[弹窗宿主](../frontend/js/app/player-client.js)的 `openModal(title, body)` 返回 `{ modal, heading }`。每次打开预览都创建独立的 `AbortController`。关闭或替换预览时，一次性解除按键、按钮、图片和指针监听，并断开 `ResizeObserver`。共享代码只依赖 `shared/` 内部模块，不读取帖子状态或存档接口。

## 排查与回归

图片以预览区域中心为原点。每个方向的最大位移等于放大后图片尺寸超出预览区域的部分除以 2，最小值为 0。若左边缘无法拖到，先检查图片和预览区域的实际宽度，再检查位移是否同时允许正负两个方向。横竖图切换或窗口变化后应重新计算边界。

在仓库根目录运行以下命令。浏览器测试使用临时服务和演示数据。

```powershell
$env:CHROME_PATH = 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'
.\.venv\Scripts\python.exe -B -m tests.verify_all --only web_modules photos ui docs --require-browser
```

- [动态测试](../tests/browser/community/photos.cjs)覆盖列表和详情入口、四角拖动、缩放锚点、双指缩放、键盘与窗口尺寸变化。
- [画廊测试](../tests/browser/clients/worlds.cjs)由 `ui` 组调用，覆盖筛选、勾选保留、删除后切图范围、反复打开，以及预览期间没有截图写请求。
- `web_modules` 检查模块引用、循环依赖、共享目录边界和样式入口。`docs` 检查文档链接。
