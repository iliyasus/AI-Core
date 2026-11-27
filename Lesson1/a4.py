def calculate(a, b, op: str):
    if op.strip() == "+":
        return a + b
    elif op.strip() == "-":
        return a - b
    elif op.strip()  == "*":
        return a * b
    elif op.strip()  == "/":
        if b != 0:
            return a / b
        else:
            return "Ошибка: деление на ноль!"
    else:
        return "Ошибка: неизвестная операция!"

while True:
    first = input("Первое число: ")
    if first == "выход":
        print("Пока!")
        break

    a = float(first)
    op = input("Ваше действие (+, -, *, /): ")
    b = float(input("Второе число: "))

    result = calculate(a, b, op)
    print(f"Результат: {result}")