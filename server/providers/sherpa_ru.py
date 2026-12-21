"""Русское распознавание речи: GigaAM v2 (NeMo CTC) через sherpa-onnx.

Чтение wav и speech_to_text берутся из штатного sherpa_onnx_local,
отличается только загрузка модели.
"""

import os

import sherpa_onnx

from core.providers.asr.dto.dto import InterfaceType
from core.providers.asr.base import ASRProviderBase
from core.providers.asr.sherpa_onnx_local import ASRProvider as SherpaLocalProvider, CaptureOutput


class ASRProvider(SherpaLocalProvider):
    def __init__(self, config: dict, delete_audio_file: bool):
        ASRProviderBase.__init__(self)
        self.interface_type = InterfaceType.LOCAL
        self.model_dir = config.get("model_dir")
        self.output_dir = config.get("output_dir", "tmp/")
        self.delete_audio_file = delete_audio_file
        os.makedirs(self.output_dir, exist_ok=True)

        self.model_path = os.path.join(self.model_dir, "model.int8.onnx")
        self.tokens_path = os.path.join(self.model_dir, "tokens.txt")
        for path in (self.model_path, self.tokens_path):
            if not os.path.isfile(path):
                raise FileNotFoundError(f"Нет файла модели: {path}")

        with CaptureOutput():
            self.model = sherpa_onnx.OfflineRecognizer.from_nemo_ctc(
                model=self.model_path,
                tokens=self.tokens_path,
                num_threads=int(config.get("num_threads", 2)),
                sample_rate=16000,
                feature_dim=64,
                decoding_method="greedy_search",
                debug=False,
            )
