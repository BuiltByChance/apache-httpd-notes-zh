# 04 · 反向代理：后端究竟收到了什么

同一个应用有两个入口。客户端访问 Apache 的 `127.0.0.1:18080/api/`，Apache 再连接 Python 后端的 `127.0.0.1:18081/`。用两个端口分别观察同一请求，可以定位路径、主机名和重定向在哪一段发生变化。[Apache 反向代理指南](https://httpd.apache.org/docs/2.4/howto/reverse_proxy.html#simple)

在第一个终端从仓库根目录运行 `python lab.py start`，在第二个终端回到仓库根目录执行以下请求。下文使用原生 curl，Windows PowerShell 5.1 请用 `curl.exe`。[代理配置](../labs/conf/proxy.conf) · [后端处理代码](../labs/backend.py)

## 1. 用请求路径核对 ProxyPass 的两端

```apache
ProxyRequests Off
<Location "/api/">
    ProxyPass        "http://127.0.0.1:${BACKEND_PORT}/"
    ProxyPassReverse "http://127.0.0.1:${BACKEND_PORT}/"
</Location>
```

`mod_proxy` 提供代理能力，`mod_proxy_http` 负责 HTTP 后端连接。这里 `ProxyRequests Off` 关闭正向代理，反向代理的目的地由 `ProxyPass` 固定。在 `<Location>` 中，Apache 用目标 URL 的路径替换已匹配的入口前缀，再拼接剩余部分。入口和目标两端的尾斜杠应成对出现。响应头改写也限定在同一入口，便于不同公开路径共用一个后端。[ProxyRequests](https://httpd.apache.org/docs/2.4/mod/mod_proxy.html#proxyrequests) · [ProxyPass](https://httpd.apache.org/docs/2.4/mod/mod_proxy.html#proxypass)

```sh
curl -sS "http://127.0.0.1:18081/echo?topic=proxy"
curl -sS "http://127.0.0.1:18080/api/echo?topic=proxy"
```

两次回显都包含 `"path": "/echo"` 和 `"query": "topic=proxy"`。第一条给出应用原本接受的路径，第二条证明 Apache 去掉了外部前缀，同时把查询参数交给应用。如果后端自己的路由是 `/v1/echo`，代理目标 URL 应以 `/v1/` 结尾。

## 2. 区分后端 Host、入口 Host 与客户端地址

```apache
ProxyPreserveHost Off
ProxyAddHeaders On
```

```sh
curl -sS -H "Host: notes.test:18080" "http://127.0.0.1:18080/api/echo?topic=proxy"
```

默认端口下的预期字段如下。可以用上节第一条直连命令作对照，直连时两个 `forwarded_` 字段均为 `null`。

| 后端回显 | 经 Apache 的值 | 值的来源 |
| --- | --- | --- |
| `host` | `127.0.0.1:18081` | Apache 按目标 URL 为后端连接设置的 Host |
| `forwarded_host` | `notes.test:18080` | `X-Forwarded-Host` 携带的入口 Host |
| `forwarded_for` | `127.0.0.1` | `X-Forwarded-For` 中 Apache 记录的客户端地址 |

应用生成绝对链接时要明确采用哪个主机名。处理客户端地址时还要知道请求经过哪些可信代理。转发头可以含多个逗号分隔的值，表中只有一跳，是本实验拓扑的结果。[ProxyPreserveHost](https://httpd.apache.org/docs/2.4/mod/mod_proxy.html#proxypreservehost) · [反向代理的请求头](https://httpd.apache.org/docs/2.4/mod/mod_proxy.html#x-headers)

## 3. 对照重定向的两份 Location

后端 `/jump` 返回 302，并将自己的绝对 URL 写入 `Location`。`ProxyPassReverse` 在响应返回时按映射调整匹配的 `Location` 等响应头。这项指令的作用范围是特定响应头，HTML 或 JSON 正文里嵌入的绝对 URL 仍由应用处理。[ProxyPassReverse](https://httpd.apache.org/docs/2.4/mod/mod_proxy.html#proxypassreverse)

```sh
curl -i "http://127.0.0.1:18081/jump"
curl -i "http://127.0.0.1:18080/api/jump"
curl -sSL "http://127.0.0.1:18080/api/jump"
```

前两条都得到 302。直连的 `Location` 是 `http://127.0.0.1:18081/echo?from=jump`，经 Apache 的值是 `http://127.0.0.1:18080/api/echo?from=jump`。第三条加 `-L` 跟随跳转，应用回显 `"query": "from=jump"`。排查浏览器跳到内部地址的问题时，先保留原始 302，比较协议、主机、端口和路径前缀。

## 合上笔记再答

1. 对外请求成功，应用日志里却找不到 `/api/echo`，应该再查哪个路径？
2. 上游路由依赖入口域名，默认设置下它能从哪个字段观察该域名？
3. 客户端能拿到第一个 302，却在跟随后直连了后端端口，应查哪一行配置？

<details>
<summary>核对答案</summary>

1. 查 `/echo`。入口前缀 `/api/` 被替换为后端的 `/`。
2. 查 `X-Forwarded-Host`。本例的后端 `Host` 是 `127.0.0.1:18081`。
3. 查 `ProxyPassReverse` 的目标前缀能否匹配后端实际返回的绝对 `Location`。

</details>

用 `python lab.py check` 核对路径、转发头和两份 Location。全套实验结束后运行 `python lab.py stop`。
