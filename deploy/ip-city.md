# 出发城市的 IP 估算

新建行程先使用用户明确指定的起点和常用出发地。未配置起点且启用自动定位时，首次进入首页就请求浏览器定位权限，同页不重复申请。定位失败再请求同源 `GET /api/map/ip-city`。缺失可信来源、地址不属于公网、未命中、缺库或库损坏时，页面保留手动输入。

## 安装与更新

数据库使用 [DB-IP IP to City Lite](https://db-ip.com/db/download/ip-to-city-lite) 的 MMDB 版，按 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 署名。页面在 IP 估计值旁提供 DB-IP 链接。城市名会做中文转换和直辖市归一。数据库独立于源码和用户行程归档，不随代码提交。

1. 从上述官方下载页获取当月 MMDB 压缩包及对应校验值。解压到目标目录的临时文件，对**解压后的文件**核对官方摘要。不要使用压缩包的摘要作比较。
2. 在服务虚拟环境用 `maxminddb.open_database` 确认类型为 `DBIP-City-Lite`，抽查 IPv4、IPv6 和无命中。不要在日志里写入用户 IP。
3. 线上默认文件为 `/opt/love-travel/geoip/dbip-city-lite.mmdb`，由 root 管理，服务只读。保留上版文件后在同一文件系统用原子重命名替换，下一次查询直接使用新版本。可用 `TRAVEL_IP_CITY_DB` 为本地独立验证指定路径。当前没有定时更新任务。
4. 保留 Nginx 配置中仅针对该路径的地址映射。应用只在回环代理连接上使用 Nginx 覆写的 `X-Travel-Client-IP`，禁止直接向公网暴露应用端口。接入额外 CDN 或代理时须重新验证可信来源。通过公网确认响应只包含 `city`，缓存头为 `private, no-store`，用户自填转发头无效。
