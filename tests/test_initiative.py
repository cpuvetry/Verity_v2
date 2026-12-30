import time

from test_chat import run
from test_orb import make_orb

from verity.ai import client
from verity.app.conversation import Conversation
from verity.character import initiative
from verity.ui.chat import ChatWindow

NOON = time.mktime((2026, 12, 30, 12, 0, 0, 0, 0, -1))


def test_rules(tmp_path):
    character = make_orb(tmp_path).character
    settings, times = character.settings, character.times
    assert not initiative.may_speak(settings, times, NOON)  # off by default
    settings.set(initiative=True, initiative_daily_cap=2)
    assert initiative.may_speak(settings, times, NOON)
    assert not initiative.may_speak(settings, times, NOON + 11 * 3600)  # 23:00
    times.set(unanswered=2)
    assert not initiative.may_speak(settings, times, NOON)
    times.set(unanswered=0)
    initiative.spoke(times, NOON)
    initiative.spoke(times, NOON)
    assert not initiative.may_speak(settings, times, NOON)
    assert initiative.may_speak(settings, times, NOON + 24 * 3600)
    assert initiative.is_goodbye("все, я пішов") and initiative.is_stop("та припини вже")
    assert not initiative.is_goodbye("як справи") and not initiative.is_stop("як справи")


def test_unprompted_line(tmp_path):
    sent, answer = [], ['{"situation": "normal", "emotion": "happy", "text": "Ти ще тут?"}']

    def fake(provider, messages, cancel):
        sent.append(messages)
        yield answer[0]

    chat, orb = ChatWindow(), make_orb(tmp_path)
    orb.show()
    conversation = Conversation(chat, orb, client.Provider("x", "m"), fake)
    conversation.speak_up()  # switched off: no request
    assert not sent and conversation.speak_timer.isActive()
    conversation.speak_up(test=True)
    run(conversation)
    assert conversation.history == [{"role": "assistant", "content": "Ти ще тут?", "emotion": "happy"}]
    assert conversation.note.isVisible() and conversation.note.text() == "Ти ще тут?"
    assert orb.character.times.get("unanswered") == 1 and not chat.busy
    conversation.send("так")
    run(conversation)
    assert orb.character.times.get("unanswered") == 0 and not conversation.note.isVisible()
    answer[0] = '{"situation": "serious", "emotion": "sad", "text": "Мені шкода."}'
    conversation.send("мене звільнили")
    run(conversation)
    assert conversation._muted
    conversation.note.close()
    orb.close()
