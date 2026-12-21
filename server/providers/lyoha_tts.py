"""Filter links from the speech stream before xiaozhi splits it on punctuation."""
import re

from core.providers.tts.custom import TTSProvider as CustomTTS


from speech_links import without_links


class TTSProvider(CustomTTS):
    def _accept_text(self, final):
        # The base provider creates a fresh list on FIRST, also after interruptions.
        buf = self.tts_text_buff
        if getattr(self, "_speech_buffer", None) is not buf:
            self._speech_buffer = buf
            self._pending_token = ""
        text = self._pending_token
        if not final:
            text += buf.pop()
        tail = None if final else re.search(r"\S+$", text)
        self._pending_token = tail[0] if tail else ""
        complete = text[:tail.start()] if tail else text
        if complete:
            buf.append(without_links(complete))

    def _get_segment_text(self):
        self._accept_text(False)
        return super()._get_segment_text()

    def _process_remaining_text_stream(self, opus_handler=None):
        self._accept_text(True)
        result = super()._process_remaining_text_stream(opus_handler)
        radio = getattr(self.conn, "radio", None)
        if radio and radio.sentence_id == self.current_sentence_id:
            radio.stream(self.conn)
        return result
