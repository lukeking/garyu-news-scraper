"""`src/term_consistency.py`：詞根怎麼比對、什麼算不一致。案例取自 2026-12-21 的術語庫。"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from src import term_consistency as tc  # noqa: E402

KB = {"パーティ": "隊伍", "ジョブ": "職業", "エーテル": "乙太", "FC": "公會", "アクション": "技能"}


def test_base_terms_longest_first_and_only_contained():
    kb = {**KB, "パーティ募集": "招募板"}
    assert tc.base_terms_for("パーティ募集リスト", kb) == [("パーティ募集", "招募板")]
    assert tc.base_terms_for("リミテッドジョブ", kb) == [("ジョブ", "職業")]
    assert tc.base_terms_for("オメガ", kb) == []


def test_term_is_not_its_own_base():
    assert tc.base_terms_for("パーティ", KB) == []


def test_single_character_base_is_ignored():
    assert tc.base_terms_for("極ゼロムス", {"極": "極"}) == []


def test_ascii_base_must_match_whole_word():
    assert tc.base_terms_for("FCハウス", KB) == [("FC", "公會")]
    assert tc.base_terms_for("FCX", KB) == []


def test_mismatch_flags_party_list():
    found = tc.find_mismatches({"パーティリスト": "小隊列表"}, KB, frozenset())
    assert found == [("パーティリスト", "小隊列表", "パーティ", "隊伍")]


def test_translation_with_base_translation_or_original_passes():
    new = {"パーティリスト": "隊伍列表", "アクションスピード": "アクションスピード", "FCハウス": "FC房屋"}
    assert tc.find_mismatches(new, KB, frozenset()) == []


def test_base_from_same_batch_counts():
    new = {"ホットバー": "熱鍵欄", "ホットバー設定": "快捷列設定"}
    assert tc.find_mismatches(new, {}, frozenset()) == [("ホットバー設定", "快捷列設定", "ホットバー", "熱鍵欄")]


def test_exception_pair_is_skipped():
    new = {"エーテルチェア": "以太椅"}
    assert tc.find_mismatches(new, KB, frozenset({("エーテルチェア", "エーテル")})) == []
    assert tc.find_mismatches(new, KB, frozenset()) == [("エーテルチェア", "以太椅", "エーテル", "乙太")]


def test_prompt_block_lists_each_base_once():
    block = tc.prompt_block(["パーティリスト", "パーティ編成", "オメガ"], KB)
    assert block.count("パーティ → 隊伍") == 1
    assert "ジョブ" not in block
    assert tc.prompt_block(["オメガ"], KB) == ""
