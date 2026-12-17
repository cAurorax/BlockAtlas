# 微信小程序维护与验收

[文档目录](README.md) · [架构与模块](ARCHITECTURE.md) · [开发与验收](DEVELOPMENT.md)

小程序根目录为 miniprogram。页面和组件使用微信原生运行时。接口基址来自 app.js 的 globalData.baseUrl，路径由客户端拼接。开发机的回环地址不能代替真机可访问的服务地址。不要把本机调试配置、登录凭据或模型密钥写入测试和文档。

## 修改入口

| 入口 | 边界与约定 |
| --- | --- |
| utils/session.js | 统一登录、清理和请求身份快照。登录、退出、当前凭据失效时丢弃助手共享对象及未消费的 feedScope、findMod。保留服务地址。 |
| utils/api.js | 页面通过 request 传入不含 /api 的路径，2xx 返回响应体。upload 将 file 传到 /api/media，searchImage 将 image 和表单传到 /api/vision/search。上传由微信生成 multipart 边界。 |
| components/lens/lens.js | 管理选区和界面状态。box 是按左上、右下排列的归一化坐标，序列化成 JSON 字符串。仅在模型支持图像时提交，online 为字符串 true。 |
| utils/chat-stream.js | 每轮仅发送一次 POST /api/pack/chat-stream。按换行拼接 UTF-8 字节，已接收分片时不重复消费 success 的整包。结束须同时收到 done 和 HTTP 200。 |
| components/assistant | 同一登录下按 uid 共享草稿、引用、未读标记及当前可见组件。页面隐藏时收起，销毁时中断当前轮次。词条、会话及模型配置以服务端为准。 |
| pages/feed 与 utils/report.js | 主页按范围记忆筛选。重置列表时递增 requestStamp，只有最后一次请求能更新列表和忙碌标记。动态、评论和楼中楼共用举报表单，按对应帖子或评论 ID 更新待审状态。 |

## 生命周期

- 小程序保留 Tab 实例。好友和个人页调用 api.tab 切到动态，传入 feedScope。动态页在 onShow 消费并删除该值。资源库同样消费 findMod。新增跨页参数时同步检查 session.js 的清理列表。
- 每个请求捕获启动时的凭据。旧凭据的响应不能写回新会话或将新用户登出。并发过期时只重启一次登录页。登录接口的 401 留在原页展示错误。动态页退出失败会提示重试，个人页退出即使断网也清除本地状态，后者不保证服务端凭据已经失效。
- 助手收到错误分片可能早于 HTTP 状态回调。即便该轮 Promise 已拒绝，仍须处理当前凭据的 401。客户端只能识别微信实际交付的状态码。登录隔离按凭据判断，不能代替服务端权限校验。

## 验收

仓库根目录执行以下命令。第一条自动运行后两项，依赖 Python 环境和 Node，无需 npm 安装或启动服务。

~~~powershell
.\.venv\Scripts\python.exe -B -m tests.verify_all --only miniprogram
node tests/browser/clients/mini.cjs
node tests/browser/clients/mini-session.cjs
~~~

静态检查覆盖组件、事件绑定和部分表达式。Node 模拟 wx，验证旧请求晚到、登录失败、动态范围切换与乱序返回、识图表单、流式错误和并发过期。已有 vanilla_ui 套件通过 mini-interactions.cjs 对接临时服务，改动服务端字段时还应执行该套件。

离线测试无法验证 WXML/WXSS 编译、真实上传、合法域名、微信分块传输或触摸布局。发布前使用隔离测试账号在开发者工具和真机核对以下行为。

1. 从好友、个人页进入动态，检查各自筛选条件，切回时确认不会重复跳转。
2. 在两个页面间切换助手，确认草稿保留。退出再登录，确认旧草稿、引用、未读提示不再出现。
3. 在测试环境上传媒体和框选图片，核对失败后可重试。让测试凭据过期，确认只返回一次登录页。
4. 从动态和详情举报同一测试帖子，再举报一条他人的楼中楼，确认待审状态按对象独立显示。点赞时输入框和发送按钮保持原状态。
