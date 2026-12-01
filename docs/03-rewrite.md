# 03 · 链接迁移、内部改写与查询串

同一份章节手稿位于 `/library/chapter-7.txt`。编辑希望旧链接能指向新地址，读者又希望用简短的 `/read/7` 直接阅读。判断这两种需求的第一步是问：客户端是否需要再次请求？抓住**首个响应**的状态码、`Location` 和正文，就能看清区别。

按 [README](../README.md) 启动实验。本章命令均使用默认 HTTP 端口。Windows PowerShell 可使用 `curl.exe`。所有规则都放在主站的虚拟主机上下文。[完整实验配置](../labs/conf/rewrite.conf)

## 旧链接返回新地址

`mod_alias` 的 `Redirect` 适合固定路径迁移。下面的配置告诉客户端章节地址已永久迁移。第一次获取旧地址时，要先看 HTTP 响应头；再用 `-L` 观察跟随重定向后的结果。[Redirect](https://httpd.apache.org/docs/2.4/mod/mod_alias.html#redirect)

```apache
Redirect 301 "/old-guide" "/library/chapter-7.txt"
```

```sh
curl -i http://127.0.0.1:18080/old-guide
curl -sS -L -w "\nHTTP %{http_code}, redirects %{num_redirects}\n" http://127.0.0.1:18080/old-guide
```

第一次收到 `301`，`Location` 指向 `/library/chapter-7.txt`。第二条跟随一次跳转，显示正文 `apache-notes-chapter-7` 和 `HTTP 200, redirects 1`。

## 保留读者输入的 URL

`mod_rewrite` 可以从短地址提取章节号。`^/read/([0-9]+)$` 匹配完整的数字章节路径，`$1` 是捕获的章节号。在虚拟主机中，规则匹配的是带前导斜杠的 URL 路径，查询串独立处理。`[PT]` 将改写结果交回 URL 映射阶段，所以第二章的 `Alias /library/` 能继续定位文件。[RewriteRule 的匹配范围](https://httpd.apache.org/docs/2.4/mod/mod_rewrite.html#rewriterule) · [PT 标志](https://httpd.apache.org/docs/2.4/rewrite/flags.html#flag_pt)

```apache
RewriteEngine On
RewriteRule "^/read/([0-9]+)$" "/library/chapter-$1.txt" [PT]
```

```sh
curl -i http://127.0.0.1:18080/read/7
curl -i http://127.0.0.1:18080/read/99
```

`/read/7` 的首个响应就是 `200` 和章节正文，响应头中没有 `Location`。把章节号换成 `99`，路径仍符合规则，但实验中缺少对应文件，最终得到 `404`。规则匹配成功只说明 Apache 知道去哪里找。

## 让查询串的处理可以直接观察

旧客户端请求 `?lang=zh`，新入口希望附上 `edition=web`。这组实验统一返回临时重定向 `302`，用 `Location` 把服务端生成的参数展示出来。`L` 结束本轮规则处理。替换目标自带查询串时，默认值会替换原查询串，`QSA` 会把两组参数合并。目标没有查询串时，原参数默认沿用，`QSD` 可以显式清除它们。[QSA](https://httpd.apache.org/docs/2.4/rewrite/flags.html#flag_qsa) · [QSD](https://httpd.apache.org/docs/2.4/rewrite/flags.html#flag_qsd) · [R 与 L](https://httpd.apache.org/docs/2.4/rewrite/flags.html#flag_r)

```apache
RewriteRule "^/lookup/([0-9]+)$" "/library/chapter-$1.txt?edition=web" [R=302,QSA,L]
RewriteRule "^/replace/([0-9]+)$" "/library/chapter-$1.txt?edition=web" [R=302,L]
RewriteRule "^/keep/([0-9]+)$" "/library/chapter-$1.txt" [R=302,L]
RewriteRule "^/clean/([0-9]+)$" "/library/chapter-$1.txt" [R=302,QSD,L]
```

```sh
curl -i "http://127.0.0.1:18080/lookup/7?lang=zh"
curl -i "http://127.0.0.1:18080/replace/7?lang=zh"
curl -i "http://127.0.0.1:18080/keep/7?lang=zh"
curl -i "http://127.0.0.1:18080/clean/7?lang=zh"
```

| 入口 | 首个响应 | 在 `Location` 中检查 |
| --- | --- | --- |
| `/lookup/7` | `302` | 同时包含 `edition=web` 和 `lang=zh` |
| `/replace/7` | `302` | 查询串只有 `edition=web` |
| `/keep/7` | `302` | 查询串沿用 `lang=zh` |
| `/clean/7` | `302` | 路径以 `/library/chapter-7.txt` 结束，查询串为空 |

## 复习

1. 只查看跟随跳转后的正文，能区分 `/old-guide` 和 `/read/7` 吗？怎样验证？
2. 先预测 `/lookup/7?lang=en`、`/replace/7?lang=en` 分别生成哪些参数，再重复上面的请求。
3. 为什么写 `RewriteRule "^/lookup/([0-9]+)$" ...` 也能匹配带 `?lang=zh` 的请求？

<details>
<summary>核对答案</summary>

1. 两个入口都可以得到同一份正文。分别用 `curl -i` 观察首个响应，旧地址给出 301 和目标地址，短地址直接给出 200。
2. 前者同时保留 `lang=en` 和 `edition=web`。后者只留下 `edition=web`。
3. Apache 在此上下文用 URL 路径匹配正则，查询串的保留、替换或合并由后续规则配置决定。

</details>
