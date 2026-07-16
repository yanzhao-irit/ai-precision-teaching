"""
LLM 服务 · DeepSeek（OpenAI 兼容接口）
=====================================
用于智能出题。只需在 backend/.env 填入 DEEPSEEK_API_KEY 即可启用。

DeepSeek 提供 OpenAI 兼容的 /chat/completions 接口，故复用 openai SDK：
    base_url = https://api.deepseek.com
    model    = deepseek-chat
"""
from __future__ import annotations

import json

from app.core.config import settings

_QUESTION_TYPES = {"single_choice", "multiple_choice", "true_false"}


class LLMNotConfigured(RuntimeError):
    """DEEPSEEK_API_KEY 缺失或依赖未安装时抛出。"""


def _client():
    if not settings.DEEPSEEK_API_KEY:
        raise LLMNotConfigured(
            "DEEPSEEK_API_KEY 未配置：请在 backend/.env 填入密钥后重启后端。"
        )
    try:
        from openai import AsyncOpenAI
    except ImportError as e:  # pragma: no cover
        raise LLMNotConfigured("缺少依赖 openai：请运行 pip install openai") from e
    return AsyncOpenAI(
        api_key=settings.DEEPSEEK_API_KEY,
        base_url=settings.DEEPSEEK_BASE_URL,
    )


_SYSTEM = """你是一位人工智能课程的资深命题专家。
根据给定的知识点，生成高质量的练习题，用于学生做错题后的针对性巩固。

严格要求：
- 题型仅限单选题(single_choice)或判断题(true_false)。
- 单选题必须恰好 4 个选项，且只有一个正确答案。
- 判断题的 options 固定为 ["正确","错误"]，correct_answer 为 "正确" 或 "错误"。
- correct_answer 必须与某个选项的完整文本一致。
- 每题必须给出清晰的解析(explanation)。
- difficulty 取值 1(易) / 3(中) / 5(难)。
- 只输出如下结构的 JSON，不要输出任何多余文字或 Markdown：

{
  "questions": [
    {
      "type": "single_choice",
      "stem": "题干……",
      "options": ["选项A","选项B","选项C","选项D"],
      "correct_answer": "正确选项的完整文本",
      "explanation": "解析……",
      "difficulty": 3
    }
  ]
}
"""


async def generate_questions(
    kp_label: str, count: int, difficulty: int, lang: str = "zh"
) -> list[dict]:
    """调用 DeepSeek 生成练习题，返回规范化后的题目列表。"""
    client = _client()
    lang_hint = "请用中文出题。" if lang == "zh" else "Write the questions in English."
    user = (
        f"知识点：{kp_label}\n"
        f"请生成 {count} 道难度为 {difficulty} 的练习题。{lang_hint}\n"
        f"只输出 JSON。"
    )

    resp = await client.chat.completions.create(
        model=settings.DEEPSEEK_MODEL,
        messages=[
            {"role": "system", "content": _SYSTEM},
            {"role": "user", "content": user},
        ],
        response_format={"type": "json_object"},
        temperature=1.0,
        max_tokens=4000,
    )

    raw = resp.choices[0].message.content or "{}"
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []

    items = data.get("questions", []) if isinstance(data, dict) else []
    out: list[dict] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        qtype = it.get("type")
        if qtype not in _QUESTION_TYPES:
            qtype = "single_choice"
        opts = it.get("options") or []
        if qtype == "true_false" and not opts:
            opts = ["正确", "错误"]
        stem = (it.get("stem") or "").strip()
        if not stem:
            continue
        out.append({
            "type": qtype,
            "stem": stem,
            "options": [str(o).strip() for o in opts if str(o).strip()],
            "correct_answer": str(it.get("correct_answer") or "").strip(),
            "explanation": (it.get("explanation") or "").strip(),
            "difficulty": int(it.get("difficulty") or difficulty),
        })
    return out


_MAP_SYSTEM = """你是知识点标准化专家。
给定一批『原始知识点名称』（来自导入的题库，命名不规范）和一份『官方知识图谱标准知识点清单』，
为每个原始名称找出语义最接近的官方标准名称。

规则：
- 目标名称只能从官方清单中原样选取，不得改写。
- 若没有任何足够接近的官方知识点，返回 null。
- 严格输出如下 JSON，不要输出多余文字：
{"mapping": {"原始名称1": "官方名称 或 null", "原始名称2": "..."}}
"""


async def map_labels_to_kg(raw_labels: list[str], kg_labels: list[str]) -> dict[str, str | None]:
    """把一批原始知识点名称映射到官方图谱的标准名称（不匹配则 None）。"""
    if not raw_labels or not kg_labels:
        return {}
    client = _client()
    catalog = "\n".join(f"- {l}" for l in kg_labels)
    user = (
        f"官方标准知识点清单：\n{catalog}\n\n"
        f"需要映射的原始名称（JSON 数组）：\n{json.dumps(raw_labels, ensure_ascii=False)}\n\n"
        "只输出 JSON。"
    )
    resp = await client.chat.completions.create(
        model=settings.DEEPSEEK_MODEL,
        messages=[
            {"role": "system", "content": _MAP_SYSTEM},
            {"role": "user", "content": user},
        ],
        response_format={"type": "json_object"},
        temperature=0.2,
        max_tokens=3000,
    )
    try:
        data = json.loads(resp.choices[0].message.content or "{}")
    except json.JSONDecodeError:
        return {}
    m = data.get("mapping", {}) if isinstance(data, dict) else {}
    kgset = set(kg_labels)
    return {
        label: (m.get(label) if isinstance(m.get(label), str) and m.get(label) in kgset else None)
        for label in raw_labels
    }
