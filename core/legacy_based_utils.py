import os
import numpy as np
from scipy.io import loadmat
from scipy.signal import butter, filtfilt, welch
from scipy.stats import skew, kurtosis

# 只修这里：4字节帧头
FRAME_HEADER_HEX = "AAFFF110"
FRAME_HEADER_BYTES = bytes.fromhex(FRAME_HEADER_HEX)
HEADER_LENGTH = 4
MESSAGE_LENGTH = 22

COMMON_BAUDRATES = [
    "115200", "230400", "460800", "921600", "1000000", "1500000", "2000000"
]


def butterworth_filter_online(raw_data, order, wn):
    filtered_data = np.zeros_like(raw_data)
    b, a = butter(order, wn, btype="bandpass")
    for i in range(raw_data.shape[0]):
        filtered_data[i, :] = filtfilt(b, a, raw_data[i, :])
    return filtered_data


def hex_to_signed_int(hex_string):
    little_endian_bytes = bytes.fromhex(hex_string)
    big_endian_bytes = little_endian_bytes[::-1]
    unsigned_int = int(big_endian_bytes.hex(), 16)

    if unsigned_int >= 0x80000000:
        signed_int = unsigned_int - 0x100000000
    else:
        signed_int = unsigned_int

    return signed_int


def checksum(data):
    add_sum = 0
    add_check = 0
    for byte in data:
        add_sum += byte
        add_check += add_sum
    return add_sum & 0xFF, add_check & 0xFF


def hex_string_to_int_list(hex_string):
    int_list = []
    for i in range(0, len(hex_string), 2):
        hex_byte = hex_string[i:i + 2]
        int_value = int(hex_byte, 16)
        int_list.append(int_value)
    return int_list


def decode_frame_from_message_hex(message: str):
    """
    只修帧头长度，其余切片逻辑保持与你参考代码一致。
    当前完整帧格式：
    Byte0-3   : AA FF F1 10
    Byte4-7   : ch1
    Byte8-11  : ch2
    Byte12-15 : ch3
    Byte16-19 : ch4
    Byte20    : checksum1
    Byte21    : checksum2
    """

    # 4字节帧头后，通道起始整体后移2个hex字符
    electrode_1_on_1 = message[8:16]
    electrode_1 = hex_to_signed_int(electrode_1_on_1)

    electrode_2_on_1 = message[16:24]
    electrode_2 = hex_to_signed_int(electrode_2_on_1)

    electrode_3_on_1 = message[24:32]
    electrode_3 = hex_to_signed_int(electrode_3_on_1)

    electrode_4_on_1 = message[32:40]
    electrode_4 = hex_to_signed_int(electrode_4_on_1)

    checksum1 = message[40:42]
    checksum2 = message[42:44]
    temp_data = message[:40]
    check_data = hex_string_to_int_list(temp_data)
    results1, results2 = checksum(check_data)

    flag = 1
    if int(checksum1, 16) != results1:
        flag = 0
        return False, "校验1验证未通过", None
    if int(checksum2, 16) != results2:
        flag = 0
        return False, "校验2验证未通过", None

    if flag:
        return True, "", [electrode_1, electrode_2, electrode_3, electrode_4]

    return False, "校验失败", None


def decode_frame(frame_bytes: bytes):
    if len(frame_bytes) != MESSAGE_LENGTH:
        return False, "帧长度错误"

    if frame_bytes[:HEADER_LENGTH] != FRAME_HEADER_BYTES:
        return False, "帧头错误"

    message = frame_bytes.hex()
    ok, err, result = decode_frame_from_message_hex(message)
    if ok:
        return True, result
    return False, err


# ===== 训练逻辑不动 =====

def extract_features(signal):
    signal = np.asarray(signal).reshape(-1)

    mean = np.mean(signal)
    std = np.std(signal)
    skewness = skew(signal)
    kurt = kurtosis(signal)
    max_val = np.max(signal)
    min_val = np.min(signal)

    freqs, psd = welch(signal, fs=250, nperseg=min(250, len(signal)))

    delta_power = np.sum(psd[(freqs >= 0.5) & (freqs < 4)])
    theta_power = np.sum(psd[(freqs >= 4) & (freqs < 8)])
    alpha_power = np.sum(psd[(freqs >= 8) & (freqs < 13)])
    beta_power = np.sum(psd[(freqs >= 13) & (freqs < 30)])
    gamma_power = np.sum(psd[(freqs >= 30) & (freqs < 50)])

    return np.array([
        mean, std, skewness, kurt, max_val, min_val,
        delta_power, theta_power, alpha_power, beta_power, gamma_power
    ])


def extract_features_all_channels(signals):
    signals = np.asarray(signals)

    all_features = []
    for channel_signal in signals:
        channel_signal = np.asarray(channel_signal).reshape(-1)
        features = extract_features(channel_signal)
        all_features.extend(features)

    return np.array(all_features)


def load_dataset_file(path):
    data = loadmat(path)
    if "dataset" not in data:
        raise KeyError(f"{path} 中未找到 dataset 键")
    return data["dataset"]