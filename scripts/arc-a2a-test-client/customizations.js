(() => {
  const find = (id) => document.getElementById(id);
  const fields = find("custom-fields");
  const status = find("custom-status");
  let busy = false;

  async function request(path = "", method = "GET", payload) {
    const headers = { "X-ARC-Request": "1" };
    const isFile = payload instanceof FormData;
    if (payload && !isFile) headers["Content-Type"] = "application/json";
    const response = await fetch(`/api/customizations${path}`, {
      method,
      headers,
      body: isFile ? payload : payload && JSON.stringify(payload),
    });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(typeof data.detail === "string" ? data.detail : `请求失败（HTTP ${response.status}）`);
    }
    return data;
  }

  function showStatus(data) {
    status.textContent = data.restart_required
      ? "请重启 Agent 进程使配置生效。"
      : "已读取磁盘配置。";
  }

  function render(data) {
    showStatus(data);
    find("custom-model-fields").hidden = !data.model;
    if (data.model) {
      find("custom-model-id").value = data.model.model;
      find("custom-model-url").value = data.model.base_url ?? "";
    }
    find("custom-prompt").value = data.prompt;
    find("custom-prompt-reset").disabled = !data.prompt;
    find("custom-mcp").value = data.mcp;
    find("custom-mcp-reset").disabled = !data.mcp;
    find("custom-skill-list").replaceChildren(...data.skills.map((skill) => {
      const item = document.createElement("li");
      item.textContent = skill.description ? `${skill.name} · ${skill.description} ` : `${skill.name} `;
      if (!skill.editable) {
        item.append("（只读）");
        return item;
      }
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "secondary compact";
      remove.textContent = "删除";
      remove.setAttribute("aria-label", `删除 ${skill.name}`);
      remove.addEventListener("click", () => {
        if (window.confirm(`删除 ${skill.name}？重启 Agent 后生效。`)) {
          run(() => request(`/skills/${encodeURIComponent(skill.name)}`, "DELETE"));
        }
      });
      item.append(remove);
      return item;
    }));
    fields.hidden = false;
  }

  async function run(update) {
    if (busy) return;
    busy = true;
    let committed = false;
    try {
      if (update) {
        const result = await update();
        committed = true;
        showStatus(result);
      }
      render(await request());
    } catch (error) {
      status.textContent = committed
        ? `${status.textContent} 刷新失败：${error.message}`
        : error.message;
    } finally {
      busy = false;
    }
  }

  find("custom-load").addEventListener("click", () => run());
  find("custom-model-form").addEventListener("submit", (event) => {
    event.preventDefault();
    const key = find("custom-model-key");
    run(async () => {
      const result = await request("/model", "PUT", {
        model: find("custom-model-id").value.trim(),
        base_url: find("custom-model-url").value.trim() || null,
        api_key: key.value,
      });
      key.value = "";
      return result;
    });
  });
  find("custom-prompt-save").addEventListener("click", () =>
    run(() => request("/prompt", "PUT", { text: find("custom-prompt").value })));
  find("custom-prompt-reset").addEventListener("click", () => {
    if (window.confirm("清空 instructions.md？重启 Agent 后生效。")) {
      run(() => request("/prompt", "DELETE"));
    }
  });
  find("custom-mcp-save").addEventListener("click", () =>
    run(() => request("/mcp", "PUT", { text: find("custom-mcp").value })));
  find("custom-mcp-reset").addEventListener("click", () => {
    if (window.confirm("删除 MCP 配置？重启 Agent 后生效。")) {
      run(() => request("/mcp", "DELETE"));
    }
  });
  find("custom-skill-form").addEventListener("submit", (event) => {
    event.preventDefault();
    const name = encodeURIComponent(find("custom-skill-name").value);
    const payload = new FormData();
    payload.append("file", find("custom-skill-file").files[0]);
    run(async () => {
      const result = await request(`/skills/${name}`, "PUT", payload);
      event.target.reset();
      return result;
    });
  });
})();
