import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except AttributeError:
    pass

facts = {
    "python": "Python создан Гвидо ван Россумом",
    "html": "HTML является языком разметки",
    "cpu": "CPU выполняет вычисления",
    "ram": "RAM является энергозависимой памятью",
}

ai_answer = [
    "Python создан Гвидо ван Россумом",
    "HTML является языком программирования",
    "CPU выполняет вычисления",
    "RAM является постоянной памятью",
]

verified = 0
warnings_count = 0

for statement in ai_answer:
    if statement.lower() in [fact.lower() for fact in facts.values()]:
        print(f"[OK] {statement}")
        verified += 1
    else:
        print(f"[WARNING] {statement}")
        print("Причина: утверждение не совпадает с базой знаний.")
        warnings_count += 1

print(f"\nВсего проверено: {len(ai_answer)}")
print(f"Подтверждено: {verified}")
print(f"Требуют проверки: {warnings_count}")

percent = (verified / len(ai_answer)) * 100 if ai_answer else 0
print(f"Процент совпадений с базой: {percent:.2f}%")
