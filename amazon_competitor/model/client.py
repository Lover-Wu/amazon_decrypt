"""Load a user-supplied OpenAI-compatible endpoint."""

import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

from dotenv import dotenv_values
from openai import APIConnectionError, APIStatusError, APITimeoutError, OpenAI, OpenAIError


PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = PROJECT_ROOT / "config" / ".env"
PREVIOUS_ENV_FILE = PROJECT_ROOT / "InfoCrawler-main" / ".env"
SETTING_NAMES = ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL")


class ModelError(RuntimeError):
    """A user-facing model error that omits API credentials and response bodies."""

    def __init__(self, message, *, retryable=False):
        super().__init__(message)
        self.retryable = retryable


class ModelClient:
    def __init__(self, base_url, api_key, model, *, timeout=45):
        self.model = model
        self.client = OpenAI(base_url=base_url, api_key=api_key, timeout=timeout, max_retries=0)

    @classmethod
    def from_environment(cls, path=None, *, required=True, timeout=45):
        if path is None:
            path = ENV_FILE if ENV_FILE.is_file() else PREVIOUS_ENV_FILE
        file_values = dotenv_values(path, interpolate=False)
        values = [(os.getenv(name, file_values.get(name)) or "").strip() for name in SETTING_NAMES]
        if not required and not any(values):
            return None
        missing = [name for name, value in zip(SETTING_NAMES, values) if not value]
        if missing:
            raise ModelError(f"请在 config/.env 配置 {'、'.join(missing)}")
        base_url, api_key, model = values
        try:
            url = urlsplit(base_url)
            valid = url.scheme in {"http", "https"} and url.hostname and not (
                url.username or url.password or url.query or url.fragment
            )
        except ValueError:
            valid = False
        if not valid:
            raise ModelError("LLM_BASE_URL 必须是 HTTP(S) API 基础地址")
        return cls(base_url, api_key, model, timeout=timeout)

    def complete(self, instruction, content):
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": instruction},
                    {"role": "user", "content": content},
                ],
            )
        except APITimeoutError:
            raise ModelError("模型请求超时", retryable=True) from None
        except APIConnectionError:
            raise ModelError("无法连接已配置的模型接口", retryable=True) from None
        except APIStatusError as exc:
            raise ModelError(
                f"模型接口返回 HTTP {exc.status_code}",
                retryable=exc.status_code in {408, 429} or exc.status_code >= 500,
            ) from None
        except OpenAIError:
            raise ModelError("模型接口调用失败") from None
        text = response.choices[0].message.content if response.choices else None
        if not isinstance(text, str) or not text.strip():
            raise ModelError("模型未返回文本", retryable=True)
        return text

    def complete_json(self, instruction, data):
        text = self.complete(instruction, json.dumps(data, ensure_ascii=False)).strip()
        fenced = re.fullmatch(r"\x60{3}(?:json)?\s*(.*?)\s*\x60{3}", text, re.IGNORECASE | re.DOTALL)
        try:
            result = json.loads(fenced[1] if fenced else text)
        except ValueError:
            raise ModelError("模型返回的内容无法解析为 JSON", retryable=True) from None
        if not isinstance(result, dict):
            raise ModelError("模型返回的内容不是 JSON 对象", retryable=True)
        return result
