# -*- coding: utf-8 -*-
import os
import joblib
import numpy as np
from PySide6.QtCore import QThread, Signal
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score
from sklearn.model_selection import KFold

from core.error_messages import file_error_message, fatal_message
from core.legacy_based_utils import extract_features_all_channels, load_dataset_file


class TrainWorker(QThread):
    log_signal = Signal(str)
    result_signal = Signal(float, str)
    error_signal = Signal(str)
    file_error_signal = Signal(str)
    fatal_error_signal = Signal(str)

    def __init__(self, data_root: str, subject: str, date: str, runs: int):
        super().__init__()
        self.data_root = data_root.strip()
        self.subject = subject.strip()
        self.date = date.strip()
        self.runs = int(runs)

    def _resolve_date_dir(self):
        if not self.data_root:
            return os.path.join("data_preprocessed", self.date)

        norm = os.path.normpath(self.data_root)
        if os.path.basename(norm) == self.date:
            return norm
        return os.path.join(norm, self.date)

    def run(self):
        try:
            date_dir = self._resolve_date_dir()
            self.log_signal.emit(f"使用数据目录: {date_dir}")

            if not os.path.isdir(date_dir):
                message = file_error_message("读取训练数据目录", date_dir, FileNotFoundError(date_dir))
                self.log_signal.emit(message)
                self.file_error_signal.emit(message)
                return

            X = []
            y = []

            self.log_signal.emit("开始读取数据...")

            for label in [0, 1]:
                for run in range(1, self.runs + 1):
                    file_path = os.path.join(
                        date_dir,
                        f"data_{label}_{self.subject}_for_offline_{run}.mat"
                    )

                    if not os.path.exists(file_path):
                        self.log_signal.emit(f"文件不存在，跳过: {file_path}")
                        continue

                    self.log_signal.emit(f"正在读取文件: {file_path}")
                    try:
                        data_array = load_dataset_file(file_path)
                    except Exception as e:
                        message = file_error_message("读取训练数据", file_path, e)
                        self.log_signal.emit(message)
                        self.file_error_signal.emit(message)
                        return

                    self.log_signal.emit(f"数据形状: {data_array.shape}")

                    for trial in range(data_array.shape[0]):
                        signals = data_array[trial, :, :]
                        features = extract_features_all_channels(signals)
                        X.append(features)
                        y.append(label)
                        self.log_signal.emit(f"第 {trial + 1} 段数据特征提取完成，标签={label}")

            X = np.array(X)
            y = np.array(y)

            self.log_signal.emit(f"特征矩阵 X shape: {X.shape}")
            self.log_signal.emit(f"标签向量 y shape: {y.shape}")

            n_splits = min(5, len(X))
            if n_splits < 2:
                raise ValueError("样本数量不足，至少需要2个样本才能训练。")

            self.log_signal.emit("开始训练随机森林模型...")

            rf = RandomForestClassifier(n_estimators=100, random_state=None)
            kf = KFold(n_splits=n_splits, shuffle=True, random_state=None)
            accuracies = []

            fold_idx = 1
            for train_index, test_index in kf.split(X):
                X_train, X_test = X[train_index], X[test_index]
                y_train, y_test = y[train_index], y[test_index]

                rf.fit(X_train, y_train)
                y_pred = rf.predict(X_test)
                acc = accuracy_score(y_test, y_pred)
                accuracies.append(acc)

                self.log_signal.emit(f"第 {fold_idx} 折准确率: {acc:.4f}")
                fold_idx += 1

            avg_acc = float(np.mean(accuracies))

            try:
                os.makedirs("models", exist_ok=True)
                model_path = os.path.abspath(
                    os.path.join("models", f"rf_update_{self.date}_{self.subject}.joblib")
                )
                joblib.dump(rf, model_path)
            except Exception as e:
                message = file_error_message("保存模型文件", "models", e)
                self.log_signal.emit(message)
                self.file_error_signal.emit(message)
                return

            self.log_signal.emit(f"平均准确率: {avg_acc:.4f}")
            self.log_signal.emit(f"模型已保存: {model_path}")
            self.result_signal.emit(avg_acc, model_path)

        except Exception as e:
            message = fatal_message("训练过程", e)
            self.log_signal.emit(message)
            self.fatal_error_signal.emit(message)
            self.error_signal.emit(message)
