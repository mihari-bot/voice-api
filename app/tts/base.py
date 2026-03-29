from abc import ABC, abstractmethod
import logging
from typing import Optional, Tuple, Dict


class TTSInterface(ABC):
    def __init__(self, logger: logging.Logger) -> None:
        self.logger = logger

    @abstractmethod
    def generate(self, text: str, ref_text: str, ref_audio_path: str, lang_code: str = "zh") -> Tuple[bytes, Dict]:
        """
        Generate audio from text using a reference audio and text.
        :param text: Text to generate audio for.
        :param ref_text: Reference text.
        :param ref_audio_path: Path to the reference audio file.
        :param lang_code: Language code (default: "zh").
        :return: A tuple of (generated audio bytes, metrics dictionary).
        """
        ...
