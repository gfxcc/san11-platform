# san11pk.org 发信切换与回退

生产 API 和自动审核进程共用新加坡区 Parameter Store 的标准字符串参数 `/san11pk/production/mail`。初始值为 `{"mode":"gmail"}`。切换只影响新发起的邮件，保留 Google MX、账号和历史邮件。站内通知独立写入。

## 接入检查

1. 检查 SES 域名、区域、生产权限、抑制列表和发送额度。确认邮件只发送给主动请求邮件的用户，已配置退信和投诉处理。保留反馈转发邮箱，或在停用 Workspace 前切换到能收到反馈的其他渠道并验证。

   ```sh
   export AWS_REGION=ap-southeast-1
   aws sesv2 get-account --query '{Production:ProductionAccessEnabled,Sending:SendingEnabled,Quota:SendQuota,Suppression:SuppressionAttributes}'
   aws sesv2 get-email-identity --email-identity san11pk.org --query '{Verified:VerifiedForSendingStatus,DKIM:DkimAttributes.Status,Signing:DkimAttributes.SigningEnabled}'
   aws ssm get-parameter --name /san11pk/production/mail --query 'Parameter.Version'
   ```

2. 生产 Compose 开启 `NOTIFIER_USE_SES_ROLE=1`。后端现有 AWS 身份仅用于调用 STS，账号内的 `san11pk-mailer` 角色只信任同账号的 `san11-platform-backend` IAM 用户，要求会话名 `san11pk-notifier`。不更改现有文件存储权限。临时会话有效期 1 小时，进程在第 50 分钟后的下一次刷新时重新申请。无需配置 SES 长期密钥。
3. 角色的权限仅限以 `no-reply@san11pk.org` 使用新加坡区 `san11pk.org` 身份调用 `ses:SendRawEmail`，并对上述单个参数调用 `ssm:GetParameter`。修改参数需单独的运维权限。禁止在参数中写入密钥。沙盒阶段只使用经 SES 验证的测试邮箱。
4. 可在生产 VM 仓库根目录执行以下只读检查。它验证两个服务获取临时凭据及解析当前参数的能力，不调用发信接口，不打印收件人或密钥。改动后还需确认真实服务进程已刷新配置。

   ```sh
   for svc in back-end auto-approval; do
     docker compose -f compose.yaml -f compose.prod.yaml exec -T "$svc" python3.8 -m integrations.notifications.mail_config || exit 1
   done
   ```

## 分阶段切换

每次用完整 JSON 替换参数，等待至少 30 秒，并在下一阶段前验证实际邮件头、延迟、日志和错误率。缺失参数、读取失败、未知模式或格式错误时，在尝试发信前回到 Gmail。不要在测试名单里填入未经授权的第三方地址。

| 参数示例 | SES 接管内容 |
| --- | --- |
| `{"mode":"gmail"}` | 无 |
| `{"mode":"test","test_recipients":["owner@example.org"]}` | 仅名单中明确匹配的地址，需替换为受控邮箱 |
| `{"mode":"verification"}` | 仅用户主动请求的验证码 |
| `{"mode":"notifications"}` | 仅启用邮件偏好的社区通知，验证码保留 Gmail |
| `{"mode":"all"}` | 全部网站邮件 |

先用 test 验证网站发出的验证码、中文主题、DKIM 和收件箱投递，再回退一次验证切换能力。只有在取得生产权限且确认邮件同意范围后才扩大流量。每秒和每日发送量要为验证码留有余量。注意区分 SES 接受了请求和用户实际收件。监控 `Mail configuration unavailable`、`SES delivery unconfirmed`、退信和投诉。超时时可能已经送达，禁止同一请求自动跨通道重发。

## 回退

在 Gmail 配置和授权有效时执行以下命令。等待缓存过期后用受控账号验证发件来源。回退不补发旧邮件。

```sh
aws ssm put-parameter --region ap-southeast-1 --name /san11pk/production/mail --type String --value '{"mode":"gmail"}' --overwrite
```

若 Parameter Store 不可用，可以将两个服务的 `NOTIFIER_USE_SES_ROLE` 设为 0 并重新部署。停用 Workspace 后 Gmail 回退将失效，需先验证独立的故障恢复方案。先核对收信、历史数据、云账号管理权限和订阅承诺，再单独处理 Workspace。
