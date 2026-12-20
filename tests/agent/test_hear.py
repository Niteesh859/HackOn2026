"""agent/hear.py: Transcribe job request, polling, result read-back, failures. Fakes only, no AWS."""
import io
import json
import logging
import sys

import pytest
from botocore.exceptions import ClientError, EndpointConnectionError

from agent import config, hear
from agent.schema import AudioRef

TRANSCRIBE_ENV = ("TRANSCRIBE_LANGUAGE_MODE", "TRANSCRIBE_MAX_SPEAKERS", "TRANSCRIBE_POLL_SECONDS",
                  "TRANSCRIBE_TIMEOUT_SECONDS", "AWS_REGION", "AWS_DEFAULT_REGION")
AUDIO = AudioRef(bucket="andaaz-bucket", key="audio/u1/r1.m4a")
URI = "s3://andaaz-bucket/audio/u1/r1.m4a"
OUT_KEY = "transcripts/u1/r1/transcribe.json"
RESULT = {"jobName": "andaaz-se-r1", "status": "COMPLETED",
          "results": {"items": [{"start_time": "0.1", "end_time": "0.4", "speaker_label": "spk_0",
                                 "alternatives": [{"confidence": "0.98", "content": "adrak"}], "type": "pronunciation"}]}}


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in TRANSCRIBE_ENV:
        monkeypatch.delenv(name, raising=False)


def client_error(code, message="boom", op="StartTranscriptionJob"):
    return ClientError({"Error": {"Code": code, "Message": message}}, op)


class FakeTranscribe:
    """Records calls. `statuses` are returned by successive get_transcription_job calls."""

    def __init__(self, statuses=("COMPLETED",), start_error=None, get_error=None, failure_reason=None, media_uri=URI):
        self.statuses = list(statuses)
        self.start_error = start_error
        self.get_error = get_error
        self.failure_reason = failure_reason
        self.media_uri = media_uri
        self.started = []
        self.gets = []

    def start_transcription_job(self, **kwargs):
        self.started.append(kwargs)
        if self.start_error:
            raise self.start_error
        return {"TranscriptionJob": {"TranscriptionJobName": kwargs["TranscriptionJobName"], "TranscriptionJobStatus": "QUEUED"}}

    def get_transcription_job(self, TranscriptionJobName):
        self.gets.append(TranscriptionJobName)
        if self.get_error:
            raise self.get_error
        status = self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]
        job = {"TranscriptionJobName": TranscriptionJobName, "TranscriptionJobStatus": status,
               "Media": {"MediaFileUri": self.media_uri}}
        if status == "FAILED" and self.failure_reason:
            job["FailureReason"] = self.failure_reason
        return {"TranscriptionJob": job}


class FakeS3:
    def __init__(self, body=None, error=None):
        self.body = json.dumps(RESULT).encode() if body is None else body
        self.error = error
        self.gets = []

    def get_object(self, Bucket, Key):
        self.gets.append((Bucket, Key))
        if self.error:
            raise self.error
        return {"Body": io.BytesIO(self.body)}


class FakeClock:
    """sleep() advances the clock; clock() reads it."""

    def __init__(self):
        self.now = 100.0
        self.sleeps = []

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


def run(audio=AUDIO, recipe_id="r1", tc=None, s3=None, clk=None):
    clk = clk or FakeClock()
    return hear.transcribe(audio, recipe_id, transcribe_client=tc or FakeTranscribe(), s3_client=s3 or FakeS3(),
                           sleep=clk.sleep, clock=clk.clock)


# ---- request ----


def test_request_parameters_default_mode_multi():
    tc = FakeTranscribe()
    run(tc=tc)
    assert tc.started == [{
        "TranscriptionJobName": "andaaz-se-r1",
        "Media": {"MediaFileUri": URI},
        "MediaFormat": "m4a",
        "IdentifyMultipleLanguages": True,
        "LanguageOptions": ["hi-IN", "en-IN"],
        "Settings": {"ShowSpeakerLabels": True, "MaxSpeakerLabels": 2},
        "OutputBucketName": "andaaz-bucket",
        "OutputKey": OUT_KEY,
    }]


def test_identify_mode_and_max_speakers_from_config(monkeypatch):
    monkeypatch.setenv("TRANSCRIBE_LANGUAGE_MODE", "identify")
    monkeypatch.setenv("TRANSCRIBE_MAX_SPEAKERS", "3")
    tc = FakeTranscribe()
    run(tc=tc)
    req = tc.started[0]
    assert req["IdentifyLanguage"] is True and req["LanguageOptions"] == ["hi-IN", "en-IN"]
    assert "IdentifyMultipleLanguages" not in req and "LanguageCode" not in req
    assert req["Settings"] == {"ShowSpeakerLabels": True, "MaxSpeakerLabels": 3}


