"""Runs INSIDE the Unreal Editor (UE 5.6) via -ExecutePythonScript.

Imports the Russian VO WAVs listed in the manifest as SoundWaves at the same
/Game paths as the game's originals, and sets them up like the originals:
RADA compression, SoundClass /Game/SH/Sounds/SoundMixing/SoundClasses/SC_Voice.

SC_Voice is created here only as a placeholder so the reference resolves; it is
removed from the cooked output before packing, so the game's own SC_Voice is used.

Manifest path is read from the HELA_MANIFEST environment variable.
"""
import json
import os

import unreal

SOUND_CLASS_DIR = "/Game/SH/Sounds/SoundMixing/SoundClasses"
SOUND_CLASS_NAME = "SC_Voice"


def log(msg):
    unreal.log_warning(f"[HelaRU] {msg}")  # warning level so it stands out in the log


def ensure_sound_class():
    path = f"{SOUND_CLASS_DIR}/{SOUND_CLASS_NAME}"
    if unreal.EditorAssetLibrary.does_asset_exist(path):
        return unreal.EditorAssetLibrary.load_asset(path)
    tools = unreal.AssetToolsHelpers.get_asset_tools()
    sc = tools.create_asset(SOUND_CLASS_NAME, SOUND_CLASS_DIR, unreal.SoundClass, unreal.SoundClassFactory())
    unreal.EditorAssetLibrary.save_loaded_asset(sc)
    log(f"created placeholder {path}")
    return sc


def main():
    manifest = json.load(open(os.environ["HELA_MANIFEST"], encoding="utf-8"))
    sound_class = ensure_sound_class()

    tasks = []
    for item in manifest:
        t = unreal.AssetImportTask()
        t.filename = item["wav"]
        t.destination_path = item["dest_path"]
        t.destination_name = item["name"]
        t.automated = True
        t.replace_existing = True
        t.save = False
        tasks.append(t)
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks(tasks)

    ok = 0
    for item, t in zip(manifest, tasks):
        path = f"{item['dest_path']}/{item['name']}"
        wave = unreal.EditorAssetLibrary.load_asset(path)
        if not isinstance(wave, unreal.SoundWave):
            log(f"FAILED to import {item['wav']} -> {path}")
            continue
        wave.set_editor_property("sound_class_object", sound_class)
        # ESoundAssetCompressionType::RADAudio ("RAD Audio") -> RAD_AUDIO in Python
        wave.set_editor_property("sound_asset_compression_type", unreal.SoundAssetCompressionType.RAD_AUDIO)
        unreal.EditorAssetLibrary.save_loaded_asset(wave, only_if_is_dirty=False)
        log(f"imported {path}: {wave.get_editor_property('duration'):.2f}s, "
            f"{wave.get_editor_property('num_channels')} ch")
        ok += 1
    log(f"done: {ok}/{len(manifest)} imported")


main()
