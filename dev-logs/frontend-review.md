# 只读前端内测

使用独立分支和私有静态站验收 UI。不要运行 `make deploy-staging`，它会部署整套服务并复用默认端口。旧的 staging / autopush 配置保持不变。

1. 在基于 main 的功能分支提交候选版本，保持 PR 为草稿。检查工作区，确保要验收的代码已提交。在 front-end 运行 `npm ci` 和 `npm run build:review`，构建使用 production 优化和单独的 review 环境。不要把生产包发布到内测站。
2. 运行 `node e2e/review.cjs`。需要 Playwright Chromium 和公开 API，或用 CHROMIUM_PATH 指定已安装的 Chromium。默认检查一个已有历史版本的资源。如果资源下架，用 HISTORY_LINK 指定可见的历史版本，例如 `categories/1/packages/97?version=150`。CAPTURE_DIR 可选。
3. 将 dist/san11-platform/browser 的内容作为私有静态站根目录发布。保持账号白名单。核对 /review.json 的 sha 与 PR head 一致。内测路由用 /#/packs，正式站用 /packs。合集只存在当前浏览器和分享链接里，分享链接是快照，不可撤回。两个域名之间不共享本地存储。
4. 内部测试人验收后，确认 main 基线未变化、PR head 仍与验收的 sha 一致且 CI 通过，再将草稿转为可合并并按该 head 合并。任何变更后重新内测。原有 main 工作流重新构建正常 production 前端并部署，核对 /version.json 的状态和本次合并提交。不能直接复制测试包到生产。

内测站只有静态前端，不连接数据库或携带生产会话。使用现有生产 gRPC-Web 的匿名 ListPackages、SearchPackages、ListTags 和 ListBinaries。详情取自公开列表，作者使用编号。仅在 UI 层限制请求，不是后端权限边界。不可用此方式测试登录、真实下载、写操作或数据迁移。此类改动需要独立服务端环境。
