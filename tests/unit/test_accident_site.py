"""spec 021 Unit 5（T018）：`locate()` 從內文定位路口、路段或定位不到。句子都是測試自己寫的字面值，
不讀參考集；路名照字面、不展開共用的字尾（已定 2026-12-05）。錯的地點比沒有地點更糟（SC-002 的 Gate）。"""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from src.accident_site import locate, normalize_road, unlocated  # noqa: E402


def roads(text):
    loc = locate(text)
    assert loc["level"] == "intersection", loc
    return loc["roads"]


# ── 路口的四種寫法 ─────────────────────────────────────

def test_a_and_b_kou_where_b_ends_in_jie():
    assert roads("高雄市苓雅區光華二路與建國街口今天下午發生車禍，一人受傷。") == ["光華二路", "建國街"]


def test_a_and_b_lukou_after_a_numbered_section():
    assert roads("台北市大安區信義路與建國南路一段路口今晨發生事故。") == ["信義路", "建國南路1段"]


def test_b_ending_in_lu_keeps_its_lu_before_kou():
    assert roads("左營區博愛二路與文自路口發生車禍。") == ["博愛二路", "文自路"]


def test_comma_form_keeps_the_shared_suffix_literal():
    assert roads("高雄市新興區中正、民生路口今天發生擦撞。") == ["中正", "民生路"]


@pytest.mark.parametrize("slash", ["/", "／"])
def test_slash_with_jiaocha_lukou(slash):
    assert roads(f"新北市板橋區文化路{slash}民生路交岔路口昨天發生車禍。") == ["文化路", "民生路"]


def test_he_with_kou():
    assert roads("員警在中正路和成功街口攔下一輛機車。") == ["中正路", "成功街"]


def test_lane_kou_keeps_the_lane():
    assert roads("桃園市中壢區中央西路與中央西路25巷口發生車禍。") == ["中央西路", "中央西路25巷"]


def test_full_width_digits_in_a_lane_become_ascii():
    assert roads("桃園市中壢區中央西路與中央西路２５巷口發生車禍。") == ["中央西路", "中央西路25巷"]


# ── 路名的左邊界：多吃一個字就是定錯 ───────────────────────────

def test_preposition_before_a_is_not_part_of_the_road():
    assert roads("一名女騎士在公園路與福德街口停等紅燈時被撞。") == ["公園路", "福德街"]


def test_preposition_characters_inside_a_road_name_are_kept():
    assert roads("一輛機車在自由路與經國路口失控。") == ["自由路", "經國路"]
    assert roads("沿海路與中華路口發生車禍。") == ["沿海路", "中華路"]


def test_time_words_before_a_are_not_part_of_the_road():
    assert roads("今天下午中山路與民生路口發生車禍。") == ["中山路", "民生路"]


def test_a_verb_before_a_four_character_run_after_punctuation_is_cut():
    assert roads("警方接獲報案，指民族一路與民生路口有車禍。") == ["民族一路", "民生路"]


@pytest.mark.parametrize("text", [
    "車輛經過中山路與民生路口時被撞。",
    "機車左轉中山路與民生路口時被撞。",
    "轎車駛入中山路與民生路口時闖紅燈。",
])
def test_verbs_before_a_are_not_part_of_the_road(text):
    assert roads(text) == ["中山路", "民生路"]


def test_road_names_starting_with_a_verb_character_are_kept():
    assert roads("指南路與新光路口發生車禍。") == ["指南路", "新光路"]
    assert roads("機車在行善路與東湖路口打滑。") == ["行善路", "東湖路"]


@pytest.mark.parametrize("text, want", [
    ("高雄市小港區沿海三路與中林路口發生車禍。", ["沿海三路", "中林路"]),
    ("台中市南屯區向上北路與文心路口發生車禍。", ["向上北路", "文心路"]),
    ("台北市南港區經貿二路與園區街口發生車禍。", ["經貿二路", "園區街"]),
])
def test_after_an_admin_unit_the_name_is_taken_as_is(text, want):
    assert roads(text) == want


