# Сторонние компоненты

| Компонент | Где используется | Лицензия |
|---|---|---|
| [UE4SS](https://github.com/UE4SS-RE/RE-UE4SS) v4.0.0 | входит в архив релиза, в репозитории его нет | MIT, текст лежит в `ue4ss/LICENSE` внутри архива |
| [XTTS-v2](https://huggingface.co/coqui/XTTS-v2) | генерация речи | Coqui Public Model License, только некоммерческое использование модели и её результатов |
| [coqui-tts](https://github.com/idiap/coqui-ai-TTS), [faster-whisper](https://github.com/SYSTRAN/faster-whisper) | сборка | см. репозитории проектов |
| [retoc](https://github.com/trumank/retoc), [repak](https://github.com/trumank/repak) | сборка, скачиваются отдельно | см. репозитории проектов |
| Unreal Engine 5.6, RAD Audio SDK | сборка, устанавливаются отдельно | Unreal Engine EULA |

`tools/radadec/rada_to_wav.cpp` линкуется с библиотекой RAD Audio из установленного Unreal Engine.
Заголовки, библиотека и собранный exe здесь не распространяются.

Права на Hela: of Mice & Magic, включая тексты, персонажей и оригинальную озвучку, принадлежат их владельцам.
Распакованные файлы игры и записи оригинальных голосов в репозиторий не входят.
