import json

import httpx
import pytest

from app.errors import ExtractionError
from app.schemas import Currency
from app.services.extraction import (
    PROMPT,
    extract_invoice,
    extract_json_object,
    parse_json_lenient,
    parse_model_output,
)
from app.services.openrouter import OpenRouterClient
from app.utils.images import prepare_image
from tests.conftest import FAKE_KEY, MODEL_JSON, completion_response, make_settings, png_bytes

IMAGE = prepare_image(png_bytes(), max_bytes=10**7, max_pixels=10**8, min_side=100)


async def no_sleep(_: float) -> None:
    return None


def client_for(handler, **settings) -> OpenRouterClient:
    return OpenRouterClient(make_settings(**settings), transport=httpx.MockTransport(handler))


async def run(handler, attempts=2):
    return await extract_invoice(
        client_for(handler), IMAGE, max_items=50, max_attempts=attempts, sleep=no_sleep
    )


# ---- JSON parsing --------------------------------------------------------
def test_balanced_extraction_ignores_fences_and_braces_in_strings():
    text = 'Here:\n```json\n{"a": "x } y", "b": {"c": 1}}\n```\nbye'
    assert json.loads(extract_json_object(text)) == {"a": "x } y", "b": {"c": 1}}


def test_truncated_json_has_no_balanced_block():
    assert extract_json_object('{"items": [{"description": "x"') is None


def test_trailing_commas_are_repaired():
    assert parse_json_lenient('{"a": [1, 2,], "b": 1,}') == {"a": [1, 2], "b": 1}


def test_model_output_is_normalised_to_a_draft():
    draft = parse_model_output(json.dumps(MODEL_JSON, ensure_ascii=False), max_items=50)
    assert draft.invoice_number == "1234" and draft.date == "1403/07/21"
    assert draft.currency is Currency.IRT
    assert [i.id for i in draft.items] == ["r1", "r2"]
    assert draft.items[1].uncertain is True
    assert draft.items[0].quantity == "2" and draft.items[0].unit_price == "1000"
    assert draft.discount is None and draft.prepayment is None  # unknown stays unknown


def test_numbers_with_separators_and_persian_digits_from_model():
    data = {
        "items": [
            {
                "description": "x",
                "quantity": "۲",
                "unit_price": "۱,۲۵۰,۰۰۰",
                "line_total": "۲٬۵۰۰٬۰۰۰",
            }
        ],
        "tax_rate": "۹٪",
    }
    draft = parse_model_output(json.dumps(data, ensure_ascii=False), max_items=5)
    assert (draft.items[0].unit_price, draft.items[0].line_total, draft.tax_rate) == (
        "1250000",
        "2500000",
        "9",
    )


def test_unreadable_number_is_kept_for_the_user_not_dropped():
    data = {"items": [{"description": "x", "unit_price": "حدود ۵۰۰"}]}
    draft = parse_model_output(json.dumps(data, ensure_ascii=False), max_items=5)
    assert draft.items[0].unit_price == "حدود ۵۰۰"


def test_unknown_currency_stays_none():
    for value in (None, "", "دلار", "USD"):
        data = {"currency": value, "items": [{"description": "x"}]}
        assert parse_model_output(json.dumps(data), max_items=5).currency is None
    data = {"currency": "ریال", "items": [{"description": "x"}]}
    assert (
        parse_model_output(json.dumps(data, ensure_ascii=False), max_items=5).currency
        is Currency.IRR
    )


def test_null_words_become_none_and_item_cap_applies():
    data = {"vendor": "null", "buyer": "—", "items": [{"description": f"i{n}"} for n in range(10)]}
    draft = parse_model_output(json.dumps(data, ensure_ascii=False), max_items=3)
    assert draft.vendor is None and draft.buyer is None and len(draft.items) == 3


def test_wrapped_object_is_unwrapped():
    data = {"invoice": {"vendor": "x", "items": [{"description": "y"}]}}
    assert parse_model_output(json.dumps(data), max_items=5).vendor == "x"


@pytest.mark.parametrize("text", ["no json here", '{"foo": 1}', '{"items": ', "[1, 2]"])
def test_garbage_is_a_retryable_bad_output(text):
    with pytest.raises(ExtractionError) as err:
        parse_model_output(text, max_items=5)
    assert err.value.code == "bad_model_output" and err.value.retryable


def test_empty_result_means_nothing_found():
    with pytest.raises(ExtractionError) as err:
        parse_model_output('{"invoice_number": null, "items": []}', max_items=5)
    assert err.value.code == "nothing_found" and not err.value.retryable


