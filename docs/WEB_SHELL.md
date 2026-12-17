# Web 入口维护

[文档目录](README.md) · [架构与模块](ARCHITECTURE.md) · [开发与验收](DEVELOPMENT.md)

玩家端从 [app.js](../frontend/js/app.js) 组装视图、初始化主题和背景、注册会话失效回调，最后调用 `restore()`。管理台和取包页分别使用 [admin.js](../frontend/js/admin.js) 和 [pickup.js](../frontend/js/pickup.js)，各自管理启动流程。三套入口由 [ui_assets.py](../atlas/core/ui_assets.py) 生成带内容摘要的资源地址。

玩家页直接导入 [player-client.js](../frontend/js/app/player-client.js) 的共享状态及 API。需要其他视图执行的动作由入口传入，避免业务模块反向导入入口。切换账号会使上一会话的在途请求失效，旧的成功响应不能更新新账号数据，旧的 401 也不能把新账号踢回登录页。

## 登录与切页

- `web-session.js` 的 `restore` 和登录表单都经过 `enter`。玩家角色检查通过后加载资料、解析玩家深链接，再挂载外壳并渲染。管理员从 `/admin` 登录。手动登录额外重置分页和筛选。回到登录页时销毁助手并关闭聊天和侧栏。
- `web-navigation.js` 的 `landing` 优先解析快速搜索，再处理玩家、动态、Mod 和普通页面。旧的 AI 链接在助手挂载前暂存。入口用 `navigation.assistant` 实时获取当前实例，避免退出重登后继续调用旧实例。
- 哈希、快捷键和侧栏都经过 `navigate`。普通切页保留账号、通知和助手，替换 `#content`。好友分区只替换 `#friends-body`，资源库内部切页交给已挂载的标签。异步回写前检查原目标是否仍连接。文档级监听器随工厂初始化一次，避免在每次登录或渲染时重新绑定。
- `app.js` 的 `renderView` 负责页面标题、云端限制、视图分派及失败重试。新增普通玩家页需同步更新导航的 `pages`、入口标题与分派表，侧栏项由 `shell.js` 管理。

## 页面和共享组件

`frontend/js/` 只放三个页面入口。跨页面通用的[图标映射](../frontend/js/shared/items.js)、头像、[图片预览](PHOTO_PREVIEW.md)、视频时间轴和体素组件放在 `shared/`，只能引用同目录的基础模块。全局[快速检索](../frontend/js/app/quick-search.js)随导航放在 `app/`。页面文件按业务放置，例如[整合包工作台](../frontend/js/packs/bench-view.js)与[联机大厅](../frontend/js/coop/coop.js)。对应样式在 `frontend/css/` 下按同一业务查找，各页的样式加载顺序由 HTML 决定。

## 社区更新路径

`feed-view.js` 管理广场、我的发布、好友动态的加载序号与滚动观察器。`social-views.js` 管理用户页、单帖、好友目录和详情返回历史。两者共用 `post-controls.js` 的卡片、筛选、分页与互动绑定。

工作台通过 `post-editor.js` 的 `publishCommit` 选择发布目标。编辑保存或互动后调用入口的 `refreshPostList`，用户页局部更新作品，信息流重新请求，其他页面静默渲染并恢复滚动位置。编辑器与卡片工厂通过回调互通，初始化阶段不要立即调用这些回调。

## 验证

在仓库根目录用 PowerShell 执行。浏览器测试使用临时服务和数据库。

```powershell
$env:CHROME_PATH = 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'
.\.venv\Scripts\python.exe -B -m tests.verify_all --only web_shell vanilla_ui ui photos feed report_ui comments social coop modpreview --require-browser
```

`web_shell` 从单帖链接登录，用数字键进入好友页，检查旧内容已卸载、好友分区容器与账号节点仍在，再刷新验证会话恢复和非法帖子编号回退。它也模拟切换账号后到达的成功响应和 401，检查页面和当前会话。若失败，先根据断言区分路由解析与节点复用问题。
