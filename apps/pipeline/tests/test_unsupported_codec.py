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
