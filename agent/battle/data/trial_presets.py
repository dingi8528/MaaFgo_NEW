"""Shared read-only trial resources for the battle runner and PC editor."""
from pathlib import Path

BUNDLED_BATTLE_PRESETS = frozenset({
    "地狱的试炼_202610_阿兹赖尔.json",
    "地狱的试炼_202610_补贯通.json",
    "地狱的试炼_202611_天魔轰临_枪AE双核.json",
    "地狱的试炼_202611_天魔轰临_冠妖兰莉莉丝.json",
    "地狱的试炼_202611_天魔轰临_阶段续航.json",
    "地狱的试炼_202612_全任务_B1_农神队_指定击杀9T.json",
    "地狱的试炼_202612_全任务_B2_农神队_善属性生还5T.json",
    "地狱的试炼_202701_地狱厨房_U所长梅林9T.json",
})


def trial_preset_path(root: Path, name: str) -> Path | None:
    if name not in BUNDLED_BATTLE_PRESETS:
        return None
    for folder in (root / "assets/resource/base", root / "resource/base"):
        preset = folder / "battle_presets" / name
        if preset.is_file() and not preset.is_symlink() and preset.resolve().is_relative_to(root.resolve()):
            return preset
    return None