def test_fixed_language_code_mode(monkeypatch):
    monkeypatch.setenv("TRANSCRIBE_LANGUAGE_MODE", "hi-IN")
    tc = FakeTranscribe()
    run(tc=tc)
    req = tc.started[0]
    assert req["LanguageCode"] == "hi-IN"
    assert not {"IdentifyLanguage", "IdentifyMultipleLanguages", "LanguageOptions"} & req.keys()


@pytest.mark.parametrize("ext, fmt", [("m4a", "m4a"), ("mp4", "mp4"), ("wav", "wav"), ("mp3", "mp3"), ("flac", "flac"),
                                      ("ogg", "ogg"), ("webm", "webm"), ("amr", "amr"), ("WAV", "wav")])
def test_media_format_from_extension(ext, fmt):
    tc = FakeTranscribe(media_uri=f"s3://b/audio/u1/r1.{ext}")
    run(audio=AudioRef(bucket="b", key=f"audio/u1/r1.{ext}"), tc=tc)
    assert tc.started[0]["MediaFormat"] == fmt


def test_recipe_id_with_dots_keeps_them_in_job_name_and_output_key():
    tc, s3 = FakeTranscribe(media_uri="s3://b/audio/u1/r.1.wav"), FakeS3()
    run(audio=AudioRef(bucket="b", key="audio/u1/r.1.wav"), recipe_id="r.1", tc=tc, s3=s3)
    assert tc.started[0]["TranscriptionJobName"] == "andaaz-se-r.1"
    assert s3.gets == [("b", "transcripts/u1/r.1/transcribe.json")]


# ---- polling and result ----


def test_completed_after_polls_returns_parsed_json():
    tc, s3, clk = FakeTranscribe(statuses=["QUEUED", "IN_PROGRESS", "IN_PROGRESS", "COMPLETED"]), FakeS3(), FakeClock()
    assert run(tc=tc, s3=s3, clk=clk) == RESULT
    assert tc.gets == ["andaaz-se-r1"] * 4
    assert clk.sleeps == [5.0, 5.0, 5.0]
    assert s3.gets == [("andaaz-bucket", OUT_KEY)]


def test_completed_at_once_does_not_sleep():
    clk = FakeClock()
    run(clk=clk)
    assert clk.sleeps == []


def test_failed_raises_with_reason():
    tc = FakeTranscribe(statuses=["IN_PROGRESS", "FAILED"], failure_reason="Unsupported media format.")
    s3 = FakeS3()
    with pytest.raises(hear.HearError) as info:
        run(tc=tc, s3=s3)
    assert "Unsupported media format." in info.value.detail
    assert s3.gets == []


def test_failed_without_reason():
    with pytest.raises(hear.HearError, match="no reason given"):
        run(tc=FakeTranscribe(statuses=["FAILED"]))


def test_unexpected_status_raises():
    with pytest.raises(hear.HearError, match="unexpected status"):
        run(tc=FakeTranscribe(statuses=["WEIRD"]))


def test_timeout_raises_and_never_oversleeps(monkeypatch):
    monkeypatch.setenv("TRANSCRIBE_POLL_SECONDS", "4")
    monkeypatch.setenv("TRANSCRIBE_TIMEOUT_SECONDS", "10")
    tc, s3, clk = FakeTranscribe(statuses=["IN_PROGRESS"]), FakeS3(), FakeClock()
    with pytest.raises(hear.HearError, match="not finished after 10s"):
        run(tc=tc, s3=s3, clk=clk)
    assert clk.sleeps == [4.0, 4.0, 2.0]
    assert len(tc.gets) == 4 and s3.gets == []


# ---- existing job (repeated S3 event) ----


def test_existing_job_is_rejoined_not_failed():
    tc = FakeTranscribe(statuses=["IN_PROGRESS", "COMPLETED"], start_error=client_error("ConflictException"))
    assert run(tc=tc) == RESULT
    assert len(tc.started) == 1 and tc.gets == ["andaaz-se-r1"] * 2


def test_existing_failed_job_is_not_restarted():
    tc = FakeTranscribe(statuses=["FAILED"], failure_reason="bad audio", start_error=client_error("ConflictException"))
    with pytest.raises(hear.HearError, match="bad audio"):
        run(tc=tc)
    assert len(tc.started) == 1


def test_existing_job_for_other_media_raises():
    tc = FakeTranscribe(start_error=client_error("ConflictException"), media_uri="s3://other/audio/u9/r1.m4a")
    s3 = FakeS3()
    with pytest.raises(hear.HearError, match="other media"):
        run(tc=tc, s3=s3)
    assert s3.gets == []


# ---- AWS errors ----


def test_client_error_on_start_raises_hear_error():
    tc = FakeTranscribe(start_error=client_error("BadRequestException", "bad bucket"))
    with pytest.raises(hear.HearError) as info:
        run(tc=tc)
    assert info.value.detail == "StartTranscriptionJob failed: BadRequestException: bad bucket"
    assert tc.gets == []


def test_network_error_on_start_raises_hear_error():
    tc = FakeTranscribe(start_error=EndpointConnectionError(endpoint_url="https://transcribe"))
    with pytest.raises(hear.HearError, match="EndpointConnectionError"):
        run(tc=tc)