def test_time_with_units_before_a_is_one_edge():
    assert roads("15時40分許中山路與民生路口發生車禍。") == ["中山路", "民生路"]


@pytest.mark.parametrize("text", [
    "沿中山路與民生路口左轉時被撞。",
    "高雄市苓雅區在中山路與民生路口發生車禍。",
])
def test_more_than_one_possible_left_edge_is_not_located(text):
    loc = locate(text)
    assert (loc["level"], loc["reason"]) == ("none", "no_location_in_text")


@pytest.mark.parametrize("text", [
    "機車沿建國路與轎車在路口發生碰撞。",
    "事故發生在中山路與民生路的路口。",
])
def test_b_must_be_one_road_name(text):
    loc = locate(text)
    assert (loc["level"], loc["reason"]) == ("none", "no_location_in_text")


def test_bare_a_is_only_trusted_before_the_enumeration_comma():
    loc = locate("高雄市新興區中正與民生路口發生車禍。")
    assert (loc["level"], loc["reason"]) == ("none", "no_location_in_text")


def test_four_characters_right_after_punctuation_are_not_trusted_as_a_road_name():
    loc = locate("據了解，目擊中正路與民生路口的車禍有三人。")
    assert (loc["level"], loc["reason"]) == ("none", "no_location_in_text")


def test_three_characters_right_after_punctuation_are_a_road_name():
    assert roads("羅斯福路與新生南路口發生車禍。") == ["羅斯福路", "新生南路"]


def test_four_characters_after_an_admin_unit_are_a_road_name():
    assert roads("台中市北屯區崇德十八路與文心路口發生車禍。") == ["崇德十八路", "文心路"]


def test_connector_character_inside_a_road_name_does_not_split_it():
    assert roads("中和路與永和路口發生車禍。") == ["中和路", "永和路"]


def test_bare_a_without_an_admin_unit_before_it_is_not_located():
    loc = locate("現場的汽車、機車路口停等區被撞。")
    assert (loc["level"], loc["reason"]) == ("none", "no_location_in_text")


def test_a_without_a_suffix_and_no_boundary_is_not_located():
    loc = locate("男子騎機車與公車路口擦撞。")
    assert (loc["level"], loc["reason"]) == ("none", "no_location_in_text")


def test_a_demonstrative_after_the_connector_is_not_a_road():
    loc = locate("機車行經中山路與這個路口時被撞。")
    assert (loc["level"], loc["reason"]) == ("none", "no_location_in_text")


def test_jiaocha_is_not_swallowed_into_a_road_name():
    loc = locate("中山路/民生交岔路口發生車禍。")
    assert loc["level"] == "none"


# ── 正規化：台／臺、段的中文數字 ──────────────────────────────

def test_tai_variant_and_section_numeral_are_normalised_in_located_roads():
    assert roads("臺中市西屯區臺灣大道三段與文心路口發生車禍。") == ["台灣大道3段", "文心路"]


@pytest.mark.parametrize("raw, want", [
    ("建國南路一段", "建國南路1段"),
    ("中山北路七段", "中山北路7段"),
    ("某某路十段", "某某路10段"),
    ("某某路十二段", "某某路12段"),
    ("某某路二十一段", "某某路21段"),
    ("臺灣大道", "台灣大道"),
    ("文化二路１８巷", "文化二路18巷"),
    ("四維二路", "四維二路"),
    ("自強一路", "自強一路"),
])
def test_normalize_road(raw, want):
    assert normalize_road(raw) == want


# ── 縣市與區：取不到就 null，不猜 ─────────────────────────────

def test_city_and_district_right_before_the_road():
    loc = locate("高雄市苓雅區光華二路與建國街口今天下午發生車禍。")
    assert (loc["city"], loc["district"]) == ("高雄市", "苓雅區")


