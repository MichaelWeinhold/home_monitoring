import json
from collections.abc import Callable

import httpx
import pytest

from giveaway_agent.graph import GRAPH, Graph, GraphError

Handler = Callable[[httpx.Request], httpx.Response]


def graph(handler: Handler, slept: list[float] | None = None) -> Graph:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    pauses = slept if slept is not None else []
    return Graph(client, lambda: "token", sleep=pauses.append)


def message(identifier: str) -> dict[str, object]:
    return {
        "id": identifier,
        "subject": f"subject {identifier}",
        "from": {"emailAddress": {"name": "Shop", "address": "news@shop.example"}},
        "receivedDateTime": "2026-11-01T10:00:00Z",
        "body": {"contentType": "text", "content": "Hallo"},
        "internetMessageHeaders": [{"name": "List-Unsubscribe", "value": "<mailto:x>"}],
    }


def test_messages_follow_every_page_with_text_bodies_and_immutable_ids() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if "skip" in str(request.url):
            return httpx.Response(200, json={"value": [message("b")]})
        page = {"value": [message("a")], "@odata.nextLink": f"{GRAPH}/me/messages?skip=1"}
        return httpx.Response(200, json=page)

    found = list(graph(handler).messages("inbox"))

    assert [item.id for item in found] == ["a", "b"]
    assert found[0].unsubscribe
    assert seen[0].headers["Authorization"] == "Bearer token"
    assert 'IdType="ImmutableId"' in seen[0].headers["Prefer"]
    assert 'outlook.body-content-type="text"' in seen[0].headers["Prefer"]


def test_a_next_link_off_graph_is_refused() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        page = {"value": [], "@odata.nextLink": "https://evil.example/steal"}
        return httpx.Response(200, json=page)

    with pytest.raises(GraphError, match="outside"):
        list(graph(handler).messages("inbox"))


def test_a_missing_folder_is_created_part_by_part() -> None:
    created: list[tuple[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(200, json={"value": []})
        name = json.loads(request.content)["displayName"]
        created.append((request.url.path, name))
        return httpx.Response(201, json={"id": f"id-{name}", "displayName": name})

    client = graph(handler)

    assert client.folder("Giveaways/Gewonnen", create=True) == "id-Gewonnen"
    assert created == [
        ("/v1.0/me/mailFolders", "Giveaways"),
        ("/v1.0/me/mailFolders/id-Giveaways/childFolders", "Gewonnen"),
    ]
    assert client.folder("Giveaways/Gewonnen", create=True) == "id-Gewonnen"
    assert len(created) == 2


def test_a_missing_folder_is_not_created_unless_asked() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        return httpx.Response(200, json={"value": []})

    assert graph(handler).folder("Nope", create=False) is None


def test_a_well_known_folder_needs_no_lookup() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("no request")

    assert graph(handler).folder("deleteditems", create=False) == "deleteditems"


def test_a_folder_name_with_a_quote_is_escaped_in_the_filter() -> None:
    filters: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        filters.append(request.url.params["$filter"])
        return httpx.Response(200, json={"value": [{"id": "x", "displayName": "Mike's"}]})

    graph(handler).folder("Mike's", create=False)

    assert filters == ["displayName eq 'Mike''s'"]


def test_throttling_is_retried_after_the_stated_wait() -> None:
    answers = iter(
        [
            httpx.Response(429, headers={"Retry-After": "7"}, json={}),
            httpx.Response(200, json={"id": "moved"}),
        ]
    )
    slept: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        return next(answers)

    assert graph(handler, slept).move("m", "deleteditems") == "moved"
    assert slept == [7.0]


def test_a_refused_request_names_the_graph_error_code() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": {"code": "ErrorItemNotFound"}})

    with pytest.raises(GraphError, match="404 ErrorItemNotFound"):
        graph(handler).move("m", "deleteditems")


def test_the_mailbox_address_falls_back_to_the_principal_name() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = {"displayName": "M", "mail": None, "userPrincipalName": "Giveaways@Outlook.example"}
        return httpx.Response(200, json=body)

    assert graph(handler).me().address == "giveaways@outlook.example"


def test_a_network_drop_is_retried_then_named_as_a_graph_error() -> None:
    attempts: list[httpx.Request] = []
    slept: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(request)
        raise httpx.ConnectError("network is unreachable", request=request)

    with pytest.raises(GraphError, match="ConnectError: network is unreachable"):
        graph(handler, slept).move("m", "deleteditems")

    assert len(attempts) == 5
    assert slept == [1.0, 2.0, 4.0, 8.0]


def test_a_network_drop_that_heals_is_not_noticed() -> None:
    answers = iter([None, httpx.Response(200, json={"id": "moved"})])

    def handler(request: httpx.Request) -> httpx.Response:
        answer = next(answers)
        if answer is None:
            raise httpx.ReadTimeout("timed out", request=request)
        return answer

    assert graph(handler).move("m", "deleteditems") == "moved"
