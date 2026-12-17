# BlockAtlas Chat

Java 17 · Minecraft Java 1.20.1 · Fabric Loader 0.19.4 · Fabric API 0.92.12

[使用说明](../docs/assistant.md#游戏内助手) · [客户端入口](src/io/blockatlas/chat/GameChat.java) · [随启动器分发的 JAR](../atlas/launch/blockatlas-chat.jar)

## 接入方式

- [启动流程](../atlas/launch/startup.py)收到 `game_chat=true` 后，通过 Fabric 的 `-Dfabric.addMods` 加载客户端 JAR。组件不进入用户的 mods 目录，不参与草稿同步或打包。不需要给 Minecraft 服务端安装组件。
- [本机授权](../atlas/launch/game_chat.py)把本机 HTTP 地址和一次启动有效的随机令牌通过子进程环境传入。只允许回环访问四个会话接口，并继续检查原登录是否有效。不要将登录 Cookie 或供应商 Key 发给游戏。**同一 JVM 中的其他 Mod 也能读取临时凭证，可能查看聊天记录或调用模型消耗额度。** 仅在可信实例开启。
- [聊天接口](../atlas/workbench/threads.py)复用同一组模型配置、消息表、线程版本检查、取消逻辑和流式处理。分别部署时，两端服务都需要升级。游戏不直接接触云端会话凭据。
- [请求实现](src/io/blockatlas/chat/ChatApi.java)只向启动器本机端口请求，不跟随重定向。[会话状态](src/io/blockatlas/chat/ChatSession.java)由客户端主线程更新，网络线程负责请求和读取 NDJSON。[聊天界面](src/io/blockatlas/chat/ChatScreen.java)关闭后可以再次打开继续查看。

## 游戏状态

[GameState](src/io/blockatlas/chat/GameState.java) 仅在玩家提交时采集游戏时间、维度、群系、生命值、饱食度、护甲、经验等级和主手物品 ID。顶部「状态」开关默认开启，关闭后不随问题提交这些字段。后端按本次状态生成模型上下文，不将原始状态存入历史。游戏状态与截图是两个独立选项。

## 截图提问

按 G 打开助手，按 H 或在助手中点「截图」预览当前游戏画面。两项按键都可在控制设置中修改。[截图处理](src/io/blockatlas/chat/GameShot.java)在绘制助手前读取游戏帧，缩至最长边 1120 像素，在后台编码 JPEG。只有确认发送才经同一个聊天接口提交，后端复用现有图片识别流程。移除、切换会话或关闭界面会释放预览纹理。

## 重新构建

已有随附 JAR 时无需构建。开发时准备 Python 3.11+、JDK 17 及启动器安装好的 1.20.1 实例。从 BlockAtlas 项目根目录运行，路径换成本机的安装目录。

```powershell
python game-assistant/build.py "$env:LOCALAPPDATA\BlockAtlas\mvp\.minecraft" --jdk "$env:JAVA_HOME"
python -B -m tests.verify_all --only verify_launch_contracts verify_game_chat
```

[构建脚本](build.py)获取并校验 Yarn、Tiny Remapper 和 Fabric API，复用本机游戏依赖，在 `build/fabric` 中生成编译缓存。发布 JAR 仅包含本项目的类、语言资源和 Mod 清单。更改版本或映射后应重建缓存。启动器和测试依赖使用项目的 Python 虚拟环境。

## 验证

构建脚本先在目标目录旁生成临时包，验证资源、客户端入口、各源文件对应的类和 Java 17 字节码，再替换分发包。`verify_launch_contracts` 离线复查这些条件，并模拟缺失入口类时保留旧包。该检查无法判断方法实现是否过期，修改 Java 源码后仍须重新构建。

- 自动测试 `verify_game_chat` 在单机与本地客户端连接云端两种模式下检查会话读写、模型选择、停止、账号退出和授权范围。使用临时数据、模拟进程与模拟模型。Windows 上还会验证个人配置的保存和移除。
- 实机验收时先在网页发送一个问题，在单人世界按 G 继续追问，再回网页核对记录。接着在游戏点新建，在网页切回旧会话，确认两边都能看到最新会话。测试中不要把真实 Key 写入脚本或截图。
