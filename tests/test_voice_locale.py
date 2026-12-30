import json

import pytest

from jarvis.providers.local import _word_results


@pytest.mark.parametrize("decimal", [".", ","])
def test_vosk_word_metadata(decimal):
    raw = """{
  "result" : [{
      "conf" : 1,000000,
      "end" : 0,660000,
      "start" : 0,060000,
      "word" : "jarvis"
    }],
  "text" : "jarvis"
}"""
    raw = (
        raw.replace(",000000", decimal + "000000")
        .replace(",660", decimal + "660")
        .replace(",060", decimal + "060")
    )
    assert _word_results(raw) == [{"conf": 1, "end": 0.66, "start": 0.06, "word": "jarvis"}]


def test_vosk_invalid_data_rejected():
    with pytest.raises(json.JSONDecodeError):
        _word_results('{"result":[{"word":1,23}]}')
