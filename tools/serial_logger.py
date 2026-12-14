import serial
from datetime import datetime

# 改成 Arduino IDE 中显示的端口，例如 COM3
PORT = "COM9"
BAUD = 9600

filename = datetime.now().strftime("stability_%Y%m%d_%H%M%S.txt")

print(f"正在连接 {PORT}...")
print(f"数据将保存到：{filename}")
print("测试期间保持窗口打开。按 Ctrl+C 停止记录。")

with serial.Serial(PORT, BAUD, timeout=1) as ser:
    with open(filename, "w", encoding="utf-8") as f:
        try:
            while True:
                line = ser.readline().decode("utf-8", errors="replace").rstrip()

                if line:
                    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    record = f"[{timestamp}] {line}"

                    print(record)
                    f.write(record + "\n")
                    f.flush()

        except KeyboardInterrupt:
            print("\n已停止记录，文件已保存。")