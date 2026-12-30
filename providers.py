"""按服务隔离密钥、模型和 Chat Completions 参数。"""

import os
from dataclasses import dataclass

from openai import OpenAI

# provider -> 环境变量前缀、默认模型、兼容接口
PROVIDERS = {
    "openai": ("OPENAI", "", "https://api.openai.com/v1"),
    "deepseek": ("DEEPSEEK", "deepseek-flash", "https://api.deepseek.com"),
    "bailian": (
        "DASHSCOPE",
        "qwen-plus",
        "https://dashscope.aliyuncs.com/compatible-mode/v1",
    ),
}


@dataclass
class ModelClient:
    provider: str
    model: str
    sdk: OpenAI

    def call(self, messages, tools):
        opts = {"tool_choice": "required"}
        if self.provider == "deepseek":
            opts["extra_body"] = {"thinking": {"type": "disabled"}}
        else:
            opts["parallel_tool_calls"] = False
        if self.provider == "bailian":
            # 千问不保证 required 生效。调查时自主选择，复核时指定唯一函数。
            opts["tool_choice"] = "auto"
            if len(tools) == 1:
                opts["tool_choice"] = {
                    "type": "function",
                    "function": {"name": tools[0]["function"]["name"]},
                }
            opts["extra_body"] = {"enable_thinking": False}
        response = self.sdk.chat.completions.create(
            model=self.model, messages=messages, tools=tools, **opts
        )
        return response.choices[0].message


def client(provider=None, *, http_client=None):
    provider = (provider or os.getenv("LLM_PROVIDER") or "openai").strip().lower()
    if provider not in PROVIDERS:
        raise ValueError("LLM_PROVIDER 可选 " + "、".join(PROVIDERS))
    prefix, default_model, default_url = PROVIDERS[provider]
    key = os.getenv(prefix + "_API_KEY", "").strip()
    model = os.getenv(prefix + "_MODEL", "").strip() or default_model
    if not key or not model:
        missing = prefix + ("_API_KEY" if not key else "_MODEL")
        raise ValueError(
            f"{provider} 缺少 {missing}，请在 .env 中填写。无密钥可运行 demo 或 eval。"
        )
    sdk = OpenAI(
        api_key=key,
        base_url=os.getenv(prefix + "_BASE_URL", "").strip() or default_url,
        timeout=55,
        max_retries=1,
        http_client=http_client,
    )
    return ModelClient(provider, model, sdk)
