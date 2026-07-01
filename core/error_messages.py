# -*- coding: utf-8 -*-
"""统一的中文异常提示。用户界面不直接显示 Python 异常类型、堆栈或原始串口报错。"""
import os


def _text(err) -> str:
    if err is None:
        return ""
    return str(err)


def classify_serial_error(err=None) -> str:
    s = _text(err).lower()
    if any(k in s for k in ["拒绝访问", "access is denied", "permissionerror", "permission denied", "denied"]):
        return "串口被占用或无访问权限，请关闭其他占用该串口的软件后重试。"
    if any(k in s for k in ["找不到", "不存在", "cannot find", "no such file", "could not open port", "系统找不到指定的文件"]):
        return "串口不存在或设备已拔出，请重新扫描串口并确认设备连接。"
    if any(k in s for k in ["timeout", "超时", "timed out"]):
        return "串口通信未按预期完成，请检查设备供电、数据线连接和波特率设置。"
    if any(k in s for k in ["clearcommerror", "device reports readiness", "端口", "i/o"]):
        return "串口设备通信异常，请重新插拔设备或更换串口后重试。"
    return "串口连接失败，请检查设备连接、串口选择和波特率设置。"


def serial_open_message(device_name: str, err=None) -> str:
    return classify_serial_error(err)


def serial_read_message(device_name: str, err=None) -> str:
    base = classify_serial_error(err)
    if base.startswith("串口被占用"):
        return "设备连接断开，串口被占用或访问被拒绝。"
    if base.startswith("串口不存在"):
        return "设备连接断开，串口不存在或设备已拔出。"
    if base.startswith("串口通信未按预期完成"):
        return "设备通信未按预期完成，请检查连接状态。"
    return "设备连接断开，请检查设备供电、数据线连接和串口状态。"


def serial_write_message(device_name: str, err=None) -> str:
    base = classify_serial_error(err)
    if base.startswith("串口被占用"):
        return "电刺激设备连接异常，串口被占用或访问被拒绝。"
    if base.startswith("串口不存在"):
        return "电刺激设备连接断开，串口不存在或设备已拔出。"
    if base.startswith("串口通信未按预期完成"):
        return "电刺激设备通信未按预期完成，请检查刺激设备连接状态。"
    return "电刺激设备发送失败，请检查刺激设备连接状态。"


def file_error_message(action: str, path: str = "", err=None) -> str:
    s = _text(err).lower()
    reason = "文件处理失败。"
    if any(k in s for k in ["permission", "拒绝访问", "access is denied", "无写入权限"]):
        reason = "没有文件或目录访问权限。"
    elif any(k in s for k in ["no such file", "不存在", "not found", "找不到"]):
        reason = "文件或目录不存在。"
    elif any(k in s for k in ["json", "decode", "format", "mat", "无法读取"]):
        reason = "文件格式不正确或文件已损坏。"
    elif any(k in s for k in ["disk", "space", "磁盘", "空间"]):
        reason = "磁盘空间不足或存储设备异常。"
    elif err is not None:
        reason = str(err)
    msg = f"{action}失败：{reason}"
    if path:
        msg += f"\n文件路径：{os.path.abspath(path)}"
    return msg


def frame_no_header_message() -> str:
    return "接收数据异常：未识别到有效数据帧头，请检查设备协议、串口选择和连接状态。"


def frame_decode_message(err=None) -> str:
    if err:
        return f"接收数据异常：数据帧解析失败，{err}。"
    return "接收数据异常：数据帧解析失败，请检查设备输出协议和连接状态。"


def fatal_message(action: str, err=None) -> str:
    if err:
        return f"{action}异常：当前功能已停止，请检查配置后重新启动。"
    return f"{action}异常：当前功能已停止，请检查配置后重新启动。"
