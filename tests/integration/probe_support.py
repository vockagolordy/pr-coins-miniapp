"""Exercise participant questions, staff replies and private in-app notices."""

import os
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from urllib.request import Request
from uuid import uuid4

from tests.integration.probe_auth import ORIGIN, TOKEN, Client
from tests.integration.probe_server import serve


def verify():
    with (
        patch.dict(os.environ, PRCOINS_REVIEW_KEY=TOKEN, MINI_APP_URL=ORIGIN),
        serve("local-test", "0") as server,
    ):
        admin, organizer, volunteer, participant, other = (Client(server) for _ in range(5))
        for client, uid in zip((admin, organizer, volunteer, participant, other), range(990001, 990006)):
            client.login(uid)
        own = "/me/questions"
        staff = "/staff/questions"

        def write(client, path, message, status, key=None):
            return client.call(path, status, {"text": message}, **{"Idempotency-Key": key or uuid4().hex})

        write(other, own, "Not registered", 403)
        other.call("/me/registration", data={"full_name": "Другой участник"})
        Client(server).call(own, 401)
        for client in (volunteer, participant, other):
            client.call(staff, 403)
        for client in (volunteer, organizer, admin):
            write(client, own, "Wrong role", 403)

        write(participant, own, " \n ", 422)
        write(participant, own, "x" * 2001, 422)
        key = uuid4().hex
        question = "Где проходит регистрация?"
        first = write(participant, own, question, 201, key)
        assert write(participant, own, question, 201, key) == first
        write(participant, own, "Changed question", 409, key)
        question_id = first["id"]
        answer_path = f"{staff}/{question_id}/answer"
        read_path = f"{own}/{question_id}/read"
        assert not participant.call(own + "?unread=true")
        assert participant.call(own)[0]["question"] == question
        assert not other.call(own)
        assert admin.call(staff + "?answered=false") == organizer.call(staff)
        assert admin.call(staff)[0]["participant_name"] == "Тестовый участник"
        assert not organizer.call(staff + "?answered=true")
        write(volunteer, answer_path, "Forbidden", 403)
        write(participant, answer_path, "Forbidden", 403)
        other.call(read_path, 404, {})
        participant.call(read_path, 404, {})

        texts = ("Ответ администратора", "Ответ организатора")
        keys = (uuid4().hex, uuid4().hex)
        with ThreadPoolExecutor() as pool:
            futures = [
                pool.submit(write, client, answer_path, message, (200, 409), key)
                for client, message, key in zip((admin, organizer), texts, keys)
            ]
            results = [future.result() for future in futures]
        assert sum(result == first for result in results) == 1
        winner = results.index(first)
        loser = results[1 - winner]
        assert loser["detail"]["code"] == "question_answered"
        winner_client = (admin, organizer)[winner]
        assert write(winner_client, answer_path, texts[winner], 200, keys[winner]) == first
        rows = participant.call(own + "?unread=true")
        assert len(rows) == 1 and rows[0]["answer"] == texts[winner]
        assert rows[0]["answered_at"].endswith("+03:00")
        assert not organizer.call(staff + "?answered=false")
        assert organizer.call(staff + "?answered=true")[0]["answer"] == texts[winner]
        assert not other.call(own + "?unread=true")
        other.call(read_path, 404, {})
        assert participant.call(own + "?unread=true") == rows

        second_device = Client(server)
        second_device.login(990004)
        assert second_device.call(own + "?unread=true") == rows
        for client in (second_device, participant):
            response = client.browser.open(_read_request(client, read_path), timeout=5)
            with response:
                assert response.status == 204 and not response.read()
        assert not participant.call(own + "?unread=true")
        assert second_device.call(own)[0]["answer"] == texts[winner]

        second = write(participant, own, "Ещё один вопрос", 201)
        assert participant.call(own + "?limit=1")[0]["id"] == second["id"]
        assert participant.call(f"{own}?before_id={second['id']}")[0]["id"] == question_id

    print("Question visibility, concurrent replies, private notices and read state verified.")


def _read_request(client, path):
    return Request(
        client.server + "/api/v1" + path,
        data=b"{}",
        headers={"Content-Type": "application/json", "Origin": ORIGIN, "X-CSRF-Token": client.csrf},
    )


if __name__ == "__main__":
    verify()