def test_one_character_district_after_a_city():
    loc = locate("台南市東區長榮路與大學路口發生車禍。")
    assert (loc["city"], loc["district"]) == ("台南市", "東區")


def test_no_admin_unit_gives_null_city_and_district():
    loc = locate("員警在中正路和成功街口攔下一輛機車。")
    assert (loc["city"], loc["district"]) == (None, None)


# ── 路段：一條路名加門牌、里程或「路段」 ───────────────────────

@pytest.mark.parametrize("text, want", [
    ("台中市南區復興路三段100號前昨晚發生車禍。", ["復興路3段"]),
    ("國道1號北向120公里處發生追撞。", ["國道1號"]),
    ("臺61線北上30.5公里處發生車禍。", ["台61線"]),
    ("一輛轎車行經中山路二段路段時失控。", ["中山路2段"]),
])
def test_segment_needs_a_house_number_a_mileage_or_lu_duan(text, want):
    loc = locate(text)
    assert (loc["level"], loc["roads"]) == ("segment", want)


@pytest.mark.parametrize("text", [
    "騎士沿中山路往民族路方向行駛時與轎車碰撞。",
    "駕駛行經中山路時，不明原因撞上路燈。",
    "機車行經該路段時打滑。",
    "國道1號北向發生追撞。",
])
def test_a_bare_road_name_is_not_a_segment(text):
    loc = locate(text)
    assert (loc["level"], loc["reason"]) == ("none", "no_location_in_text")


# ── 一篇不只一件、沒有地點 ──────────────────────────────────

def test_two_different_intersections_cannot_be_told_apart():
    loc = locate("上午在中山路與民生路口發生一起車禍。下午又在成功路與和平路口發生另一起。")
    assert (loc["level"], loc["reason"], loc["roads"], loc["quote"]) == ("none", "multiple_events", [], None)


def test_two_different_segments_cannot_be_told_apart():
    loc = locate("中山路100號前發生車禍。另一起在民族路20號前。")
    assert (loc["level"], loc["reason"]) == ("none", "multiple_events")


def test_the_same_intersection_twice_is_one_place():
    text = "中山路與民生路口發生車禍。警方表示，民生路與中山路口的號誌正常。"
    loc = locate(text)
    assert (loc["level"], loc["roads"], loc["quote"]) == ("intersection", ["中山路", "民生路"], "中山路與民生路口發生車禍。")


def test_an_intersection_wins_over_a_segment():
    loc = locate("機車行經中山路100號後，在中山路與民生路口被撞。")
    assert (loc["level"], loc["roads"]) == ("intersection", ["中山路", "民生路"])


def test_text_without_a_place():
    loc = locate("一名男子騎機車自撞電桿，送醫不治。")
    assert loc == {"level": "none", "city": None, "district": None, "roads": [], "quote": None,
                   "source": "body", "reason": "no_location_in_text"}


def test_empty_text():
    assert locate("")["reason"] == "no_location_in_text"


# ── 依據的原句與來源 ──────────────────────────────────────

def test_quote_is_the_sentence_that_holds_the_place():
    text = "第一句沒有地點。高雄市苓雅區光華二路與建國街口今天發生車禍，一人受傷。第三句也沒有。"
    assert locate(text)["quote"] == "高雄市苓雅區光華二路與建國街口今天發生車禍，一人受傷。"


def test_quote_of_a_place_on_its_own_line():
    text = "標題沒有地點 - 某報\n員警在中正路和成功街口攔下一輛機車"
    assert locate(text)["quote"] == "員警在中正路和成功街口攔下一輛機車"


def test_source_defaults_to_body_and_follows_the_caller():
    text = "員警在中正路和成功街口攔下一輛機車。"
    assert locate(text)["source"] == "body"
    assert locate(text, source="title_summary")["source"] == "title_summary"


def test_unlocated_carries_the_reason_and_source():
    assert unlocated("title_only", "title_summary") == {
        "level": "none", "city": None, "district": None, "roads": [], "quote": None,
        "source": "title_summary", "reason": "title_only"}
