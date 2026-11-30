# 在 VS Code 中调试 Design Agent

1. 打开仓库根目录，安装依赖以及 Microsoft 的 **Python** 和 **Python Debugger** 扩展。
2. 配好根目录 `.env`，确认 Docker 正在运行。注释放在单独一行，因为 VS Code
   的 Python 调试器会把行尾注释当作值的一部分。
3. 选择 **Design Agent: Serve**，按 **F5**。启动日志显示在 **Debug Console**。
   HTTP API 和 A2A 使用同一端口，默认是 `127.0.0.1:8080`。飞书和 Slack 凭证齐全时，
   对应的 Bot 一起启动。
4. **Shift+F5** 停止调试。飞书调试继续使用 `workspace/feishu`，以便保留已有会话。

`ARC: A2A Test Client` 单独启动测试界面，默认端口为 `8099`。启动 Agent 后，可用
`http://127.0.0.1:8080/.well-known/agent-card.json` 检查 A2A Agent Card。

也可以在终端运行 `uv run design-agent serve`。单独调试 Bot 时，仍可运行
`uv run design-agent slack` 或 `uv run design-agent feishu`。同一个 Bot 应只运行一个消费者。
