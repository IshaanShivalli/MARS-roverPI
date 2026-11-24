
import serial
import time

# Arduino USB serial configuration
ARDUINO_PORT = "/dev/ttyACM0"
BAUD_RATE = 115200

arduino = None

def connect_arduino():
    global arduino

    try:
        arduino = serial.Serial(
            port=ARDUINO_PORT,
            baudrate=BAUD_RATE,
            timeout=1
        )

        # UNO resets when the serial connection opens
        time.sleep(2)

        arduino.reset_input_buffer()

        print("Connected to Arduino UNO!")
        print("Port:", ARDUINO_PORT)
        print("Baud rate:", BAUD_RATE)

        return True

    except serial.SerialException as error:
        print("Arduino connection failed:")
        print(error)
        return False


def send_command(command):
    if arduino and arduino.is_open:
        command = command.strip().upper()

        arduino.write((command + "\n").encode())
        arduino.flush()

        print("Sent:", command)

    else:
        print("Arduino is not connected!")


def read_arduino():
    if arduino and arduino.is_open:
        while arduino.in_waiting:
            message = arduino.readline().decode(
                "utf-8",
                errors="ignore"
            ).strip()

            if message:
                print("Arduino:", message)


def main():

    if not connect_arduino():
        return

    # Immediately send STOP after connecting
    send_command("S")

    print("\nRover USB Controller")
    print("-------------------")
    print("F = Forward")
    print("B = Backward")
    print("L = Left")
    print("R = Right")
    print("S = Stop")
    print("AUTO = Autonomous mode")
    print("V:100 = Set speed")
    print("Q = Quit")

    try:

        while True:

            read_arduino()

            command = input("\nEnter command: ").strip().upper()

            if command == "Q":
                send_command("S")
                break

            elif command in ["F", "B", "L", "R", "S", "AUTO"]:
                send_command(command)

            elif command.startswith("V:"):

                try:
                    speed = int(command[2:])

                    if 0 <= speed <= 255:
                        send_command(command)
                    else:
                        print("Speed must be between 0 and 255.")

                except ValueError:
                    print("Invalid speed format. Example: V:150")

            else:
                print("Invalid command!")

            time.sleep(0.1)

    except KeyboardInterrupt:
        print("\nStopping rover...")

    finally:

        if arduino and arduino.is_open:
            send_command("S")
            arduino.close()

        print("USB Serial disconnected.")


if __name__ == "__main__":
    main()
