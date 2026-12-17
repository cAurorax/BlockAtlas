# 界面贴图来源

[文档目录](../../docs/README.md) · [界面规范](../../docs/DESIGN.md)

这些 PNG 来自项目作者提供的 Minecraft Java Edition 1.21.1 本地资源目录，原路径为 `assets/minecraft/textures/item/` 和 `assets/minecraft/textures/block/`。另从本机同版本客户端的 `assets/minecraft/textures/gui/sprites/hud/` 读取进度条贴图。保留文件名、尺寸与像素数据。游戏运行目标仍为 Java 1.20.1 和 Fabric。

- Web 玩家端、管理台与取包页从 `/static/vanilla/` 读取图标。桌面连接页读取本目录的 `block/crafting_table_front.png`。
- 小程序在 [assets/vanilla](../../miniprogram/assets/vanilla/) 保留自己用到的子集，便于随原生工程加载。
- 资源库使用 `block/bookshelf.png`，浮动助手使用 `item/book.png`，未读回复用 `item/enchanted_book.png`。小程序在自己的 `assets/vanilla/` 下按文件名加载这三张图，见[助手模板](../../miniprogram/components/assistant/assistant.wxml)。
- 工作台标签使用 `crafting_table_front.png`。世界存档把 `filled_map_markings.png` 叠在 `filled_map.png` 上，运行时为标记层着色。
- `hud/jump_bar_*` 用于内存分配。视频进度条参考玩家定位条的样式，使用 `hud/experience_bar_*` 和 CSS 绘制的像素指针。
- 指南针从 `compass_16.png` 开始，按 32 个朝向循环。空收纳袋和已装物品的收纳袋分别使用 `bundle.png` 和 `bundle_filled.png`。
- 空岛按方块面选择贴图。草地和树叶使用运行时着色，红石灯根据开关切换明暗贴图。资源映射见 [items.js](../js/shared/items.js) 和 [voxel-3d.js](../js/shared/voxel-3d.js)。

Minecraft 及原版贴图的权利归 Mojang Studios 和 Microsoft 等相应权利人所有。本目录供本地课程项目实验使用，未附带再分发授权。对外发布前请单独核对素材使用条件。
