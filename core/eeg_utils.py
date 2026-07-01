import glob
import os
import time
from collections import deque

import numpy as np
from scipy.io import loadmat, savemat
from scipy.signal import butter, filtfilt, welch
from scipy.stats import skew, kurtosis


FRAME_HEADER_HEX = "AAFFF110"
FRAME_HEADER_BYTES = bytes.fromhex(FRAME_HEADER_HEX)
HEADER_LENGTH = 4
MESSAGE_LENGTH = 22

COMMON_BAUDRATES = [
    "115200", "230400", "460800", "921600", "1000000", "1500000", "2000000"
]


def hex_to_signed_int(hex_string: str) -> int:
    little_endian_bytes = bytes.fromhex(hex_string)
    big_endian_bytes = little_endian_bytes[::-1]
    unsigned_int = int(big_endian_bytes.hex(), 16)
    if unsigned_int >= 0x80000000:
        return unsigned_int - 0x100000000
    return unsigned_int


def checksum(data):
    add_sum = 0
    add_check = 0
    for byte in data:
        add_sum += byte
        add_check += add_sum
    return add_sum & 0xFF, add_check & 0xFF


def decode_frame(frame_bytes: bytes):
    if len(frame_bytes) != MESSAGE_LENGTH:
        return False, "帧长度错误"

    if frame_bytes[:HEADER_LENGTH] != FRAME_HEADER_BYTES:
        return False, "帧头错误"

    message = frame_bytes.hex()

    electrode_1_hex = message[8:16]
    electrode_2_hex = message[16:24]
    electrode_3_hex = message[24:32]
    electrode_4_hex = message[32:40]

    ch1 = hex_to_signed_int(electrode_1_hex)
    ch2 = hex_to_signed_int(electrode_2_hex)
    ch3 = hex_to_signed_int(electrode_3_hex)
    ch4 = hex_to_signed_int(electrode_4_hex)

    checksum1 = message[40:42]
    checksum2 = message[42:44]

    temp_data = message[:40]
    check_data = [int(temp_data[i:i + 2], 16) for i in range(0, len(temp_data), 2)]
    results1, results2 = checksum(check_data)

    if int(checksum1, 16) != results1:
        return False, "校验1未通过"
    if int(checksum2, 16) != results2:
        return False, "校验2未通过"

    return True, [ch1, ch2, ch3, ch4]


def butterworth_filter_online(raw_data, order, wn):
    filtered_data = np.zeros_like(raw_data, dtype=np.float64)
    b, a = butter(order, wn, btype="bandpass")
    for i in range(raw_data.shape[0]):
        filtered_data[i, :] = filtfilt(b, a, raw_data[i, :])
    return filtered_data


def extract_features(signal, fs=250):
    mean = np.mean(signal)
    std = np.std(signal)
    skewness = skew(signal)
    kurt = kurtosis(signal)
    max_val = np.max(signal)
    min_val = np.min(signal)

    freqs, psd = welch(signal, fs=fs, nperseg=min(fs, len(signal)))
    delta_power = np.sum(psd[(freqs >= 0.5) & (freqs < 4)])
    theta_power = np.sum(psd[(freqs >= 4) & (freqs < 8)])
    alpha_power = np.sum(psd[(freqs >= 8) & (freqs < 13)])
    beta_power = np.sum(psd[(freqs >= 13) & (freqs < 30)])
    gamma_power = np.sum(psd[(freqs >= 30) & (freqs < 50)])

    return np.array([
        mean, std, skewness, kurt, max_val, min_val,
        delta_power, theta_power, alpha_power, beta_power, gamma_power
    ], dtype=np.float64)


def extract_features_all_channels(signals, fs=250):
    all_features = []
    for channel_signal in signals:
        all_features.extend(extract_features(channel_signal, fs=fs))
    return np.array(all_features, dtype=np.float64)


def ensure_3d_dataset(arr, num_channels=4, num_points=250):
    arr = np.array(arr, dtype=np.float64)
    if arr.size == 0:
        return np.empty((0, num_channels, num_points), dtype=np.float64)

    if arr.ndim == 2:
        arr = arr[np.newaxis, :, :]
    if arr.ndim != 3:
        raise ValueError(f"数据维度异常: {arr.shape}")
    return arr


def unique_path(path: str) -> str:
    if not os.path.exists(path):
        return path

    base, ext = os.path.splitext(path)
    timestamp = time.strftime("%Y%m%d_%H%M%S")
    return f"{base}_{timestamp}{ext}"


def save_offline_dataset(base_dir, date, subject, run_id, data_0, data_1, labels, num_channels=4, num_points=250):
    save_dir = os.path.join(base_dir, date)
    os.makedirs(save_dir, exist_ok=True)

    base0 = os.path.join(save_dir, f"data_0_{subject}_for_offline_{run_id}.mat")
    base1 = os.path.join(save_dir, f"data_1_{subject}_for_offline_{run_id}.mat")
    base_labels = os.path.join(save_dir, f"labels_{subject}_for_offline_{run_id}.mat")

    path0 = unique_path(base0)
    path1 = unique_path(base1)
    path_labels = unique_path(base_labels)

    data_0_np = ensure_3d_dataset(data_0, num_channels=num_channels, num_points=num_points)
    data_1_np = ensure_3d_dataset(data_1, num_channels=num_channels, num_points=num_points)
    labels_np = np.array(labels, dtype=np.int32)

    savemat(path0, {"dataset": data_0_np})
    savemat(path1, {"dataset": data_1_np})
    savemat(path_labels, {"dataset": labels_np})

    return path0, path1, path_labels


def load_dataset_file(path):
    data = loadmat(path)
    if "dataset" not in data:
        raise KeyError(f"{path} 中未找到 dataset 键")
    return data["dataset"]


def find_training_files(date_dir: str, subject: str):
    pattern0 = os.path.join(date_dir, f"data_0_{subject}_for_offline_*.mat")
    pattern1 = os.path.join(date_dir, f"data_1_{subject}_for_offline_*.mat")
    files0 = sorted(glob.glob(pattern0))
    files1 = sorted(glob.glob(pattern1))
    return files0, files1


class RollingBuffer:
    def __init__(self, num_channels=4, num_points=250):
        self.num_channels = num_channels
        self.num_points = num_points
        self.buffers = [deque(maxlen=num_points) for _ in range(num_channels)]

    def append_sample(self, samples):
        for i in range(self.num_channels):
            self.buffers[i].append(samples[i])

    def is_full(self):
        return all(len(buf) == self.num_points for buf in self.buffers)

    def to_array(self):
        if not self.is_full():
            return None
        return np.array([list(buf) for buf in self.buffers], dtype=np.float64)