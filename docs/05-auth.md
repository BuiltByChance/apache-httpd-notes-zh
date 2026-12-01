# 05 · 认证与授权：为什么正确的密码仍会得到 403

假设服务需要发布一份只给 `reader` 看的 JSON 报表。Apache 先用凭据确认请求者的身份，再用 `Require user reader` 判断这个身份能否读取文件。`guest` 也有有效账号，正好可以单独验证第二步。[Apache 认证与授权指南](https://httpd.apache.org/docs/2.4/howto/auth.html#gettingitworking) · [Require user](https://httpd.apache.org/docs/2.4/mod/mod_authz_user.html#requser)

在第一个终端从仓库根目录运行 `python lab.py start`，在第二个终端回到仓库根目录执行以下请求。实验使用公开的本机测试账号。Basic 会在请求头中发送可还原的凭据，以下命令通过 HTTPS 传输，并使用实验生成的证书验证对端。Windows PowerShell 5.1 请用 `curl.exe`。[Basic 认证与传输加密](https://httpd.apache.org/docs/2.4/howto/auth.html#gettingitworking)

## 1. 沿着配置找到身份来源和授权条件

```apache
Alias "/private-api/" "${LAB_ROOT}/labs/protected/"

<Directory "${LAB_ROOT}/labs/protected">
    AllowOverride None
    Options None
    AuthType Basic
    AuthName "Apache review lab"
    AuthBasicProvider file
    AuthUserFile "${LAB_ROOT}/.lab/users"
    Require user reader
    AuthzSendForbiddenOnFailure On
</Directory>
```

URL 映射到实验报表所在目录，目录上的访问规则保护其中的文件。`AuthType Basic` 选择认证协议，`AuthName` 指定客户端会在认证质询中看到的 realm。`file` 提供者按 `AuthUserFile` 查找用户名和密码散列。启动脚本生成的用户文件位于站点文档根之外，供 Apache 读取。[实验配置](../labs/conf/auth.conf) · [AuthName](https://httpd.apache.org/docs/2.4/mod/mod_authn_core.html#authname) · [AuthUserFile](https://httpd.apache.org/docs/2.4/mod/mod_authn_file.html#authuserfile)

```sh
curl -i http://127.0.0.1:18080/private-api/report.json
curl --cacert .lab/tls.crt -i https://127.0.0.1:18443/private-api/report.json
```

普通 HTTP 入口返回 404，因为报表映射只在 TLS 虚拟主机生效。HTTPS 入口返回 `401` 及 `WWW-Authenticate: Basic realm="Apache review lab"`。客户端从该响应头获知服务器支持的认证方式和保护区域。接下来保持 HTTPS URL 不变，分别测试密码校验、用户名授权。

## 2. 用三组凭据分开验证 401、403 和 200

```sh
curl --cacert .lab/tls.crt -i -u reader:wrong https://127.0.0.1:18443/private-api/report.json
curl --cacert .lab/tls.crt -i -u guest:lab-guest https://127.0.0.1:18443/private-api/report.json
curl --cacert .lab/tls.crt -i -u reader:lab-reader https://127.0.0.1:18443/private-api/report.json
```

| 凭据 | 应观察到 | 由谁作出决定 |
| --- | --- | --- |
| `reader:wrong` | 401，再次给出 Basic 质询 | 文件提供者无法验证这组凭据 |
| `guest:lab-guest` | 403 | 身份已验证，`Require user reader` 拒绝 guest |
| `reader:lab-reader` | 200，正文为 `{"report":"reader-only"}` | 身份和授权都通过，Apache 提供文件 |

第二行依赖显式设置 `AuthzSendForbiddenOnFailure On`。其默认值为 `Off`，认证成功而授权失败时也会返回 401；开启后两种失败在客户端可区分，也会透露刚才的凭据有效。判断一次 401 的原因时，需要结合当前指令设置。[AuthzSendForbiddenOnFailure](https://httpd.apache.org/docs/2.4/mod/mod_authz_core.html#authzsendforbiddenonfailure)

## 合上笔记再答

1. 浏览器何以知道应该请求 Basic 凭据，服务器指定的保护域叫什么？
2. `guest` 的密码校验已经成功，谁决定它读不到报表？
3. 两个账号都在用户文件中。如果业务改为允许任意已验证账号，哪个条件表达这个规则？

<details>
<summary>核对答案</summary>

1. 首个 401 带 `WWW-Authenticate` 响应头。realm 为 `Apache review lab`。
2. 授权提供者执行 `Require user reader`。实验用 403 表示这条规则拒绝了已经验证的用户。
3. 使用 `Require valid-user`，两组正确的凭据均能通过。当前配置有意只列出 `reader`。[用户授权提供者](https://httpd.apache.org/docs/2.4/mod/mod_authz_user.html#requiredirectives)

</details>

运行 `python lab.py check` 可同时验证质询、错误密码、权限不足和成功读取四种结果。完成其余章节后运行 `python lab.py stop`。
