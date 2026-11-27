import re
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except AttributeError:
    pass


SUSPICIOUS_PHRASES = (
    "по некоторым данным",
    "возможно",
    "я думаю",
    "гарантированно",
    "100% достоверно",
)

SOURCE_PATTERN = re.compile(
    r"(?:https?://|www\.)[^\s]+|"
    r"\b[a-z0-9][a-z0-9._-]*\.(?:com|org|net|ru|io|edu|gov|invalid)\b",
    re.IGNORECASE,
)


def validate_ai_response(text):
    warnings = []
    checks = []
    score = 100

    if not text or not text.strip():
        checks.append("[WARNING] Текст пустой")
        warnings.append("Ответ пустой.")
        return {
            "checks": checks,
            "warnings": warnings,
            "score": 0,
            "status": "Ответ требует дополнительной проверки.",
        }

    checks.append("[OK] Текст не пустой")

    sentences = [sentence for sentence in re.split(r"[.!?]+", text) if sentence.strip()]
    if len(sentences) >= 3:
        checks.append("[OK] Количество предложений соответствует требованиям")
    else:
        checks.append("[WARNING] В ответе меньше 3 предложений")
        warnings.append("Ответ содержит меньше 3 предложений.")
        score -= 25

    normalized_text = text.casefold()
    for phrase in SUSPICIOUS_PHRASES:
        if phrase.casefold() in normalized_text:
            checks.append(f'[WARNING] Найдена фраза: "{phrase}"')
            warnings.append(f'Найдена подозрительная фраза: "{phrase}".')
            score -= 10

    source_match = SOURCE_PATTERN.search(text)
    if source_match:
        checks.append("[OK] В тексте есть упоминание источника")
        source = source_match.group(0).rstrip(".,;:)")
        if "fake" in source.casefold() or source.casefold() in {
            "example.com",
            "example.org",
            "example.net",
        } or source.casefold().endswith(".invalid"):
            checks.append("[WARNING] Обнаружен подозрительный источник")
            warnings.append(f'Источник выглядит подозрительно: "{source}".')
            score -= 20
    elif re.search(r"\bисточник\s*:", text, re.IGNORECASE):
        checks.append("[WARNING] Источник указан, но ссылка не распознана")
        warnings.append("Источник упомянут, но ссылка не распознана.")
        score -= 15
    else:
        checks.append("[WARNING] Упоминание источника не найдено")
        warnings.append("В тексте не найдено упоминание источника.")
        score -= 15

    score = max(0, score)
    status = (
        "Ответ требует дополнительной проверки."
        if warnings
        else "Базовые проверки пройдены; это не доказывает достоверность."
    )
    return {
        "checks": checks,
        "warnings": warnings,
        "score": score,
        "status": status,
    }


ai_text = """
Python был создан в 1991 году.

По некоторым данным, Python разработал Microsoft.

Python используется для разработки программ.

Источник: example_fake_source.com
"""

result = validate_ai_response(ai_text)

print("Проверка ответа ИИ:\n")
print("\n".join(result["checks"]))
print(f"\nИтог: {result['status']}")
print(f"Оценка качества: {result['score']}/100")
print("Оценка не является доказательством достоверности.")