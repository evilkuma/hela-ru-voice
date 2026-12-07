# Сборка из исходников

Нужна своя копия игры: все исходные данные извлекаются из неё. Команды выполняются в PowerShell из корня репозитория.
Промежуточные файлы исключены через `.gitignore`.

## Что понадобится

- Windows, видеокарта NVIDIA, Python 3.11, ffmpeg в `PATH`
- Unreal Engine **5.6** (игра собрана на 5.6.1) и Visual Studio 2022 Build Tools с C++
- [retoc](https://github.com/trumank/retoc) и [repak](https://github.com/trumank/repak) в `PATH`
- [UE4SS v4.0.0](https://github.com/UE4SS-RE/RE-UE4SS/releases/tag/v4.0.0)

```powershell
python -m venv venv; .\venv\Scripts\Activate.ps1
pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu128
pip install -r requirements.txt
$env:PYTHONUTF8 = "1"

$paks = "C:\Program Files (x86)\Steam\steamapps\common\Hela\Hela\Content\Paks"
$ue   = "C:\Program Files\Epic Games\UE_5.6"
$proj = "$PWD\ue\Hela\Hela.uproject"
$game = "extracted\legacy\Hela\Content\SH"
$loc  = "extracted\pak\Hela\Content\Localization\Game"
New-Item -ItemType Directory -Force translation, audio_en\raw, audio_en\voice, mod\out | Out-Null
```

Если мод уже установлен, перед извлечением уберите `zzz_HelaRU*` из `Paks`, иначе вместо оригинала извлечётся русская озвучка.

## 1. Извлечение

```powershell
foreach ($f in "Sounds/Cutscenes/VO", "Sounds/Cutscenes/Subtitle", "Quests/Dialogue") {
  retoc to-legacy --no-shaders --no-script-objects -f $f $paks extracted\legacy
}
repak unpack -f -i "Hela/Content/Localization/Game" -o extracted\pak "$paks\Hela-Windows.pak"
```

## 2. Декодер RADA

В «x64 Native Tools Command Prompt for VS 2022», из папки `tools\radadec`:

```bat
set SDK=C:\Program Files\Epic Games\UE_5.6\Engine\Source\Runtime\RadAudioCodec\SDK
cl /O2 /EHsc /MD /std:c++17 /DRADA_WRAP=UERA /I"%SDK%\Include" rada_to_wav.cpp "%SDK%\Lib\radaudio_decoder_win64.lib"
```

Голос лежит в центральном канале 5.1:

```powershell
Get-ChildItem "$game\Sounds\Cutscenes\VO" -Recurse -Filter *.uexp | ForEach-Object {
  $b = $_.FullName -replace '\.uexp$', ''; $n = $_.BaseName
  .\tools\radadec\rada_to_wav.exe "$b.uexp" "$b.ubulk" "audio_en\raw\$n.wav"
  ffmpeg -y -loglevel error -i "audio_en\raw\$n.wav" -af "pan=mono|c0=FC" "audio_en\voice\$n.wav"
}
```

## 3. Кат-сцены

```powershell
python scripts\locres_subtitles.py "$game\Sounds\Cutscenes\Subtitles" $loc translation\subtitles_official_ru.json ru
python scripts\build_dub_script.py translation\subtitles_official_ru.json dub
python scripts\align.py dub\dub_script.json audio_en\voice dub\timing.json
python scripts\refine_timing.py dub\timing.json audio_en\voice
python scripts\tts_scene.py dub\timing.json dub\refs dub\out_ru --voices dub\voices.json all
python scripts\make_game_wavs.py dub\timing.json dub\out_ru dub\game_wav
```

Голоса задаются в `dub\voices.json`; по умолчанию это встроенные голоса XTTS. Вместо встроенного голоса можно
указать `{"ref": "<имя>"}` и положить образец `dub\refs\<имя>.wav`. `make_refs.py` умеет вырезать образцы из
оригинальной озвучки, но клонировать голос реального человека и публиковать результат стоит только с его согласия.

## 4. Диалоги

Голоса персонажей задаются в `dialogue\voices.json`: `speaker` — встроенный голос XTTS, `ref` — образец из `dub\refs`.
Подобрать голос помогает `scripts\voice_samples.py`: он читает одну фразу несколькими голосами.

```powershell
python scripts\dialogue_text.py "$game\Quests\Dialogue" $loc dialogue\all.json
python scripts\tts_dialogue.py dialogue\all.json dialogue\voices.json dub\refs dialogue\wav
python scripts\qa_dialogue.py dialogue\all.json dialogue\wav
```

`qa_dialogue.py --delete` удаляет подозрительные дубли, повторный запуск `tts_dialogue.py` создаёт только их.

## 5. Импорт, cook и упаковка

```powershell
$ed = "$ue\Engine\Binaries\Win64\UnrealEditor-Cmd.exe"
foreach ($m in "dub\game_wav\manifest.json", "dialogue\wav\manifest.json") {
  $env:HELA_MANIFEST = "$PWD\$m"
  & $ed $proj -run=pythonscript -script="$PWD\scripts\ue_import.py" -unattended -nosplash -nullrhi -stdout
}
& $ed $proj -run=cook -targetplatform=Windows -unattended -nosplash -stdout
```

Импорт может завершиться с кодом 1 из-за сообщения о декодере `BINKA`. Ориентируйтесь на строку
`[HelaRU] done: N/N imported` в выводе.

```powershell
$cooked = "ue\Hela\Saved\Cooked\Windows\Hela\Content"
$vo = "mod\staging\Hela\Content\SH\Sounds\Cutscenes"; $dlg = "mod\staging_dlg\Hela\Content"
New-Item -ItemType Directory -Force $vo, $dlg | Out-Null
Copy-Item "$cooked\SH\Sounds\Cutscenes\VO" $vo -Recurse
Copy-Item "$cooked\HelaRU" $dlg -Recurse
retoc to-zen --version UE5_6 mod\staging mod\out\zzz_HelaRU_P.utoc
retoc to-zen --version UE5_6 mod\staging_dlg mod\out\zzz_HelaRUDlg_P.utoc
```

Не добавляйте в контейнер `SC_Voice`: это заглушка, она подменила бы звуковой класс игры.

## 6. Архив релиза

```powershell
powershell -File scripts\make_release.ps1 -UE4SS <папка с распакованным UE4SS> -Version 1.0.0
```
