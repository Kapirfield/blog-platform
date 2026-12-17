"""Small multinomial Naive Bayes baseline with Russian word prefixes."""

import re
from collections import Counter
from math import log


def features(text):
    return [
        word[:5] for word in re.findall("[а-я]{3,}", text.lower().replace("ё", "е"))
    ]


def train(samples):
    return {label: Counter(features(text)) for label, text in samples.items()}


tones = train(
    {
        "positive": "радость радостный отлично отличный прекрасно прекрасный успех счастье счастливый люблю любовь хороший хорошо победа восторг понравилось чудесный великолепно спасибо добрый лучший классно",
        "negative": "ужасно ужасный плохо плохой ненавижу ненависть грустно грусть провал кошмар разочарование печаль боль злость катастрофа трагедия отвратительно смерть страх жестокость",
        "neutral": "сегодня новости отчет статья город проект данные информация опубликован работа исследование расписание событие время встреча обзор технология python",
    }
)
ages = train(
    {
        6: "испуг страшный страх тревога",
        12: "драка дрались насилие битва война сражение",
        16: "алкоголь сигареты курение кровь убийство жестокость",
        18: "порнография наркотики героин эротика сексуальный пытки самоубийство расчленение",
    }
)


def predict(model, words, default):
    vocabulary = set().union(*model.values())
    known = [w for w in words if w in vocabulary]
    if not known:
        return default

    def score(label):
        counts = model[label]
        denominator = sum(counts.values()) + len(vocabulary)
        return sum(log((counts[w] + 1) / denominator) for w in known)

    return max(model, key=score)


def analyze(title, content):
    words = features(title + " " + content)
    # Keep the highest warning even if milder topics occur more often.
    age = max((predict(ages, [word], 0) for word in set(words)), default=0)
    return predict(tones, words, "neutral"), age
