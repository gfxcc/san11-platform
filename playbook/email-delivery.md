# san11pk.org 邮件切换与回退

合并后默认继续使用 Gmail。API 和自动审核进程每次发信时都检查同一个可选文件。保留现有 Gmail 授权和域名 MX 记录。切换出站通道不迁移邮箱、历史邮件或 Workspace 数据。

## 先在 AWS 验证

1. 在选定区域检查现有 SES 身份、账户状态、额度及抑制列表。以下示例选用新加坡。若域名已在其他区域验证，优先核实现有配置。域名验证、生产权限、额度和发送端点必须对应同一区域。

   ```sh
   export AWS_REGION=ap-southeast-1
   aws sesv2 get-account --query '{Production:ProductionAccessEnabled,Sending:SendingEnabled,Quota:SendQuota,Suppression:SuppressionAttributes}'
   aws sesv2 get-email-identity --email-identity san11pk.org --query '{Verified:VerifiedForSendingStatus,DKIM:DkimAttributes.Status,Tokens:DkimAttributes.Tokens}'
   ```

2. 仅在身份不存在时，在 SES 中为 san11pk.org 创建域名身份并启用 Easy DKIM。在权威 DNS 中只添加控制台指定的三条 CNAME，保留原有 Google 记录。等待 Verified、DKIM SUCCESS 和签名启用。配置退信和投诉监控、账户抑制列表和费用告警。申请解除该区域沙盒限制，按实际情况说明验证码及订阅通知、偏好设置和退信投诉处理流程。沙盒中只能给已验证地址或 SES 模拟器发送。
3. 为发送端单独创建最小权限的 API 身份，替换示例区域和账户号。使用专用密钥并定期轮换。不要使用 S3 凭据、SMTP 密码或管理员权限。下列策略只允许以站点指定地址发信。

   ```json
   {
     "Version": "2012-10-17",
     "Statement": [{
       "Effect": "Allow",
       "Action": "ses:SendRawEmail",
       "Resource": "arn:aws:ses:ap-southeast-1:ACCOUNT_ID:identity/san11pk.org",
       "Condition": {"StringEquals": {"ses:FromAddress": "no-reply@san11pk.org"}}
     }]
   }
   ```

## 在生产 VM 分阶段启用

从仓库根目录操作。确认已部署包含 SES 支持的版本，且 Gmail 发信正常。密钥仅存放在 VM 的受限凭据目录，不进入 Git、日志、聊天或命令行参数。生产 Compose 已将 ../credentials 挂载为 /credentials。

1. 以文件权限 0600 在该目录内准备 san11-ses.json.new，确保两个服务可读。将示例地址换成受控测试邮箱，先使用 test 模式。

   ```json
   {
     "mode": "test",
     "test_recipients": ["owner@example.org"],
     "region": "ap-southeast-1",
     "access_key_id": "REPLACE_ON_HOST",
     "secret_access_key": "REPLACE_ON_HOST"
   }
   ```

2. 在同一目录内原子替换，避免程序读取半写入文件。后续每次调整模式都用此操作。

   ```sh
   chmod 600 ../credentials/san11-ses.json.new &&
   mv ../credentials/san11-ses.json.new ../credentials/san11-ses.json
   ```

3. test 只将指定地址的邮件送往 SES。用获准测试的 QQ、163 和 Gmail 邮箱验证注册、找回密码、改邮箱及评论通知。逐一确认日志出现 SES accepted、邮箱实际收到、DKIM 通过、中文内容和链接正确、验证码可用、重发后旧码失效。另用一个未列入名单的受控地址确认仍经 Gmail。检查垃圾箱和延迟。SES 接受请求不代表到达收件箱。
4. 确认账户生产权限、日额度和每秒速率能覆盖峰值并留出验证码余量。先切换为 notifications，所有社区邮件走 SES，验证码继续使用 Gmail。观察 API 和自动审核进程日志、网站响应时间、退信和投诉。异常立即回退。
5. 稳定后才启用 all，复测所有验证码和通知。观察至少一个正常流量高峰。确认收件、历史数据备份、身份登录、Cloud 管理权限和账单承诺已妥善处理后，再单独决定是否取消 Workspace。取消后 Gmail 回退将不可用。

## 立即回退

保留 Gmail 配置期间，在 VM 仓库根目录执行以下命令。下一次投递恢复 Gmail，无需重启。再用受控邮箱验证。

```sh
mv ../credentials/san11-ses.json "../credentials/san11-ses.disabled.$(date +%s)"
```

配置文件缺失或无法解析时使用 Gmail。SES 请求超时后可能已被受理，因此不会自动重投。监控 `SES delivery unconfirmed` 和 `Cannot read valid SES configuration`。可选通知失败时保留站内消息并继续通知其他人，验证码失败时提示用户稍后重试。回退只影响新请求，不会补发先前的邮件。
