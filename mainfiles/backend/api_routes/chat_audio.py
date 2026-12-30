"""Bounded, transient WAV input for an explicit hosted Chat turn."""

import wave
from base64 import b64decode
from collections.abc import Awaitable, Callable
from io import BytesIO

from fastapi import HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from starlette.types import Message

from backend.schemas import MAX_CHAT_WAV_BYTES

CHAT_AUDIO_CONTENT_TYPE = "application/vnd.sangam.chat-audio+json"
MAX_CHAT_AUDIO_REQUEST_BYTES = 6 * 1024 * 1024
MAX_CHAT_WAV_SECONDS = 60


def is_chat_audio_request(request: Request) -> bool:
    return request.headers.get("content-type", "").partition(";")[0].strip().lower() == CHAT_AUDIO_CONTENT_TYPE


def _invalid_wav() -> HTTPException:
    return HTTPException(422, "Upload a valid mono or stereo PCM WAV recording at 8 to 48 kHz.")


def validate_chat_wav(encoded: str) -> None:
    try:
        clip = b64decode(encoded, validate=True)
    except ValueError:
        raise HTTPException(422, "That recording could not be read. Record it again, then send.") from None
    if len(clip) > MAX_CHAT_WAV_BYTES:
        raise HTTPException(413, "That recording is too large to send (over 2 MB). Record a shorter one, then send.")
    if len(clip) < 44 or clip[:4] != b"RIFF" or int.from_bytes(clip[4:8], "little") != len(clip) - 8:
        raise _invalid_wav()
    try:
        with wave.open(BytesIO(clip), "rb") as source:
            rate = source.getframerate()
            frames = source.getnframes()
            frame_bytes = source.getnchannels() * source.getsampwidth()
            if source.getnchannels() not in (1, 2) or not 8_000 <= rate <= 48_000 or not frames:
                raise _invalid_wav()
            if frames > rate * MAX_CHAT_WAV_SECONDS:
                raise HTTPException(422, "Use a WAV recording of 60 seconds or less.")
            if frames * frame_bytes > len(clip) or len(source.readframes(frames)) != frames * frame_bytes:
                raise _invalid_wav()
    except (wave.Error, EOFError):
        raise _invalid_wav() from None


class ChatAudioRequestRoute(APIRoute):
    """Limit the audio request before decoding and keep validation errors free of original bytes."""

    def get_route_handler(self) -> Callable[[Request], Awaitable[Response]]:
        handle = super().get_route_handler()

        async def bounded_request(request: Request) -> Response:
            audio_request = is_chat_audio_request(request)
            if audio_request:
                length = request.headers.get("content-length")
                if length is not None:
                    try:
                        count = int(length)
                    except ValueError:
                        raise HTTPException(400, "Invalid request length.") from None
                    if count < 0:
                        raise HTTPException(400, "Invalid request length.")
                    if count > MAX_CHAT_AUDIO_REQUEST_BYTES:
                        raise HTTPException(413, "That message with its recording is too large to send. Record a shorter one, or send the text on its own.")

                receive = request.receive
                received = 0

                async def bounded_receive() -> Message:
                    nonlocal received
                    message = await receive()
                    received += len(message.get("body", b""))
                    if received > MAX_CHAT_AUDIO_REQUEST_BYTES:
                        raise HTTPException(413, "That message with its recording is too large to send. Record a shorter one, or send the text on its own.")
                    return message

                request = Request(request.scope, bounded_receive)
            try:
                return await handle(request)
            except RequestValidationError as error:
                if audio_request or (isinstance(error.body, dict) and "audio_input" in error.body):
                    raise HTTPException(422, "Invalid Chat request with audio.") from None
                raise

        return bounded_request
