# Agent 实例 Web API 接入指南

同一个环境可以运行两个同名、同版本、同镜像的 Agent。每个实例用可独立访问的 HTTP(S) 源地址（协议、主机和端口）注册自己的 A2A 运行端点，并使用独立的可写配置。

多个副本共用同一版本的 Agent Card。Portal 从所选实例的运行端点取得 Web API 地址，因此 Card 可使用所有副本共用的稳定地址。注册要求见 [A2A 与 Nacos 接入指南](a2a-nacos.md#4-议题-bnacos-账号与-agent-定义)。

## 同源路径约定

例如实例在 Nacos AI Registry 登记的 A2A 运行地址是 `https://agent-b.example:8443/rpc/a2a`，门户使用同一源地址的以下路径。

| 路径 | 用途 |
| --- | --- |
| `/openapi.json` | OpenAPI 3 JSON，供门户生成表单。 |
| `/docs` | 可选的 Swagger UI。 |
| `/web_console` | 可选的应用控制台，例如聊天界面。 |

只需在 Nacos 注册 A2A 运行端点。Web 路径由门户按约定拼接，应用可以按需提供。门户打开 Web API 面板时尝试读取 `/openapi.json`。入口是否可用由实例实际提供的路由决定。

如果用网关转发，给每个可单独管理的实例分配独立主机名或端口。两个端点只靠同一源地址下的不同 A2A 路径区分时，门户无法确定根路径上的 API 属于哪一个实例。门户只向配置已授权且唯一对应健康运行端点的源地址发送请求。

验收时，在 Portal 分别打开同名同版本的两个实例。从 A 的 Web API 修改一项可恢复的设置，再回读 A 和 B，确认 A 保存了新值、B 保持原值。

## 编写表单可用的 OpenAPI

- 用 `tags` 分组，用 `summary` 和 `description` 说明管理员能做什么。建议给操作写唯一且稳定的 `operationId`，便于门户配置操作权限和凭证。
- 用 schema 描述路径和查询参数、JSON 请求体或 multipart 文件表单。门户支持必填字段、默认值、枚举、长文本、嵌套 JSON 和文件控件。JSON 和文本响应直接展示。提供本地 components 引用，操作及 requestBody 使用内联定义。
- 门户检查管理员会话、目标实例和允许调用的操作，然后按文档里的相对路径发起请求。实例负责参数校验和响应脱敏。用开发文档说明当前值如何读取、保存后何时生效，以及需要重启时怎样操作。

## Agent 配置接口设计参考

有这些需求的 Agent 可以参考 Design Agent 的 [自托管 API 文档](customization.md#self-hosted-management-api)。路径、参数和能力范围由各应用自行决定。

| 能力 | 设计参考 |
| --- | --- |
| 指令 | 用完整 Markdown 读取和替换指令。 |
| MCP | 读写完整 TOML 文本。保存前解析校验，失败时保留原文件。 |
| 技能 | 列出已有技能，用 multipart 表单上传 ZIP。 |
| 模型 | 读取模型标识和服务地址。API key 只允许写入，从读取响应中省略。 |

## Design Agent 部署示例

`DESIGN_AGENT_A2A_INSTANCE_URL` 是当前进程对外可达的源地址，用于在 Nacos 登记这个实例。
同名同版本副本可把 `DESIGN_AGENT_NACOS_AGENT_CARD_URL` 设为同一个可供 A2A 客户端调用的共享入口，例如统一网关。
两个值都省略 `/a2a`，程序会自动附加。共享地址留空时，Card 使用当前实例地址。
Design Agent 提供 `/openapi.json` 和 `/docs`。

| 设置 | A | B |
| --- | --- | --- |
| DESIGN_AGENT_A2A_INSTANCE_URL | http://agent-a.example:8080 | http://agent-b.example:8080 |
| DESIGN_AGENT_NACOS_AGENT_CARD_URL | https://agent.example.com | https://agent.example.com |

旧部署中的 `DESIGN_AGENT_A2A_URL` 和 `DESIGN_AGENT_NACOS_CARD_URL` 仍可读取。更新部署配置时可以换成表中的新名称。

通过门户调用时，管理员权限由门户检查。可信局域网也可以直接调用 `/api/customizations` 和 `/admin/customizations`，部署时通过私网或网关限制不受信任的客户端。门户配置中为这些接口填写的旧凭据可以移除。各实例使用自己的项目目录或容器文件系统，按需通过各自的卷持久化配置。
