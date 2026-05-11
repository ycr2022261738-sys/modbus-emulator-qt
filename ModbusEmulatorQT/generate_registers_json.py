import json


def main():
    print("=== 生成寄存器 JSON 文件 ===")

    registers_type = [
        "coils",
        "discrete_inputs",
        "holding_registers",
        "input_registers",
    ]

    print(f"\n1,coils")
    print("2,discrete_inputs")
    print("3,holding_registers")
    print(f"4,input_registers\n")

    reg_type = input("请输入寄存器类型(输入对应的数字)：").strip()
    if not reg_type:
        print("类型不能为空！")
        return

    try:
        start = int(input("请输入起始地址 (整数): ").strip())
        end = int(input("请输入结束地址 (整数): ").strip())
    except ValueError:
        print("地址必须为整数！")
        return

    if start > end:
        print("起始地址不能大于结束地址！")
        return

    output = f"{registers_type[int(reg_type)-1]}.json"

    registers_dict = {}
    for addr in range(start, end + 1):
        registers_dict[str(addr)] = addr

    data = {registers_type[int(reg_type) - 1]: registers_dict}

    with open(output, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4)

    print(
        f"\n已生成 {len(registers_dict)} 个寄存器，类型为 '{reg_type}'，保存至 {output}"
    )


if __name__ == "__main__":
    main()
