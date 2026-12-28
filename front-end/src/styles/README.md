# 前端布局约定

`styles.css` 引入 `layout.css` 和 `dialog.css`，颜色、阴影与圆角继续沿用站点主题。

- 同级面板用 `.app-panel-stack` 排列。容器统一控制 `--ui-panel-gap`，手机 12px，宽屏 18px。子组件不再额外加上下外边距。
- 详情和列表分别用 `.app-detail-section`、`.app-list-panel`。两者已包含白底、边框和阴影。内部空状态无需再包一层卡片。
- 标题行用 `.app-section-header` 或 `.app-list-header`，最小高度由 `--ui-header-height` 控制。正文和标题共用 `--ui-gutter`。侧栏展开时，容器查询会按实际可用空间收紧内边距。
- 标题用 `app-panel-heading`。公开面板省略 `audience`，受限面板传入 `author`、`admin` 或 `authorOrAdmin`。可见性由原有权限判断控制。
- 状态卡用 `.app-status-card` 和对应的状态类。侧栏操作卡用 `.app-rail-card`。按钮用 `.action-button` 配合 Material 的主要或次要按钮样式，优先突出当前区域最重要的操作。
- 资源卡和占位卡共用 `.app-card.app-resource-card` 与 `.app-card-media`。加载占位元素用 `.app-skeleton`，自动尊重用户的减少动态效果设置。
- 弹窗用 `.ui-dialog`、`.ui-dialog-header`、`.ui-dialog-body`、`.ui-dialog-actions`。长内容放进正文区，操作区留在滚动区域外。

新增详情面板时，可用 `e2e/playwright/panel-visibility.spec.ts` 检查手机、打开侧栏的平板和桌面宽度下的间距、标题、长弹窗及权限标识。

## 全站视觉规则

颜色、字阶、字重、图标、圆角和阴影集中在 `styles.css`。站点色板用 `html:root`，防止后加载的 PrimeNG 主题覆盖主色和正文颜色。切换风格时，仍由 `body.ui-style-*` 定义分段控件和身份标签的效果。

| 用途 | 字号变量 | 默认显示 |
| --- | --- | --- |
| 页面标题 | `--type-page` | 22.5–28.125px，随屏宽变化 |
| 版本号、统计值 | `--type-feature` | 21px |
| 面板、弹窗标题 | `--type-section` | 17px |
| 列表标题 | `--type-title` | 16px |
| 正文、标签 | `--type-body`、`--type-label` | 15px、14px |
| 辅助信息、徽标 | `--type-meta`、`--type-caption` | 13px、12px |

- 标题用 `--weight-strong`，强调信息用 `--weight-medium`。手机输入框至少 16px，富文本正文保留独立排版。
- 图标从小到大用 `--icon-xs`、`--icon-sm`、`--icon-action`、`--icon-md`、`--icon-lg`。宽、高和字号使用相同变量。操作区域大小仍由外层控件决定。
- 小图、卡片、外层面板依次使用 `--radius-sm`、`--radius-md`、`--radius-lg`。操作按钮使用 `--button-radius`，标签与分段选择器保留胶囊形。
- 静态卡片、悬停卡片、浮层分别使用 `--shadow-sm`、`--shadow-md`、`--shadow-lg`。焦点轮廓独立保留。
