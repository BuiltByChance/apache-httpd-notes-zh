# 09 一个代理入口如何分配给两个后端

在[第 04 章](04-proxy.md)，`/api/` 指向一个固定地址。服务部署两个实例后，客户端仍然可以只访问一个入口，由 Apache 为每次请求挑选成员。本章保持两个实例及其代码相同，通过回显中的端口识别实际收到请求的节点。

在仓库根目录运行 `python lab.py start`，在第二个终端进入相同目录做实验。以下使用默认端口，Windows PowerShell 5.1 请使用 `curl.exe`。

## 先直连，确定如何识别成员

```sh
curl -sS http://127.0.0.1:18081/echo
curl -sS http://127.0.0.1:18082/echo
```

两次请求的 `path` 都是 `/echo`，`forwarded_host` 都是 `null`。第一份 JSON 的 `host` 为 `127.0.0.1:18081`，第二份为 `127.0.0.1:18082`。`host` 来自后端收到的 HTTP `Host` 头。实验的 `ProxyPreserveHost Off` 让代理请求的这个头也反映目标成员地址，因此接下来可以继续用它辨认节点。 [Apache ProxyPreserveHost](https://httpd.apache.org/docs/2.4/mod/mod_proxy.html#proxypreservehost)

## 再经过 Apache，观察按请求数分配

```apache
<Proxy "balancer://review-pool">
    BalancerMember "http://127.0.0.1:${BACKEND_PORT}" loadfactor=1
    BalancerMember "http://127.0.0.1:${SECONDARY_PORT}" loadfactor=1
    ProxySet lbmethod=byrequests
</Proxy>

<Location "/pool/">
    ProxyPass "balancer://review-pool/"
    ProxyPassReverse "http://127.0.0.1:${BACKEND_PORT}/"
    ProxyPassReverse "http://127.0.0.1:${SECONDARY_PORT}/"
</Location>
```

`balancer://review-pool` 是 Apache 内部的成员组名。`BalancerMember` 把两个真实目标加入池中，`ProxyPass` 让 `/pool/echo` 进入这个池。`byrequests` 以请求数计算成员应承担的份额，两份 `loadfactor=1` 表示等权。在前端配置中，`mod_proxy_balancer` 管理成员，`mod_lbmethod_byrequests` 提供调度算法，`mod_proxy_http` 与选中的 HTTP 后端通信。 [实验配置](../labs/conf/balancing.conf) · [官方负载均衡示例](https://httpd.apache.org/docs/2.4/howto/reverse_proxy.html#clusters) · [按请求数调度](https://httpd.apache.org/docs/2.4/mod/mod_lbmethod_byrequests.html)

```sh
curl -sS "http://127.0.0.1:18080/pool/echo?sample=[1-6]"
```

curl 将 `[1-6]` 展开为六次 GET，均经过端口 `18080`。每份 JSON 的 `path` 仍是 `/echo`，`query` 从 `sample=1` 到 `sample=6`，`forwarded_host` 固定为 `127.0.0.1:18080`。汇总六个 `host` 时应看到 `18081` 和 `18082` 两种端口。第一次命中的成员取决于当时池的调度状态；实验检查两个健康成员都参与了服务。 [curl URL 展开](https://curl.se/docs/manpage.html#globbing) · [Apache 转发请求头](https://httpd.apache.org/docs/2.4/mod/mod_proxy.html#x-headers)

## 共用节点时，重定向也要保留入口

```sh
curl -sS -i http://127.0.0.1:18080/pool/jump
curl -sS -i http://127.0.0.1:18080/pool/jump
curl -sS -i http://127.0.0.1:18080/api/jump
```

三个请求都得到 302。前两次的 `Location` 应是 `http://127.0.0.1:18080/pool/echo?from=jump`，第三次的路径以 `/api/` 开头。第一个节点同时服务于两个入口，把 `ProxyPassReverse` 写在各自的 `<Location>` 中，可以让同一个后端重定向回到发起请求的入口。[ProxyPassReverse](https://httpd.apache.org/docs/2.4/mod/mod_proxy.html#proxypassreverse)

## 合上笔记再答

| 问题 | 参考答案 |
| --- | --- |
| 六个请求中，哪个字段能说明它们都来自同一代理入口？ | `forwarded_host` 保留客户端请求的主机和端口。与直连时的 `null` 对照。 |
| `18082` 返回了 `200`，怎样确认 Apache 也会把流量发到它？ | 直连只能证实节点可访问。经 `/pool/echo` 多次请求，检查响应中的 `host` 集合。 |
| 一个请求耗时十秒、另一个耗时十毫秒，`byrequests` 如何记账？ | 它们各算一次。相同的请求份额可以对应不同的 CPU 时间或耗时。 |

运行 `python lab.py check` 会逐个直连成员，再检查六次前端请求的后端地址、路径、查询串和转发头。 [自动检查](../labs/checks/balancing.py)