# ---- HTTP behaviour ------------------------------------------------------
async def test_success_sends_image_and_prompt_but_never_logs_key_in_body():
    seen = {}

    def handler(request: httpx.Request):
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return completion_response(MODEL_JSON)

    draft = await run(handler)
    assert seen["auth"] == f"Bearer {FAKE_KEY}"
    content = seen["body"]["messages"][0]["content"]
    assert content[0]["text"] == PROMPT
    assert content[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert seen["body"]["model"] == "google/gemini-2.5-flash" and seen["body"]["temperature"] == 0
    assert FAKE_KEY not in json.dumps(seen["body"])
    assert len(draft.items) == 2


async def test_list_style_content_parts_are_supported():
    def handler(_):
        body = {
            "choices": [
                {"message": {"content": [{"type": "text", "text": json.dumps(MODEL_JSON)}]}}
            ]
        }
        return httpx.Response(200, json=body)

    assert (await run(handler)).vendor == "فروشگاه آریا"


@pytest.mark.parametrize(
    ("status", "code"),
    [(401, "upstream_auth"), (403, "upstream_auth"), (402, "upstream_credit"), (404, "upstream_model"),
     (400, "upstream_model"), (429, "upstream_rate_limit"), (500, "upstream_unavailable"), (503, "upstream_unavailable")],
)  # fmt: skip
async def test_http_errors_map_to_clear_codes(status, code):
    with pytest.raises(ExtractionError) as err:
        await run(
            lambda _: httpx.Response(status, text="secret upstream body sk-or-v1-leak"), attempts=1
        )
    assert err.value.code == code
    assert "secret upstream body" not in err.value.message + (err.value.hint or "")
    assert FAKE_KEY not in err.value.message


async def test_timeout_and_network_errors():
    def timeout(_):
        raise httpx.ReadTimeout("slow")

    def network(_):
        raise httpx.ConnectError("down")

    with pytest.raises(ExtractionError) as err:
        await run(timeout, attempts=1)
    assert err.value.code == "upstream_timeout"
    with pytest.raises(ExtractionError) as err:
        await run(network, attempts=1)
    assert err.value.code == "upstream_network"


async def test_error_object_with_http_200_is_handled():
    body = {"error": {"code": 402, "message": "no credits"}}
    with pytest.raises(ExtractionError) as err:
        await run(lambda _: httpx.Response(200, json=body), attempts=1)
    assert err.value.code == "upstream_credit"


@pytest.mark.parametrize(
    "body", [{"choices": []}, {"choices": [{"message": {"content": ""}}]}, ["x"], {"nope": 1}]
)
async def test_unexpected_shapes_are_bad_output(body):
    with pytest.raises(ExtractionError) as err:
        await run(lambda _: httpx.Response(200, json=body), attempts=1)
    assert err.value.code == "bad_model_output"


async def test_non_json_body():
    with pytest.raises(ExtractionError) as err:
        await run(lambda _: httpx.Response(200, text="<html>gateway</html>"), attempts=1)
    assert err.value.code == "bad_model_output"


async def test_retry_recovers_from_truncated_output():
    calls = []

    def handler(_):
        calls.append(1)
        if len(calls) == 1:
            return completion_response('{"items": [{"description": "x"', finish="length")
        return completion_response(MODEL_JSON)

    draft = await run(handler)
    assert len(calls) == 2 and len(draft.items) == 2


async def test_retry_recovers_from_server_error_and_gives_up_after_limit():
    calls = []

    def flaky(_):
        calls.append(1)
        return httpx.Response(502) if len(calls) == 1 else completion_response(MODEL_JSON)

    assert (await run(flaky)).vendor
    calls.clear()

    def always_down(_):
        calls.append(1)
        return httpx.Response(500)

    with pytest.raises(ExtractionError):
        await run(always_down, attempts=3)
    assert len(calls) == 3


async def test_auth_errors_are_not_retried():
    calls = []

    def handler(_):
        calls.append(1)
        return httpx.Response(401)

    with pytest.raises(ExtractionError):
        await run(handler, attempts=3)
    assert len(calls) == 1


async def test_missing_key_is_a_controlled_error_and_makes_no_request():
    def boom(_):
        raise AssertionError("must not call the network without a key")

    client = OpenRouterClient(
        make_settings(openrouter_api_key=None), transport=httpx.MockTransport(boom)
    )
    with pytest.raises(Exception) as err:
        await client.complete(prompt="p", image_data_url="data:image/jpeg;base64,AA==")
    assert getattr(err.value, "code", None) == "api_key_missing"


@pytest.mark.parametrize("placeholder", ["", "   ", "sk-or-v1-YOUR-KEY-HERE", "changeme"])
def test_placeholder_keys_count_as_missing(placeholder):
    assert make_settings(openrouter_api_key=placeholder).api_key_configured is False


def test_settings_repr_never_shows_the_key():
    assert FAKE_KEY not in repr(make_settings()) and FAKE_KEY not in str(
        make_settings().model_dump()
    )