def test_client_error_on_poll_raises_hear_error():
    tc = FakeTranscribe(get_error=client_error("LimitExceededException", op="GetTranscriptionJob"))
    with pytest.raises(hear.HearError, match="GetTranscriptionJob failed: LimitExceededException"):
        run(tc=tc)
    assert len(tc.gets) == 1  # no retry


def test_s3_error_reading_result_raises_hear_error():
    with pytest.raises(hear.HearError, match="NoSuchKey"):
        run(s3=FakeS3(error=client_error("NoSuchKey", op="GetObject")))


@pytest.mark.parametrize("body", [b"not json", b"[1, 2]"])
def test_bad_result_body_raises_hear_error(body):
    with pytest.raises(hear.HearError, match="Transcribe result"):
        run(s3=FakeS3(body=body))


# ---- bad input: no AWS call ----


@pytest.mark.parametrize("key", ["audio/u1/r1.aac", "audio/u1/r1.txt"])
def test_unknown_extension_raises_hear_error_before_aws(key):
    tc = FakeTranscribe()
    with pytest.raises(hear.HearError, match="unsupported audio format"):
        run(audio=AudioRef(bucket="b", key=key), tc=tc)
    assert tc.started == []


@pytest.mark.parametrize("key", ["uploads/u1/r1.m4a", "audio/r1.m4a", "audio/u1/x/r1.m4a", "audio//r1.m4a",
                                 "audio/u1/.m4a", "audio/u1/r1", "audio/u1/r1.", "audio/ u1/r1.m4a"])
def test_bad_key_raises_value_error_before_aws(key):
    tc = FakeTranscribe()
    with pytest.raises(ValueError):
        run(audio=AudioRef(bucket="b", key=key), tc=tc)
    assert tc.started == []


def test_recipe_id_mismatch_raises_value_error():
    tc = FakeTranscribe()
    with pytest.raises(ValueError, match="does not match"):
        run(recipe_id="r2", tc=tc)
    assert tc.started == []


def test_recipe_id_unusable_in_job_name_raises_value_error():
    tc = FakeTranscribe()
    with pytest.raises(ValueError, match="job name"):
        run(audio=AudioRef(bucket="b", key="audio/u1/r:1.m4a"), recipe_id="r:1", tc=tc)
    assert tc.started == []


def test_bad_setting_raises_config_error_before_aws(monkeypatch):
    monkeypatch.setenv("TRANSCRIBE_LANGUAGE_MODE", "auto")
    tc = FakeTranscribe()
    with pytest.raises(config.ConfigError):
        run(tc=tc)
    assert tc.started == []


# ---- helpers, logging, imports ----


def test_hear_error_carries_detail():
    err = hear.HearError("x failed")
    assert err.detail == "x failed" and str(err) == "x failed"


def test_language_params_rejects_unknown_mode():
    with pytest.raises(ValueError):
        hear.language_params("auto")


def test_job_name_length_limit():
    assert hear.job_name("a" * (200 - len(hear.JOB_PREFIX))) == hear.JOB_PREFIX + "a" * (200 - len(hear.JOB_PREFIX))
    with pytest.raises(ValueError):
        hear.job_name("a" * (201 - len(hear.JOB_PREFIX)))


def test_logs_nothing_at_info_and_one_debug_step_line(caplog):
    # regression: hear and contracts both logged an INFO "step=hear" line; contracts owns it now
    with caplog.at_level(logging.DEBUG, logger="agent.hear"):
        run()
    assert [r for r in caplog.records if r.levelno >= logging.INFO] == []
    assert "recipe=r1 step=hear outcome=ok duration=0.00s" in [r.getMessage() for r in caplog.records]
    assert "adrak" not in caplog.text


def test_logs_transcription_failed_outcome(caplog):
    with caplog.at_level(logging.DEBUG, logger="agent.hear"), pytest.raises(hear.HearError):
        run(tc=FakeTranscribe(statuses=["FAILED"], failure_reason="secret detail"))
    lines = [r.getMessage() for r in caplog.records]
    assert "recipe=r1 step=hear outcome=transcription_failed duration=0.00s" in lines
    assert "secret detail" not in caplog.text


def test_clients_built_lazily_from_config_region(monkeypatch):
    monkeypatch.setenv("AWS_REGION", "ap-south-1")
    built = []

    class FakeBoto3:
        @staticmethod
        def client(name, region_name=None):
            built.append((name, region_name))
            return FakeTranscribe() if name == "transcribe" else FakeS3()

    monkeypatch.setitem(sys.modules, "boto3", FakeBoto3)
    clk = FakeClock()
    assert hear.transcribe(AUDIO, "r1", sleep=clk.sleep, clock=clk.clock) == RESULT
    assert built == [("transcribe", "ap-south-1"), ("s3", "ap-south-1")]


def test_injected_clients_skip_boto3(monkeypatch):
    monkeypatch.setitem(sys.modules, "boto3", None)  # import boto3 would raise
    assert run() == RESULT
