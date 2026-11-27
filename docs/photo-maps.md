# 城市与静态地图

0.8.0：Google Maps / 高德两种服务可选，默认不启用，真实验证优先Google。入口为 `photo_maps.py`、`web/maps.js`，与GPS本地缓存及XMP编辑独立。SQLite仍为schema8，无照片索引迁移；安装器和容器试验包复制新模块，但地图Key不随包发布。

## 调用与鉴权

- GET api/map-settings：owner鉴权，仅返回provider、enabled、show_map、key_configured、revision，不返回Key。读取/保存不访问供应商。
- POST api/map-settings：沿用owner、Origin、JSON与请求大小校验。提交revision、provider（google/amap）、enabled、show_map、key。key=null仅保留同一服务既有值，空字符串清除；启用必须有Key。原子写data/map-settings.json；并发旧revision拒绝。
- GET api/photo-place/<id>：仅详情打开且GPS ready时由前端发起；后台再次验证照片与GPS，Google用WGS84，高德先经官方接口转换。返回城市label、provider/attribution、同供应商外链、同源map_url；城市查询失败仍可返回地图ticket。设置关闭不请求供应商。
- GET api/photo-map/<id>?ticket=...：owner鉴权、180秒一次性随机ticket、照片ID/size/mtime及设置revision绑定。只请求固定供应商静态图端点，限制响应类型、签名字节与2MiB大小。响应no-store，地址/Key不进浏览器。HEAD不触发外部查询。

Google API：maps.googleapis.com/maps/api/geocode/json（zh-CN）和/maps/api/staticmap（400×260，scale2，单个标记）。高德：restapi.amap.com/v3/assistant/coordinate/convert（coordsys=gps）、/v3/geocode/regeo（base）、/v3/staticmap。任意URL代理、HTTP跳转、第三方返回错误原文均不透传。工具只发送坐标及必要Key/显示参数，不发送原照片内容或本地路径。

最多2个并发，3次/秒、60次/分钟；8秒socket超时，JSON响应256KiB。限制包括坐标转换、城市和地图请求；快速切换可能看到限流提示。相同坐标的同时JSON查询合并，完成后清除结果，不用内存缓存替代未来调用。地图ticket最多64条，地址/地图无持久缓存；GPS本地缓存仍按原有规则工作。

## 前端行为

照片墙、相册、扫描、大图但详情关闭、设置保存均不调用供应商。详情打开并取得GPS后异步调用photo-place，再加载同源地图。关闭/换图abort客户端请求并隔离旧响应，已开始的后台外部请求无法撤回。关闭在线查询/更换Key使旧请求与ticket失效。地图有独立失败提示与手动重试，无自动重试循环；当前HTTP图片失败提示不区分网络、权限与额度，需检查服务商控制台。详情始终可编辑XMP。

城市按国家、省州、城市/可用行政级别组成；直辖市city为空时保留省级名称，重复地名去重。不能保证中文名称齐全或城市边界精度。不猜国家自动切换服务，不把Google城市与高德地图组合。Google文本归属保留“Google Maps”，不遮盖图片自带标识。现有CSP保持仅本站，未加入第三方脚本或iframe。

## 验证与边界

test_maps.py覆盖设置CAS/Key隐藏、换服务/清除、关闭与GPS pending无请求、国家城市解析、坐标转换、地址不落盘、ticket绑定/失效/单次使用、固定host/类型/错误脱敏、限流、并发合并、owner/Origin/HEAD；test_maps.mjs覆盖只有打开详情才请求、迟到响应与取消、设置保留/删除Key、错误手动重试、同源图片。页面验证使用隔离示例图库、明确标注的模拟城市和测试地图，不是第三方真实调用验收。

Google开通流程：[设置](https://developers.google.com/maps/documentation/geocoding/get-api-key)、[静态地图](https://developers.google.com/maps/documentation/maps-static/overview)、[地理编码数据使用](https://developers.google.com/maps/documentation/geocoding/policies)、[服务专项条款](https://cloud.google.com/maps-platform/terms/maps-service-terms)。当前专项条款对照片关联数据存在有条件的缓存条款；本版选择不持久化供应商内容，不把其他产品/SDK的许可推导为可自由导出到XMP。部署者仍需按自己账号/地区和服务条款使用。高德：[坐标转换](https://lbs.amap.com/api/webservice/guide/api/convert)、[逆地理编码](https://lbs.amap.com/api/webservice/guide/api/georegeo)、[静态地图](https://lbs.amap.com/api/webservice/guide/api/staticmaps)。
