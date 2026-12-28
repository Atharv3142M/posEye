"""AV1 video gets a clear message instead of a generic decode error."""

from pipeline.probe import UNSUPPORTED_CODEC_MESSAGES, unsupported_video_codec


def test_av1_stream_is_detected():
    text = "  Stream #0:0(und): Video: av1 (Main), yuv420p, 3840x2160, 30 fps"
    assert unsupported_video_codec(text) == "av1"


def test_h264_and_hevc_are_not_flagged():
    h264 = "  Stream #0:0(und): Video: h264 (High), yuv420p, 1920x1080"
    hevc = "  Stream #0:0(und): Video: hevc (Main 10), yuv420p10le, 3840x2160"
    assert unsupported_video_codec(h264) is None
    assert unsupported_video_codec(hevc) is None


def test_av1_message_says_how_to_proceed():
    message = UNSUPPORTED_CODEC_MESSAGES["av1"]
    assert "AV1" in message
    assert "H.264" in message and "HEVC" in message


def _decoders(monkeypatch, listing: str) -> None:
    import subprocess
    from types import SimpleNamespace

    import pipeline.probe as probe

    monkeypatch.setattr(
        probe.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=listing, stderr="", returncode=0)
    )


def test_message_is_skipped_when_build_has_an_av1_decoder(monkeypatch):
    from pipeline.probe import ffmpeg_can_decode

    _decoders(monkeypatch, " V....D libaom-av1           libaom AV1 decoder (codec av1)\n")
    assert ffmpeg_can_decode("ffmpeg", "av1") is True


def test_message_is_shown_when_build_has_no_av1_decoder(monkeypatch):
    from pipeline.probe import ffmpeg_can_decode

    _decoders(monkeypatch, " V....D h264                 H.264 / AVC\n V....D mjpeg\n")
    assert ffmpeg_can_decode("ffmpeg", "av1") is False
