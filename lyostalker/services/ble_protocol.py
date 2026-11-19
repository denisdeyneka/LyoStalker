"""Decode the TZONE manufacturer-data payload sent by the ESP32 receiver."""


def decode_device_id(data: bytes) -> str | None:
    if len(data) < 13 or data[6:8] != b"TZ":
        return None

    digits = []
    for byte in data[8:13]:
        high, low = (byte >> 4) & 0x0F, byte & 0x0F
        if high > 9 or low > 9:
            return None
        digits.extend((str(high), str(low)))
    return "TZ" + "".join(digits)


def decode_temperature(data: bytes) -> float | None:
    if len(data) < 19:
        return None
    low_byte, high_byte = data[17], data[18]
    if high_byte == 0xFE:
        return None

    raw = (high_byte << 8) | low_byte
    temperature = (raw & 0x7FFF) / 10.0
    return -temperature if raw & 0x8000 else temperature


def decode_voltage(data: bytes) -> float | None:
    if len(data) < 14:
        return None
    return (data[13] + 200) / 100.0


def decode_packet(hex_string: str) -> tuple[str | None, float | None, float | None]:
    try:
        data = bytes.fromhex(hex_string)
    except ValueError:
        return None, None, None
    return decode_device_id(data), decode_temperature(data), decode_voltage(data)

