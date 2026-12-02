---
description: "Кэти: проверить подключения и завести реестр YouTube-каналов"
argument-hint: "[@handle ...]"
---
Открой скилл katie. Задача — подготовить работу Кэти. Каналы из аргументов: `$ARGUMENTS` (может быть пусто).

1. Создай `~/.claude/youtube/{channels,snapshots,weeks,videos}` и `~/.claude/youtube/log.md`, если их нет.
2. Проверь источники и покажи таблицей «есть / нет / что сделать»:
   - Metricool: `getBrandSettings` → бренд, `blogId`, часовой пояс, какой YouTube-канал подключён (`youtubeData`).
   - vidIQ: `vidiq_user_channels` и `vidiq_balance` (оба бесплатно) → какие каналы видит, сколько кредитов, когда обновятся.
   - Снимок без ключей: `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/yt_snapshot.py <каналы>` — работает ли сеть до youtube.com.
   - `YOUTUBE_API_KEY` в окружении — есть / нет (значение не выводить).
   - ffmpeg (`ffmpeg -version`) — для обрезки шортс.
3. Для каждого канала без профиля: снимок → черновик `channels/<slug>.md` по шаблону
   `${CLAUDE_PLUGIN_ROOT}/templates/channel.md`, заполни всё, что видно из данных, остальное —
   максимум 5 вопросов владельцу одним сообщением.
4. В конце — какой канал главный и `Следующий шаг: /katie:audit <главный канал>`.
