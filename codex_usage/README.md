# Codex Usage Indicator

Локальний Python/GTK індикатор квот і токенів Codex для Ubuntu.

Дані читаються зі службових `token_count` і `turn_context` у
`~/.codex/sessions/**/rollout-*.jsonl`. Індикатор не читає `auth.json`, не
викликає приватні API та не зберігає тексти розмов.

Показує 5-годинну і 7-денну квоти, час скидання, план, час останнього snapshot,
а також токени за сьогодні, сім днів, поточний і три попередні місяці. Cached input
входить до input tokens і показується окремо, але не додається до total повторно.

## Оцінка вартості

Це API-equivalent оцінка, а не фактичний рахунок підписки Codex. Використовуються
стандартні API-ціни OpenAI за 1 млн токенів:

| Модель | Input | Cached input | Output |
|---|---:|---:|---:|
| GPT-6.3 Astra | $8.00 | $0.40 | $40.00 |
| GPT-6.2 Sol | $2.00 | $0.10 | $10.00 |
| GPT-6.2 Astra | $8.00 | $0.40 | $40.00 |
| GPT-6 Astra | $10.00 | $1.00 | $50.00 |
| GPT-6 Sol | $2.00 | $0.20 | $10.00 |
| GPT-6.1 Sol | $2.00 | $0.10 | $10.00 |
| GPT-6.1 Terra | $1.00 | $0.05 | $5.00 |
| GPT-6 Luna | $0.10 | $0.01 | $0.50 |
| GPT-5.5 | $5.00 | $0.50 | $30.00 |
| GPT-5.6 Sol | $5.00 | $0.50 | $30.00 |
| GPT-5.6 Terra | $2.00 | $0.20 | $12.00 |
| GPT-5.6 Luna | $0.20 | $0.02 | $1.20 |
| GPT-5.4 | $2.50 | $0.25 | $15.00 |
| GPT-5.4 mini | $0.75 | $0.075 | $4.50 |

Для GPT-5.4, GPT-5.5, GPT-5.6 та GPT-6 виклики понад 272K input tokens рахуються з
офіційними множниками 2× для input/cached input та 1.5× для output.

Тариф визначається за часом запису в журналі. Зміни застосовуються з 00:00 UTC.
Для GPT-5.6 Terra і Luna тарифи змінилися 2026-07-30. Для GPT-5.6 Sol з 2026-08-21
до 2026-11-21 включно використовується акційний тариф ($4.00 / $0.40 / $20.00).
Повернення до звичайної ціни з 2026-11-22 є припущенням. OpenAI гарантувала
знижку щонайменше до 2026-11-21, точну дату завершення акції не підтверджено.

GPT-6 Astra використовується з 2026-09-03.
GPT-6 Sol і Luna використовуються з 2026-09-22; GPT-6.1 Sol — з 2026-09-29,
GPT-6.1 Terra — з 2026-10-26. Тарифи GPT-6.2 Sol і Astra діють з 2026-11-17.
Для GPT-6.3 Astra тариф застосовується з 2026-12-11.
Ціни відповідають Standard tier. Fast, Batch,
Flex, регіональна надбавка й cache writes не враховуються. Cached input у логах
вважається cache read зі знижкою 90%, а для GPT-6.1 Sol і Terra, GPT-6.2 Sol і Astra та GPT-6.3 Astra — 95%.

Джерела цін: [GPT-5.5](https://developers.openai.com/api/docs/models/gpt-5.5/),
[GPT-5.4](https://developers.openai.com/api/docs/models/gpt-5.4),
[GPT-5.4 mini](https://developers.openai.com/api/docs/models/gpt-5.4-mini),
[GPT-6 Astra](https://developers.openai.com/api/docs/models/gpt-6-astra),
[GPT-6 Sol](https://developers.openai.com/api/docs/models/gpt-6-sol),
[GPT-6.1 Sol](https://developers.openai.com/api/docs/models/gpt-6.1-sol),
[GPT-6.1 Terra](https://developers.openai.com/api/docs/models/gpt-6.1-terra),
[GPT-6 Luna](https://developers.openai.com/api/docs/models/gpt-6-luna),
[GPT-6.3 Astra](https://developers.openai.com/api/docs/models/gpt-6.3-astra),
[GPT-5.6 Sol](https://developers.openai.com/api/docs/models/gpt-5.6-sol),
[GPT-5.6 pricing](https://developers.openai.com/api/docs/pricing),
[історія змін](https://developers.openai.com/api/docs/changelog).

## Перевірка

```bash
python3 -m unittest -v test_codex_usage.py
```

## Запуск вебпанелі (macOS та Linux)

Для запуску вебпанелі потрібен Python 3:

```bash
python3 dashboard.py
```

Для читання стиснених журналів `.jsonl.zst` потрібна утиліта `zstd` у `PATH`.
Без неї вебпанель пропускає стиснені журнали, тому статистика може бути неповною.
На macOS з Homebrew її можна встановити командою `brew install zstd`.
На Ubuntu `install.sh` встановлює `zstd` разом з індикатором. Для окремого запуску
вебпанелі на Ubuntu достатньо встановити `zstd` командою `sudo apt install zstd`, якщо Python 3 уже є.

За замовчуванням відкривається `http://127.0.0.1:8765/`. Якщо порт зайнятий або ви хочете запустити її паралельно з іншим інструментом:

```bash
python3 dashboard.py --port 8766
```

Також можна задати порт через змінну середовища: `export CODEX_DASHBOARD_PORT=8766`.

## Встановлення GTK-індикатора (Ubuntu / Linux)

Для системного трею Ubuntu:

```bash
chmod +x install.sh
./install.sh
codex-usage
```

Після встановлення вебпанель також доступна як:

```bash
codex-usage-dashboard
# або:
codex-usage-dashboard --port 8766
```

Вона відкриває браузер, читає локальні журнали Codex і завершується через `Ctrl+C` у терміналі. Показує 7, 30 або 90 днів, розподіл за моделями та деталізацію вибраного дня. Зовнішні бібліотеки й зовнішні мережеві сервіси не використовуються. Інсталятор навмисно не налаштовує автозапуск.

## Видалення (Ubuntu / Linux)

```bash
bash uninstall.sh
```
