# 07 从 TLS 握手到 HTTP/2

同一个 HTTPS 请求里有三个可以独立观察的结果。TCP 先连上指定的 IP 和端口，TLS 客户端验证服务身份并和服务端协商协议，随后 Apache 才能接收 HTTP 请求和返回状态码。这里会逐项改变信任证书、请求主机名和客户端支持的 HTTP 版本，观察哪一步随之变化。

在仓库根目录运行 `python lab.py start`，保留该终端。在第二个终端进入同一目录，以下使用默认 HTTPS 端口 `18443`。Windows PowerShell 中可使用 `curl.exe`。配置和自动检查分别在 [TLS 虚拟主机](../labs/conf/tls.conf)和[测试脚本](../labs/checks/delivery.py)。

## 监听与证书

```apache
Listen 127.0.0.1:${HTTPS_PORT} https
<VirtualHost 127.0.0.1:${HTTPS_PORT}>
    ServerName notes.test
    SSLEngine on
    SSLProtocol -all +TLSv1.2 +TLSv1.3
    Protocols h2 http/1.1
    SSLCertificateFile "${LAB_ROOT}/.lab/tls.crt"
    SSLCertificateKeyFile "${LAB_ROOT}/.lab/tls.key"
    # DocumentRoot 和认证规则见完整配置
</VirtualHost>
```

`Listen` 打开回环接口上的端口，`SSLEngine` 为虚拟主机开启 TLS。Apache 将证书发给客户端，用配对的私钥完成身份认证。实验启动时会在本地生成自签证书，下面只读取公开证书的信息。 [Apache TLS 基础配置](https://httpd.apache.org/docs/2.4/ssl/ssl_howto.html#configexample) · [OpenSSL x509 命令](https://docs.openssl.org/3.0/man1/openssl-x509/)

```sh
openssl x509 -in .lab/tls.crt -noout -subject -issuer -dates -ext subjectAltName
```

预期看到主题和签发者相同、有效期起止时间以及包含 `DNS:notes.test` 和 `IP Address:127.0.0.1` 的主题备用名称（SAN）。客户端可以用 DNS 名或 IP 地址标识目标，两者各自匹配证书中相应类型的 SAN。 [RFC 9525 服务身份验证](https://www.rfc-editor.org/rfc/rfc9525.html#section-6)

## 三次请求区分证书信任与主机名匹配

`--resolve` 只为这次 curl 命令指定目标 IP，URL 保留主机名。该名称参与握手时的 SNI、客户端证书核验以及握手后的 HTTP 请求。`--noproxy "*"` 让请求直接到达本地实验服务。

```sh
curl -sS --noproxy "*" --resolve notes.test:18443:127.0.0.1 https://notes.test:18443/
curl -sS -i --noproxy "*" --cacert .lab/tls.crt --resolve notes.test:18443:127.0.0.1 https://notes.test:18443/
curl -sS --noproxy "*" --cacert .lab/tls.crt --resolve other.test:18443:127.0.0.1 https://other.test:18443/
```

| 请求 | 预期 | 解释 |
| --- | --- | --- |
| 第一条，使用默认信任库 | 对于新生成、未加入信任库的实验自签证书，curl 报证书验证错误 | 客户端缺少受信任的签发依据 |
| 第二条，显式信任实验公钥证书 | `200`，正文含 `apache-notes-home` | 信任校验通过，`notes.test` 也匹配 SAN |
| 第三条，保持信任条件，只换 URL 名称 | curl 报名称匹配错误，收不到 HTTP 状态码 | 目的 IP 相同，`other.test` 没有出现在证书的 DNS 名中 |

因此，遇到“连接失败”时可以先按协议层定位。已经拿到 `401` 的 HTTPS 客户端应继续看 HTTP 认证。看到证书验证错误时先查信任链、有效期和 URL 名称。 [curl 证书验证](https://curl.se/docs/sslcerts.html#tls-certificate-verification) · [curl 指定本次解析](https://curl.se/docs/manpage.html#--resolve)

## 在一次握手中读取 TLS 版本和 ALPN

`SSLProtocol` 选择允许的 TLS 版本。ALPN 是 TLS 握手中协商应用协议的机制，`Protocols h2 http/1.1` 允许在同一 HTTPS 端口提供 HTTP/2 和 HTTP/1.1。下面直接连接回环地址，同时用 `notes.test` 作为 TLS 服务名。

```sh
python -c "import socket,ssl; c=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); c.load_verify_locations('.lab/tls.crt'); c.set_alpn_protocols(['h2','http/1.1']); s=c.wrap_socket(socket.create_connection(('127.0.0.1',18443)),server_hostname='notes.test'); print(s.version(),s.selected_alpn_protocol()); s.close()"
```

预期输出类似 `TLSv1.3 h2`。TLS 版本也可能协商为 `TLSv1.2`。把列表改为 `['http/1.1']` 重跑，第二个值变为 `http/1.1`；客户端仍可建立经过验证的加密连接。 [Apache SSLProtocol](https://httpd.apache.org/docs/2.4/mod/mod_ssl.html#sslprotocol) · [Apache Protocols](https://httpd.apache.org/docs/2.4/mod/core.html#protocols) · [Python ALPN 接口](https://docs.python.org/3/library/ssl.html#ssl.SSLContext.set_alpn_protocols)

## 用实际的 HTTP 请求核对协商结果

```sh
curl -V
curl --noproxy "*" -sS --http2 --cacert .lab/tls.crt --resolve notes.test:18443:127.0.0.1 -o .lab/h2.html -w "%{http_version} %{http_code}" https://notes.test:18443/
curl --noproxy "*" -sS --http1.1 --cacert .lab/tls.crt --resolve notes.test:18443:127.0.0.1 -o .lab/h1.html -w "%{http_version} %{http_code}" https://notes.test:18443/
```

第一条输出的 `Features` 应包含 `HTTP2` 才能执行第二条。后两条分别打印 `2 200` 和 `1.1 200`，保存的文件都是同一主页。`--http2` 允许协商，因此应读取 `%{http_version}` 核对实际使用的协议。仅提供 HTTP/1.1 的 curl 仍可执行上一节的 Python 握手实验和这里的最后一条。 [Apache HTTP/2 指南](https://httpd.apache.org/docs/2.4/howto/http2.html) · [curl 实际 HTTP 版本字段](https://curl.se/docs/manpage.html#-w)

## 合上笔记再答

| 问题 | 用实验核对答案 |
| --- | --- |
| 给 `other.test` 手工添加 HTTP 头 `Host: notes.test` 能修复证书报错吗？ | 在第三条 curl 命令上添加 `-H "Host: notes.test"` 重试。证书校验仍先按 URL 名称进行。 |
| 看到 `TLSv1.3` 是否就能判断用了 HTTP/2？ | 同一客户端分别只提议 HTTP/1.1 和同时提议 h2，观察 TLS 版本和 ALPN 两列。 |
| 如何证明应用层也完成了一次 HTTP/2 请求？ | 查 curl 写出的实际协议 `2`、状态码 `200` 及保存的主页内容。 |
