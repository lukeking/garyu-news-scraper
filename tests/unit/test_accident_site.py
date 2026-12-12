"""spec 021 Unit 5（T018）、Unit 7（T024、T026）與 Unit 9（T030）：定位、讀警政署資料、抽取、比對與紀錄區塊。新聞句子都是
測試自己寫的字面值，不讀參考集；警政署的列取自公開資料（tests/fixtures/accident_site/police_*.csv）。錯的地點、接錯的紀錄比沒有更糟。"""
import copy
import csv
import io
import os
import sys
import zipfile

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from src.accident_site import (VEHICLE_KINDS, PoliceRefused, accident_date, accident_date_reason,  # noqa: E402
                               accident_facts, accident_time, casualties_in, casualty_check, compare, locate, mismatch_kind,
                               normalize_road, place_has, police_record_block, read_police, unlocated, vehicle_check,
                               vehicles_in)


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
    "5日中山路與民生路口發生車禍。", "晚間9時中山路與民生路口發生車禍。", "晚間9點中山路與民生路口發生車禍。",
    "苗栗縣中山路與民生路口發生車禍。", "三灣鄉中山路與民生路口發生車禍。", "頭份鎮中山路與民生路口發生車禍。",
])
def test_each_edge_unit_and_admin_character_has_a_sentence_of_its_own(text):
    assert roads(text) == ["中山路", "民生路"]


@pytest.mark.parametrize("text", [
    "沿中山路與民生路口左轉時被撞。",
    "高雄市苓雅區在中山路與民生路口發生車禍。",
])
def test_more_than_one_possible_left_edge_is_not_located(text):
    loc = locate(text)
    assert (loc["level"], loc["reason"]) == ("none", "no_location_in_text")


@pytest.mark.parametrize("text", ["往東一路與民生路口發生車禍。", "沿東一路與民生路口發生車禍。"])
def test_two_left_edges_that_both_fit_the_shape_are_not_located(text):
    loc = locate(text)
    assert (loc["level"], loc["reason"]) == ("none", "no_location_in_text"), loc


# 已知限制（data-model「地點」）：改掉這個行為時，那一段已知限制一起改
def test_known_limit_a_stray_word_before_b_with_a_direction_and_numeral_is_swallowed():
    assert roads("中山路與附近東一路口發生車禍。") == ["中山路", "附近東一路"]


@pytest.mark.parametrize("text", [
    "機車沿建國路與轎車在路口發生碰撞。",
    "事故發生在中山路與民生路的路口。",
])
def test_b_must_be_one_road_name(text):
    loc = locate(text)
    assert (loc["level"], loc["reason"]) == ("none", "no_location_in_text")


@pytest.mark.parametrize("word", ["附近", "鄰近", "前方", "對面", "靠近", "轉進"])
def test_unrecognised_words_before_b_never_lengthen_b(word):
    loc = locate(f"台北市中山路與{word}民生路口發生車禍。")
    assert (loc["level"], loc["reason"]) == ("none", "no_location_in_text"), loc


@pytest.mark.parametrize("b", ["羅斯福路", "台中港路"])
def test_b_outside_the_road_name_shape_is_not_located(b):
    loc = locate(f"台北市中山路與{b}口發生車禍。")
    assert (loc["level"], loc["reason"]) == ("none", "no_location_in_text"), loc


@pytest.mark.parametrize("b, want", [
    ("民族一路", "民族一路"), ("中山北路", "中山北路"), ("文心南五路", "文心南五路"), ("忠孝東路四段", "忠孝東路4段"),
])
def test_b_in_the_road_name_shape_is_located(b, want):
    assert roads(f"台北市民生路與{b}口發生車禍。") == ["民生路", want]


def test_bare_a_is_only_trusted_before_the_enumeration_comma():
    loc = locate("高雄市新興區中正與民生路口發生車禍。")
    assert (loc["level"], loc["reason"]) == ("none", "no_location_in_text")


def test_four_characters_right_after_punctuation_are_not_trusted_as_a_road_name():
    loc = locate("據了解，目擊中正路與民生路口的車禍有三人。")
    assert (loc["level"], loc["reason"]) == ("none", "no_location_in_text")


@pytest.mark.parametrize("text, want", [
    ("民族一路與民生路口發生車禍。", ["民族一路", "民生路"]),
    ("中山北路與民生路口發生車禍。", ["中山北路", "民生路"]),
])
def test_three_characters_right_after_punctuation_in_a_road_name_shape(text, want):
    assert roads(text) == want


@pytest.mark.parametrize("text", [
    "羅斯福路與新生南路口發生車禍。",
    "事故原因待查，但中山路與民生路口的號誌正常。",
])
def test_three_characters_after_punctuation_outside_the_shape_are_not_trusted(text):
    loc = locate(text)
    assert (loc["level"], loc["reason"]) == ("none", "no_location_in_text")


# ── f6ed5b0-1：規則不認得的左邊文字只能讓它定位不到，不能讓路名變長 ──────────

def no_wrong_road(text, level, want):
    loc = locate(text)
    assert loc["level"] == "none" or (loc["level"], loc["roads"]) == (level, want), loc


@pytest.mark.parametrize("text", [
    "今天晚上中山路與民生路口發生車禍。",
    "昨天早上中山路與民生路口發生車禍。",
    "警方指出中山路與民生路口發生車禍。",
    "夜間中山路與民生路口發生車禍。",
    "昨天夜間中山路與民生路口發生車禍。",
    "早晨中山路與民生路口發生車禍。",
    "昨天早晨中山路與民生路口發生車禍。",
    "日前中山路與民生路口發生車禍。",
    "下午3時多中山路與民生路口發生車禍。",
    "周日晚上中山路與民生路口發生車禍。",
    "日間中山路與民生路口發生車禍。",
    "警方指出中山北路與民生路口發生車禍。",
    "今天晚上民族一路與民生路口發生車禍。",
    "高雄市苓雅區晚上中山路與民生路口發生車禍。",
    "台南市日前中山路與民生路口發生車禍。",
    "新北市三重區但中山北路與民生路口的號誌正常。",
    "今天晚上東南路與民生路口發生車禍。",
])
def test_unrecognised_left_context_never_lengthens_the_intersection_road(text):
    road = next(r for r in ("中山路", "中山北路", "民族一路", "東南路") if r in text)
    no_wrong_road(text, "intersection", [road, "民生路"])


def test_unrecognised_left_context_never_lengthens_the_segment_road():
    no_wrong_road("昨天晚上中山路100號前發生車禍。", "segment", ["中山路"])


@pytest.mark.parametrize("text", [
    "昨天晚上，中山路與民生路口發生車禍。",
    "昨晚中山路與民生路口發生車禍。",
    "中山路與民生路口發生車禍。",
])
def test_recognised_left_context_still_locates(text):
    assert roads(text) == ["中山路", "民生路"]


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


@pytest.mark.parametrize("crossing", ["岔", "叉"])
def test_the_crossing_word_is_not_swallowed_into_a_road_name(crossing):
    loc = locate(f"中山路/民生交{crossing}路口發生車禍。")
    assert loc["level"] == "none"


# ── f6ed5b0-2：集合的每個成員各有一句，拿掉它那一句就變 ─────────────────

def located_as(text):
    loc = locate(text)
    return loc["level"], loc["roads"]


AT = ("intersection", ["中山路", "民生路"])
NONE = ("none", [])


@pytest.mark.parametrize("text, want", [
    pytest.param("一名騎士在中山路與民生路口被撞。", AT, id="在"),
    pytest.param("事故發生於中山路與民生路口。", AT, id="於"),
    pytest.param("機車經中山路與民生路口時被撞。", AT, id="經"),
    pytest.param("機車沿中山路100號前的慢車道行駛時摔車。", ("segment", ["中山路"]), id="沿"),
    pytest.param("機車往中山路與民生路口方向駛去時被撞。", AT, id="往"),
    pytest.param("騎士騎車至中山路與民生路口時被撞。", AT, id="至"),
    pytest.param("騎士騎車到中山路與民生路口時被撞。", AT, id="到"),
    pytest.param("轎車從中山路與民生路口右轉時撞上機車。", AT, id="從"),
    pytest.param("轎車由中山路與民生路口左轉時撞上機車。", AT, id="由"),
    pytest.param("事故地點靠近中山路與民生路口。", AT, id="近"),
    pytest.param("機車向中山路與民生路口駛去時被撞。", AT, id="向"),
    pytest.param("事發在學校附近的中山路與民生路口。", AT, id="的"),
    pytest.param("事發時中山路與民生路口的號誌正常運作。", AT, id="時"),
    pytest.param("晚間九點許中山路與民生路口發生車禍。", AT, id="許"),
    pytest.param("晚間九點四十分中山路與民生路口發生車禍。", AT, id="分"),
    pytest.param("週日中山路與民生路口發生車禍。", AT, id="日"),
    pytest.param("警方接獲報案，指民族一路與民生路口有車禍。", ("intersection", ["民族一路", "民生路"]), id="指"),
    pytest.param("警方稱中山路與民生路口的號誌正常。", AT, id="稱"),
    pytest.param("事故地點為中山路與民生路口。", AT, id="為"),
    pytest.param("事故地點是中山路與民生路口。", AT, id="是"),
    pytest.param("機車切入中山路與民生路口時被撞。", AT, id="入"),
    pytest.param("機車迴轉中山路與民生路口時被撞。", AT, id="轉"),
    pytest.param("車輛通行中山路與民生路口時擦撞。", AT, id="行"),
])
def test_each_cut_character_has_a_sentence_of_its_own(text, want):
    assert located_as(text) == want


@pytest.mark.parametrize("word", ["昨天", "今天", "前天", "當天", "今晚", "昨晚", "當晚", "上午", "下午", "中午",
                                  "晚間", "凌晨", "清晨", "傍晚", "深夜"])
def test_each_time_word_has_a_sentence_of_its_own(word):
    assert located_as(f"{word}中山路與民生路口發生車禍。") == AT


@pytest.mark.parametrize("word", ["經過", "通過", "路過", "行駛", "左轉", "右轉", "直行"])
def test_each_verb_word_has_a_sentence_of_its_own(word):
    assert located_as(f"機車{word}中山路與民生路口時被撞。") == AT


@pytest.mark.parametrize("word", ["行經", "途經", "前往", "駛入", "進入", "轉入", "左轉", "右轉", "直行"])
def test_a_verb_ending_in_a_cut_character_after_a_time_word_has_a_sentence_of_its_own(word):
    assert located_as(f"騎士昨天{word}中山路與民生路口時被撞。") == AT


@pytest.mark.parametrize("word", ["今日", "昨日"])
def test_a_day_word_right_after_a_city_has_a_sentence_of_its_own(word):
    assert located_as(f"台中市{word}中山路與民生路口發生車禍。") == AT


# 兩字路名的第二字是方位或數字（東一路）時，左邊多一個字也合路名形狀：常見的詞要列進清單，不靠形狀擋
@pytest.mark.parametrize("text", [
    "昨天晚上東一路與民生路口發生車禍。", "昨天早上東一路與民生路口發生車禍。", "昨天夜間東一路與民生路口發生車禍。",
    "昨天早晨東一路與民生路口發生車禍。", "警方日前東一路與民生路口查獲酒駕。", "警方指出東一路與民生路口發生車禍。",
    "警方表示東一路與民生路口發生車禍。", "目擊者說東一路與民生路口發生車禍。",
])
def test_each_word_before_a_short_road_with_a_tail_has_a_sentence_of_its_own(text):
    assert roads(text) == ["東一路", "民生路"]


@pytest.mark.parametrize("text", [
    "事發當時中山路與民生路口的號誌正常運作。",
    "事故地點位於中山路與民生路口。",
])
def test_a_word_whose_last_character_already_cuts_needs_no_entry_of_its_own(text):
    assert located_as(text) == AT


@pytest.mark.parametrize("text, want", [
    pytest.param("中山路與該處路口的號誌已修復。", NONE, id="該"),
    pytest.param("中山路與此一路口的號誌已修復。", NONE, id="此"),
    pytest.param("中山路與這處路口的號誌已修復。", NONE, id="這"),
    pytest.param("中山路與那處路口的號誌已修復。", NONE, id="那"),
    pytest.param("中山路與其他路口相比，車流量較大。", NONE, id="其"),
    pytest.param("警方在中山路與各個路口加強取締。", NONE, id="個"),
    pytest.param("騎士昨天騎經中山路與民生路口時被撞。", AT, id="騎"),
    pytest.param("騎士昨天在中山路與民生路口被撞。", AT, id="在"),
    pytest.param("一名騎士昨日於中山路與民生路口被撞。", AT, id="於"),
    pytest.param("當晚的中山路與民生路口車流很多。", AT, id="的"),
    pytest.param("中山路與男子路口的事故仍在調查。", NONE, id="男"),
    pytest.param("中山路與女子路口的事故仍在調查。", NONE, id="女"),
    pytest.param("中山路與警方路口的事故仍在調查。", NONE, id="警"),
    pytest.param("中山路與知名路口的事故仍在調查。", NONE, id="名"),
    pytest.param("中山路與一輛路口的事故仍在調查。", NONE, id="輛"),
])
def test_each_character_kept_out_of_a_name_has_a_sentence_of_its_own(text, want):
    assert located_as(text) == want


@pytest.mark.parametrize("text", [
    "一名男子騎機車在中山路與民生路口被撞。",
    "女騎士行經中山路與民生路口時被撞。",
    "員警在中山路與民生路口攔下一輛機車。",
])
def test_a_subject_before_the_road_does_not_get_in_the_way(text):
    assert located_as(text) == AT


def test_the_written_and_is_a_connector():
    assert located_as("中山路及民生路口發生車禍。") == AT


@pytest.mark.parametrize("end", ["交叉路口", "交岔口", "交叉口"])
def test_each_crossing_word_ends_an_intersection(end):
    assert located_as(f"文化路與民生路{end}昨天發生車禍。") == ("intersection", ["文化路", "民生路"])


@pytest.mark.parametrize("road", ["忠孝東", "中華西", "建國南", "中山北"])
def test_each_direction_fits_the_road_name_shape(road):
    assert located_as(f"機車在{road}路與民生路口被撞。") == ("intersection", [f"{road}路", "民生路"])


@pytest.mark.parametrize("road", ["民族一", "九如二", "七賢三", "中華四", "中華五", "崇德六", "崇德七", "崇德八", "崇德九",
                                  "崇德十"])
def test_each_numeral_fits_the_road_name_shape(road):
    assert located_as(f"機車在{road}路與民生路口被撞。") == ("intersection", [f"{road}路", "民生路"])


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


# c88ee5a-5：縣市只認 22 個縣市，區要緊接在縣市後面；路名與層級不因此改變
@pytest.mark.parametrize("text, level, want_roads, admin", [
    pytest.param("一名騎士在社區中山路100號前摔車。", "segment", ["中山路"], (None, None), id="社區不是區"),
    pytest.param("苓雅區光華二路與建國街口今天下午發生車禍。", "intersection", ["光華二路", "建國街"], (None, None),
                 id="區前面沒有縣市"),
    pytest.param("新竹縣竹北市中正路與光明路口發生車禍。", "intersection", ["中正路", "光明路"], ("新竹縣", "竹北市"),
                 id="縣後面的縣轄市是區"),
    pytest.param("竹北市中正路與光明路口發生車禍。", "intersection", ["中正路", "光明路"], (None, None), id="縣轄市不是縣市"),
    pytest.param("高雄市那瑪夏區民生路與民權路口發生車禍。", "intersection", ["民生路", "民權路"], ("高雄市", "那瑪夏區"),
                 id="三個字的區"),
    pytest.param("苗栗縣三灣鄉中山路與民生路口發生車禍。", "intersection", ["中山路", "民生路"], ("苗栗縣", "三灣鄉"), id="縣與鄉"),
    pytest.param("彰化縣溪湖鎮中山路與民生路口發生車禍。", "intersection", ["中山路", "民生路"], ("彰化縣", "溪湖鎮"), id="縣與鎮"),
    pytest.param("台中市中山路與民生路口發生車禍。", "intersection", ["中山路", "民生路"], ("台中市", None), id="只有縣市"),
    pytest.param("一名騎士在高雄市三民區中山路與民生路口被撞。", "intersection", ["中山路", "民生路"], ("高雄市", "三民區"),
                 id="縣市前面有介詞"),
    pytest.param("臺中市西屯區臺灣大道三段與文心路口發生車禍。", "intersection", ["台灣大道3段", "文心路"], ("台中市", "西屯區"),
                 id="臺寫成台"),
    pytest.param("台中市南屯區公益路二段100號前發生車禍。", "segment", ["公益路2段"], ("台中市", "南屯區"), id="路段也一樣"),
])
def test_city_is_one_of_the_22_and_district_must_follow_it(text, level, want_roads, admin):
    loc = locate(text)
    assert (loc["level"], loc["roads"], (loc["city"], loc["district"])) == (level, want_roads, admin)


@pytest.mark.parametrize("city", [
    "台北市", "新北市", "桃園市", "台中市", "台南市", "高雄市", "基隆市", "新竹市", "嘉義市", "新竹縣", "苗栗縣",
    "彰化縣", "南投縣", "雲林縣", "嘉義縣", "屏東縣", "宜蘭縣", "花蓮縣", "台東縣", "澎湖縣", "金門縣", "連江縣",
])
def test_each_of_the_22_cities_has_a_sentence_of_its_own(city):
    loc = locate(f"{city}中山路與民生路口發生車禍。")
    assert (loc["roads"], loc["city"], loc["district"]) == (["中山路", "民生路"], city, None)


@pytest.mark.parametrize("text, admin", [
    pytest.param("高雄市六合夜市中山路與民生路口發生車禍。", (None, None), id="市只能接在縣後面"),
    pytest.param("台中市市區中山路與民生路口發生車禍。", ("台中市", None), id="市區不是區"),
    pytest.param("台中市豐原市中山路與民生路口發生車禍。", (None, None), id="市後面兩個字加市不是縣轄市"),
])
def test_a_common_noun_after_a_city_is_not_a_district(text, admin):
    loc = locate(text)
    assert (loc["roads"], (loc["city"], loc["district"])) == (["中山路", "民生路"], admin)


@pytest.mark.parametrize("noun", ["市區", "社區", "園區", "校區", "山區", "郊區", "轄區", "地區", "鬧區", "特區", "營區", "學區",
                                  "景區", "商區", "災區"])
def test_each_noun_kept_out_of_the_district_has_a_sentence_of_its_own(noun):
    loc = locate(f"台中市{noun}中山路與民生路口發生車禍。")
    assert (loc["roads"], loc["city"], loc["district"]) == (["中山路", "民生路"], "台中市", None)


# 已知限制：縣市後面三個字加「區」的名詞不在清單上，照樣當成區
def test_known_limit_a_longer_noun_ending_in_qu_after_a_city_is_taken_as_the_district():
    loc = locate("新竹市科學園區中山路與民生路口發生車禍。")
    assert (loc["city"], loc["district"]) == ("新竹市", "科學園區")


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


# ── 警政署資料：每個當事者一列，用發生日期＋發生時間＋發生地點併成一件（T024，FR-008、FR-012） ──────

FIXTURES = os.path.join(os.path.dirname(__file__), "..", "fixtures", "accident_site")
A1, A2, YEARLY = (os.path.join(FIXTURES, f"police_{n}.csv") for n in ("a1_realtime", "a2_monthly", "yearly"))

# 讀檔要用的欄位，照字面列：拿掉任何一欄都要拒讀
REQUIRED = [
    "發生日期", "發生時間", "發生地點", "經度", "緯度", "死亡受傷人數", "肇因研判子類別名稱-主要",
    "當事者區分-類別-大類別名稱-車種", "當事者區分-類別-子類別名稱-車種", "當事者行動狀態子類別名稱", "肇因研判子類別名稱-個別",
    "道路型態大類別名稱", "道路型態子類別名稱", "事故位置大類別名稱", "事故位置子類別名稱", "號誌-號誌種類名稱", "號誌-號誌動作名稱",
    "速限-第1當事者", "車道劃分設施-分向設施大類別名稱", "車道劃分設施-分向設施子類別名稱",
    "車道劃分設施-分道設施-快車道或一般車道間名稱", "車道劃分設施-分道設施-快慢車道間名稱", "車道劃分設施-分道設施-路面邊線名稱",
    "路面狀況-路面鋪裝名稱", "路面狀況-路面狀態名稱", "路面狀況-路面缺陷名稱", "道路障礙-視距品質名稱", "道路障礙-視距名稱", "光線名稱",
    "事故類型及型態大類別名稱", "事故類型及型態子類別名稱",  # 紀錄區塊的事故類型（已定 2026-12-12）
]
FIELD_KEYS = REQUIRED[11:]


def rows_of(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.reader(f))


def variant(tmp_path, src, drop=(), change=None, name="variant.csv"):
    """src 拿掉 drop 的欄、第一筆資料列照 change 改值，寫成同樣的 UTF-8 BOM。"""
    rows = rows_of(src)
    keep = [i for i, h in enumerate(rows[0]) if h not in drop]
    for col, value in (change or {}).items():
        rows[1][rows[0].index(col)] = value
    path = tmp_path / name
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerows([[r[i] for i in keep] for r in rows])
    return str(path)


def jiuru(data):
    return next(e for e in data["records"] if "九如二路" in e["place"])


def test_each_party_row_is_merged_into_one_event_by_date_time_and_place():
    data = read_police("a1_realtime", A1)
    assert (data["dataset"], data["period"], data["latest"], data["rows"], data["events"]) == (
        "a1_realtime", "2026-09-22～2026-10-26", "2026-10-26", 6, 3)
    ev = jiuru(data)
    assert ev["parties"] == [
        {"kind": "機車/普通重型", "action": "向左變換車道", "cause": "變換車道不當"},
        {"kind": "大客車/遊覽車", "action": "向前直行中", "cause": "未保持行車安全間隔"}]
    assert (ev["dataset"], ev["period"], ev["date"], ev["time"], ev["place"]) == (
        "a1_realtime", "2026-09-22～2026-10-26", "2026-09-22", "17:18:00", "高雄市三民區九如二路 / 高雄市三民區哈爾濱街")
    assert (ev["lat"], ev["lon"], ev["deaths"], ev["injuries"], ev["main_cause"]) == (22.64145, 120.2992, 1, 0, "變換車道不當")


# T036（FR-008）：併件鍵三樣都對上才併；九如那件的第一列只改日期、時間或地點其中一樣，就拆成兩件
@pytest.mark.parametrize("column, value", [
    ("發生日期", "20260923"), ("發生時間", "171900"), ("發生地點", "高雄市三民區九如二路 / 高雄市三民區民族一路")])
def test_rows_that_differ_in_any_one_key_column_are_two_events(tmp_path, column, value):
    data = read_police("a1_realtime", variant(tmp_path, A1, change={column: value}))
    assert (data["rows"], data["events"], data["conflicts"]) == (6, 4, 0)
    assert sorted(len(e["parties"]) for e in data["records"]) == [1, 1, 2, 2]


def test_the_event_keeps_the_site_fields_with_their_raw_values():
    fields = jiuru(read_police("a1_realtime", A1))["fields"]
    assert list(fields) == FIELD_KEYS
    assert (fields["光線名稱"], fields["速限-第1當事者"], fields["號誌-號誌種類名稱"], fields["道路型態子類別名稱"]) == (
        "有照明未開啟或故障", "50", "行車管制號誌(附設行人專用號誌)", "四岔路")


def test_the_footer_rows_are_skipped_not_refused_and_counted():
    assert len(rows_of(A1)) == 9  # 表頭、6 列資料、2 列頁尾（資料提供日期、事故類別）
    data = read_police("a1_realtime", A1)
    assert (data["rows"], data["footers"], data["earliest"]) == (6, 2, "2026-09-22")


def test_a_row_with_only_the_year_left_is_a_truncated_row_not_a_footer(tmp_path):
    with pytest.raises(PoliceRefused) as e:
        read_police("a1_realtime", cut(tmp_path, A1, 1))
    assert str(e.value) == "cut.csv 第 2 列有 1 欄，表頭有 51 欄"


def same_key_rows(tmp_path, column, value):
    """九如二路那件多一列當事者，同一個併件鍵，column 的值不同。"""
    rows = rows_of(A1)
    extra = list(rows[1])
    extra[rows[0].index(column)] = value
    rows.insert(3, extra)
    path = tmp_path / "conflict.csv"
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerows(rows)
    return str(path)


@pytest.mark.parametrize("column, value", [("死亡受傷人數", "死亡2;受傷0"), ("肇因研判子類別名稱-主要", "未注意車前狀態")])
def test_rows_of_one_key_that_disagree_keep_the_first_and_are_flagged(tmp_path, column, value):
    data = read_police("a1_realtime", same_key_rows(tmp_path, column, value))
    ev = jiuru(data)
    assert (data["conflicts"], ev["conflict"], ev["deaths"], ev["main_cause"], len(ev["parties"])) == (
        1, True, 1, "變換車道不當", 3)
    assert [e.get("conflict") for e in data["records"] if e is not ev] == [None, None]


def test_rows_of_one_key_that_agree_are_not_flagged():
    data = read_police("a1_realtime", A1)
    assert (data["conflicts"], "conflict" in jiuru(data)) == (0, False)


def test_a_conflict_outside_the_kept_events_is_still_counted(tmp_path):
    data = read_police("a1_realtime", same_key_rows(tmp_path, "死亡受傷人數", "死亡2;受傷0"), keep=lambda place: False)
    assert (data["conflicts"], data["records"]) == (1, [])


def test_a_party_without_a_kind_keeps_an_empty_kind():
    ev = next(e for e in read_police("a1_realtime", A1)["records"] if e["date"] == "2026-10-26")
    assert [p["kind"] for p in ev["parties"]] == ["機車/普通重型", ""]


@pytest.mark.parametrize("path, dataset, want", [
    (A2, "a2_monthly", ("2026-09-01～2026-09-02", "2026-09-02", 6, 3)),
    (YEARLY, "yearly", ("2025-12-31～2025-12-31", "2025-12-31", 6, 2)),
])
def test_period_and_latest_come_from_the_rows(path, dataset, want):
    data = read_police(dataset, path)
    assert (data["period"], data["latest"], data["rows"], data["events"]) == want


def test_the_yearly_file_has_one_more_column_and_reads_the_same_way():
    assert len(rows_of(YEARLY)[0]) == 52 and len(rows_of(A1)[0]) == 51
    ev = next(e for e in read_police("yearly", YEARLY)["records"] if "軍福十三路" in e["place"])
    assert [p["kind"] for p in ev["parties"]] == ["機車/普通重型", "大貨車/自用", "人/乘客", "人/乘客"]
    assert (ev["deaths"], ev["injuries"]) == (1, 2)


@pytest.mark.parametrize("column", REQUIRED)
def test_a_file_missing_any_required_column_is_refused_and_names_it(tmp_path, column):
    with pytest.raises(PoliceRefused) as e:
        read_police("a1_realtime", variant(tmp_path, A1, drop=[column]))
    assert str(e.value) == f"缺欄位 {column}"


def test_two_missing_columns_are_both_named(tmp_path):
    with pytest.raises(PoliceRefused) as e:
        read_police("a1_realtime", variant(tmp_path, A1, drop=["經度", "光線名稱"]))
    assert str(e.value) == "缺欄位 經度、光線名稱"


@pytest.mark.parametrize("column", ["當事者事故發生時年齡", "事故類別名稱"])
def test_a_column_the_reader_does_not_use_may_be_missing(tmp_path, column):
    assert read_police("a1_realtime", variant(tmp_path, A1, drop=[column]))["events"] == 3


def test_the_yearly_footer_is_one_field_short_and_still_a_footer():
    assert [len(r) for r in rows_of(YEARLY)[-2:]] == [51, 51] and len(rows_of(YEARLY)[0]) == 52
    assert read_police("yearly", YEARLY)["rows"] == 6


@pytest.mark.parametrize("column, value", [
    ("發生日期", "2026/09/22"), ("發生時間", "17:18"), ("死亡受傷人數", "死亡1受傷0"),
])
def test_a_malformed_value_is_refused_with_the_column_and_value(tmp_path, column, value):
    with pytest.raises(PoliceRefused) as e:
        read_police("a1_realtime", variant(tmp_path, A1, change={column: value}))
    assert column in str(e.value) and value in str(e.value) and "variant.csv" in str(e.value)


def cut(tmp_path, src, keep_fields, name="cut.csv"):
    """第一筆資料列只留前 keep_fields 欄（下載中斷、檔案截斷的樣子）。"""
    rows = rows_of(src)
    rows[1] = rows[1][:keep_fields]
    path = tmp_path / name
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerows(rows)
    return str(path)


@pytest.mark.parametrize("keep_fields", [10, 3])
def test_a_row_shorter_than_the_header_is_refused_not_skipped(tmp_path, keep_fields):
    with pytest.raises(PoliceRefused) as e:
        read_police("a1_realtime", cut(tmp_path, A1, keep_fields))
    assert str(e.value) == f"cut.csv 第 2 列有 {keep_fields} 欄，表頭有 51 欄"


def test_a_row_longer_than_the_header_is_refused(tmp_path):
    rows = rows_of(A1)
    rows[1].append("多出來的欄")
    path = tmp_path / "long.csv"
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerows(rows)
    with pytest.raises(PoliceRefused) as e:
        read_police("a1_realtime", str(path))
    assert str(e.value) == "long.csv 第 2 列有 52 欄，表頭有 51 欄"


def test_a_coordinate_that_is_not_a_number_becomes_none(tmp_path):
    ev = jiuru(read_police("a1_realtime", variant(tmp_path, A1, change={"經度": ""})))
    assert (ev["lon"], ev["lat"]) == (None, 22.64145)


def test_a_path_that_cannot_be_read_is_refused(tmp_path):
    with pytest.raises(PoliceRefused) as e:
        read_police("a1_realtime", str(tmp_path / "no-such.csv"))
    assert str(e.value).startswith("讀不了 ")


def test_a_file_that_is_not_utf8_is_refused(tmp_path):
    path = tmp_path / "big5.csv"
    path.write_bytes(open(A1, encoding="utf-8-sig").read().encode("big5", errors="replace"))
    with pytest.raises(PoliceRefused) as e:
        read_police("a1_realtime", str(path))
    assert str(e.value).startswith("讀不了 big5.csv")


def test_a_broken_zip_is_refused(tmp_path):
    path = tmp_path / "a2.zip"
    path.write_bytes(b"not a zip")
    with pytest.raises(PoliceRefused) as e:
        read_police("a2_monthly", str(path))
    assert str(e.value).startswith("讀不了 ")


def test_a_file_without_data_rows_is_refused(tmp_path):
    path = tmp_path / "empty.csv"
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerow(rows_of(A1)[0])
    with pytest.raises(PoliceRefused) as e:
        read_police("a1_realtime", str(path))
    assert str(e.value) == "沒有資料列"


# data.gov.tw 的下載檔：ZIP 裡是資料 CSV 加三個說明檔（file.csv、manifest.csv、schema-file.csv）
PACKAGING = {"file.csv": "name,description\r\n", "manifest.csv": "name,schema,description\r\n",
             "schema-file.csv": "name,title\r\n"}


def zip_of(path, members):
    with zipfile.ZipFile(path, "w") as z:
        for name, data in members.items():
            z.writestr(name, data)
    return str(path)


def raw(path):
    with open(path, "rb") as f:
        return f.read()


def test_a_zip_reads_its_data_csv_and_skips_the_packaging_files(tmp_path):
    path = zip_of(tmp_path / "a2.zip", {**PACKAGING, "NPA_TMA2_9.csv": raw(A2)})
    data = read_police("a2_monthly", path)
    assert (data["rows"], data["events"], data["latest"]) == (6, 3, "2026-09-02")
    assert data["skipped"] == ["a2.zip/file.csv", "a2.zip/manifest.csv", "a2.zip/schema-file.csv"]


def test_a_loose_packaging_file_is_listed_as_skipped(tmp_path):
    (tmp_path / "NPA_TMA1.csv").write_bytes(raw(A1))
    (tmp_path / "manifest.csv").write_text(PACKAGING["manifest.csv"], encoding="utf-8")
    assert read_police("a1_realtime", str(tmp_path))["skipped"] == ["manifest.csv"]


def test_a_directory_of_zips_and_csvs_reads_them_all(tmp_path):
    zip_of(tmp_path / "m9.zip", {**PACKAGING, "NPA_TMA2_9.csv": raw(A2)})
    (tmp_path / "NPA_TMA1.csv").write_bytes(raw(A1))
    (tmp_path / "file.csv").write_text(PACKAGING["file.csv"], encoding="utf-8")
    data = read_police("a2_monthly", str(tmp_path))
    assert (data["rows"], data["events"], data["period"]) == (12, 6, "2026-09-01～2026-10-26")


def test_a_directory_is_searched_below_its_top_level(tmp_path):
    (tmp_path / "115-09").mkdir()
    zip_of(tmp_path / "115-09" / "a2.zip", {**PACKAGING, "NPA_TMA2_9.csv": raw(A2)})
    assert read_police("a2_monthly", str(tmp_path))["events"] == 3


def test_the_same_data_file_twice_in_a_directory_is_refused(tmp_path):
    # 11-08 下載的目錄長這樣：解開的 CSV 跟原本的 ZIP 放在一起，讀兩次就是每一列算兩次
    (tmp_path / "NPA_TMA2_9.csv").write_bytes(raw(A2))
    zip_of(tmp_path / "a2.zip", {**PACKAGING, "NPA_TMA2_9.csv": raw(A2)})
    for name, text in PACKAGING.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    with pytest.raises(PoliceRefused) as e:
        read_police("a2_monthly", str(tmp_path))
    assert str(e.value) == "同一個檔讀到兩次：NPA_TMA2_9.csv"


def test_a_directory_without_data_files_is_refused(tmp_path):
    (tmp_path / "manifest.csv").write_text(PACKAGING["manifest.csv"], encoding="utf-8")
    with pytest.raises(PoliceRefused) as e:
        read_police("a2_monthly", str(tmp_path))
    assert str(e.value).startswith("沒有資料檔")


def test_keep_limits_the_kept_events_but_not_the_counts_or_the_period():
    data = read_police("a1_realtime", A1, keep=lambda place: "九如二路" in place)
    assert [e["place"] for e in data["records"]] == ["高雄市三民區九如二路 / 高雄市三民區哈爾濱街"]
    assert (data["rows"], data["events"], data["latest"]) == (6, 3, "2026-10-26")


def test_the_event_keeps_both_accident_type_columns():
    fields = jiuru(read_police("a1_realtime", A1))["fields"]
    assert [fields.get("事故類型及型態大類別名稱"), fields.get("事故類型及型態子類別名稱")] == ["車與車", "同向擦撞"]


# ── 警方紀錄區塊（T030，FR-010、FR-011；contracts/police-record-block.md） ─────────────────────────

# 契約的範例：T029 對上的那一件（即時 A1，2026-12-12 下載的檔），照 read_police 讀出來的樣子
EXAMPLE = {
    "dataset": "a1_realtime", "period": "2026-01-01～2026-11-30", "date": "2026-07-16", "time": "06:20:00",
    "place": "臺北市士林區承德路5段 / 臺北市士林區中正路", "lat": 25.091189, "lon": 121.516425,
    "fields": {"道路型態大類別名稱": "交岔路", "道路型態子類別名稱": "四岔路", "事故位置大類別名稱": "交叉路口",
               "事故位置子類別名稱": "交叉路口內", "號誌-號誌種類名稱": "行車管制號誌", "號誌-號誌動作名稱": "正常",
               "速限-第1當事者": "50", "車道劃分設施-分向設施大類別名稱": "雙向禁止超車線", "車道劃分設施-分向設施子類別名稱": "附標記",
               "車道劃分設施-分道設施-快車道或一般車道間名稱": "車道線(無標記)",
               "車道劃分設施-分道設施-快慢車道間名稱": "未繪設快慢車道分隔線", "車道劃分設施-分道設施-路面邊線名稱": "無",
               "路面狀況-路面鋪裝名稱": "柏油", "路面狀況-路面狀態名稱": "乾燥", "路面狀況-路面缺陷名稱": "無缺陷",
               "道路障礙-視距品質名稱": "無遮蔽物", "道路障礙-視距名稱": "良好", "光線名稱": "有照明未開啟或故障",
               "事故類型及型態大類別名稱": "車與車", "事故類型及型態子類別名稱": "側撞"},
    "parties": [{"kind": "小客車(含客、貨兩用)/租賃車", "action": "右轉彎", "cause": "違反禁止左轉、右轉標誌"},
                {"kind": "機車/普通重型", "action": "向前直行中", "cause": "尚未發現肇事因素"}],
    "main_cause": "違反禁止左轉、右轉標誌", "deaths": 1, "injuries": 0}
EXAMPLE_FROZEN = repr(EXAMPLE)  # 匯入時凍結：前面的測試改到 EXAMPLE 也比得出來（4803f97-1）
EXAMPLE_BLOCK = (
    "【警方紀錄：內政部警政署 即時交通事故資料(A1類)（data.gov.tw 12818，2026-01-01～2026-11-30），2026-07-16 06:20，臺北市士林區承德路5段 / 臺北市士林區中正路】\n"
    "道路型態：交岔路／四岔路；事故位置：交叉路口／交叉路口內；號誌：行車管制號誌，正常；速限：50；分向設施：雙向禁止超車線／附標記；分道設施：快車道或一般車道間 車道線(無標記)，快慢車道間 未繪設快慢車道分隔線，路面邊線 無；路面：鋪裝 柏油，狀態 乾燥，缺陷 無缺陷；視距：品質 無遮蔽物，視距 良好；\n"
    "光線：有照明未開啟或故障（這是這一欄最常見的值，不表示照明故障）；\n"
    "事故類型：車與車／側撞；\n"
    "當事者 1：小客車(含客、貨兩用)／租賃車（右轉彎）\n"
    "當事者 2：機車／普通重型（向前直行中）\n"
    "警方肇因研判（警方的研判，不是直接證據）：主要 違反禁止左轉、右轉標誌；當事者 1（個別）違反禁止左轉、右轉標誌；當事者 2（個別）尚未發現肇事因素")


def example_with(fields=None, party=None, **event):
    """契約範例那一件：fields 改現場欄位，party=(第幾個, {鍵: 值}) 改一個當事者，其他鍵照參數改。"""
    ev = copy.deepcopy(EXAMPLE)
    ev["fields"].update(fields or {})
    if party:
        ev["parties"][party[0]].update(party[1])
    ev.update(event)
    return police_record_block(ev)


def replaced(written, instead):
    assert EXAMPLE_BLOCK.count(written) == 1, written
    return EXAMPLE_BLOCK.replace(written, instead)


def test_the_contract_example_is_written_word_for_word():
    assert police_record_block(copy.deepcopy(EXAMPLE)) == EXAMPLE_BLOCK


def test_the_same_event_gives_the_same_block_and_is_left_unchanged():
    ev = copy.deepcopy(EXAMPLE)
    assert police_record_block(ev) == police_record_block(ev) == EXAMPLE_BLOCK
    assert repr(ev) == repr(EXAMPLE) == EXAMPLE_FROZEN  # 當事者的車種仍是「大類別/子類別」，比對車種靠這個寫法


def test_an_event_with_empty_values_is_left_unchanged_too():  # 81570ba-1：空值寫成未載只在區塊裡
    ev = copy.deepcopy(EXAMPLE)
    ev["fields"] = dict.fromkeys(ev["fields"], "")
    ev["parties"] = [dict.fromkeys(p, "") for p in ev["parties"]]
    ev.update(place="", main_cause="")
    before = repr(ev)
    police_record_block(ev)
    assert repr(ev) == before


# 4803f97-3、81570ba-2：沒有的資料集、區塊讀的任何一個鍵不在，都直接出錯，不寫成看起來合理的未載
def test_an_unknown_dataset_raises():
    with pytest.raises(KeyError):
        example_with(dataset="a3_monthly")


@pytest.mark.parametrize("where, key", [("fields", k) for k in EXAMPLE["fields"]]
                         + [("party", k) for k in EXAMPLE["parties"][0]]
                         + [("event", k) for k in ("dataset", "fields", "period", "date", "time", "place", "parties",
                                                   "main_cause")])
def test_a_missing_key_raises(where, key):
    ev = copy.deepcopy(EXAMPLE)
    del {"fields": ev["fields"], "party": ev["parties"][0], "event": ev}[where][key]
    with pytest.raises(KeyError):
        police_record_block(ev)


def test_the_place_is_written_as_it_is_with_its_spaces():
    place = EXAMPLE["place"]
    assert example_with(place=f" {place}  ") == replaced(f"，{place}】", f"， {place}  】")


def test_the_seconds_are_dropped_not_rounded():
    assert example_with(time="06:20:59") == EXAMPLE_BLOCK


@pytest.mark.parametrize("light, line", [
    ("有照明未開啟或故障", "光線：有照明未開啟或故障（這是這一欄最常見的值，不表示照明故障）；"),
    ("有照明且開啟", "光線：有照明且開啟；"),
    ("無照明", "光線：無照明；"),
    ("", "光線：未載；"),
    ("部分有照明未開啟或故障", "光線：部分有照明未開啟或故障；"),  # 4803f97-2：只認完全相同的值
])
def test_only_the_lit_but_off_or_broken_light_carries_the_note(light, line):
    assert example_with({"光線名稱": light}) == replaced(EXAMPLE_BLOCK.split("\n")[2], line)


@pytest.mark.parametrize("column, written, instead", [
    ("號誌-號誌種類名稱", "號誌：行車管制號誌，正常；", "號誌：未載，正常；"),
    ("號誌-號誌動作名稱", "號誌：行車管制號誌，正常；", "號誌：行車管制號誌，未載；"),
    ("速限-第1當事者", "速限：50；", "速限：未載；"),
    ("車道劃分設施-分道設施-快車道或一般車道間名稱", "快車道或一般車道間 車道線(無標記)，", "快車道或一般車道間 未載，"),
    ("車道劃分設施-分道設施-快慢車道間名稱", "快慢車道間 未繪設快慢車道分隔線，", "快慢車道間 未載，"),
    ("車道劃分設施-分道設施-路面邊線名稱", "路面邊線 無；", "路面邊線 未載；"),
    ("路面狀況-路面鋪裝名稱", "鋪裝 柏油，", "鋪裝 未載，"),
    ("路面狀況-路面狀態名稱", "狀態 乾燥，", "狀態 未載，"),
    ("路面狀況-路面缺陷名稱", "缺陷 無缺陷；", "缺陷 未載；"),
    ("道路障礙-視距品質名稱", "品質 無遮蔽物，", "品質 未載，"),
    ("道路障礙-視距名稱", "視距 良好；", "視距 未載；"),
])
def test_an_empty_site_value_is_written_as_not_recorded(column, written, instead):
    assert example_with({column: ""}) == replaced(written, instead)


@pytest.mark.parametrize("prefix, label, major, minor", [
    ("道路型態", "道路型態", "交岔路", "四岔路"),
    ("事故位置", "事故位置", "交叉路口", "交叉路口內"),
    ("車道劃分設施-分向設施", "分向設施", "雙向禁止超車線", "附標記"),
    ("事故類型及型態", "事故類型", "車與車", "側撞"),
])
@pytest.mark.parametrize("empty", [("大類別名稱",), ("子類別名稱",), ("大類別名稱", "子類別名稱")], ids=["大類空", "子類空", "兩個都空"])
def test_a_pair_with_one_side_empty_shows_the_other_and_with_both_empty_is_not_recorded(prefix, label, major, minor, empty):
    left = [v for v, side in ((major, "大類別名稱"), (minor, "子類別名稱")) if side not in empty]
    want = left[0] if left else "未載"
    assert example_with({prefix + side: "" for side in empty}) == replaced(f"{label}：{major}／{minor}；", f"{label}：{want}；")


@pytest.mark.parametrize("change, written, instead", [
    pytest.param({"place": ""}, "，臺北市士林區承德路5段 / 臺北市士林區中正路】", "，未載】", id="發生地點"),
    pytest.param({"main_cause": ""}, "主要 違反禁止左轉、右轉標誌；", "主要 未載；", id="主要肇因"),
    pytest.param({"party": (0, {"kind": ""})}, "當事者 1：小客車(含客、貨兩用)／租賃車（", "當事者 1：未載（", id="車種"),
    pytest.param({"party": (0, {"kind": "租賃車"})}, "當事者 1：小客車(含客、貨兩用)／租賃車（", "當事者 1：租賃車（",
                 id="車種只有子類別"),
    pytest.param({"party": (1, {"action": ""})}, "（向前直行中）", "（未載）", id="行動狀態"),
    pytest.param({"party": (1, {"cause": ""})}, "當事者 2（個別）尚未發現肇事因素", "當事者 2（個別）未載", id="個別肇因"),
])
def test_an_empty_event_or_party_value_is_written_as_not_recorded(change, written, instead):
    assert example_with(**change) == replaced(written, instead)


def test_the_cause_line_has_its_fixed_header_and_one_entry_per_party():
    one = example_with(parties=EXAMPLE["parties"][:1])
    assert one.split("\n")[4:] == [
        "當事者 1：小客車(含客、貨兩用)／租賃車（右轉彎）",
        "警方肇因研判（警方的研判，不是直接證據）：主要 違反禁止左轉、右轉標誌；當事者 1（個別）違反禁止左轉、右轉標誌"]


def test_the_block_of_a_read_event_carries_its_accident_type():
    assert police_record_block(jiuru(read_police("a1_realtime", A1))) == (
        "【警方紀錄：內政部警政署 即時交通事故資料(A1類)（data.gov.tw 12818，2026-09-22～2026-10-26），2026-09-22 17:18，"
        "高雄市三民區九如二路 / 高雄市三民區哈爾濱街】\n"
        "道路型態：交岔路／四岔路；事故位置：交叉路口／交叉路口內；號誌：行車管制號誌(附設行人專用號誌)，正常；速限：50；"
        "分向設施：行車分向線／無標記；分道設施：快車道或一般車道間 車道線(無標記)，快慢車道間 快慢車道分隔線，路面邊線 無；"
        "路面：鋪裝 柏油，狀態 乾燥，缺陷 無缺陷；視距：品質 無遮蔽物，視距 良好；\n"
        "光線：有照明未開啟或故障（這是這一欄最常見的值，不表示照明故障）；\n"
        "事故類型：車與車／同向擦撞；\n"
        "當事者 1：機車／普通重型（向左變換車道）\n"
        "當事者 2：大客車／遊覽車（向前直行中）\n"
        "警方肇因研判（警方的研判，不是直接證據）：主要 變換車道不當；當事者 1（個別）變換車道不當；當事者 2（個別）未保持行車安全間隔")


def test_a_read_party_without_a_kind_or_an_action_is_not_recorded():
    ev = next(e for e in read_police("a1_realtime", A1)["records"] if e["date"] == "2026-10-26")
    assert police_record_block(ev).split("\n")[4:6] == ["當事者 1：機車／普通重型（向前直行中）", "當事者 2：未載（未載）"]


def test_a_read_party_with_only_the_minor_kind_shows_that_kind(tmp_path):
    ev = jiuru(read_police("a1_realtime", variant(tmp_path, A1, change={"當事者區分-類別-大類別名稱-車種": ""})))
    assert police_record_block(ev).split("\n")[4:5] == ["當事者 1：普通重型（向左變換車道）"]


def test_the_monthly_block_names_its_dataset():
    ev = next(e for e in read_police("a2_monthly", A2)["records"] if "大英街" in e["place"])
    assert police_record_block(ev).split("\n")[0] == (
        "【警方紀錄：內政部警政署 即時交通事故資料(A2類)（data.gov.tw 13139，2026-09-01～2026-09-02），2026-09-02 05:38，"
        "臺中市南屯區惠中里公益路二段 / 臺中市南屯區惠中里大英街】")


def test_the_yearly_block_names_its_dataset_and_numbers_every_party_in_row_order():
    ev = next(e for e in read_police("yearly", YEARLY)["records"] if "軍福十三路" in e["place"])
    lines = police_record_block(ev).split("\n")
    assert lines[:1] + lines[2:] == [
        "【警方紀錄：內政部警政署 114年傷亡道路交通事故資料（data.gov.tw 177136，2025-12-31～2025-12-31），2025-12-31 17:44，"
        "臺中市北屯區廍子里軍福十三路 / 臺中市北屯區廍子里廍子路】",
        "光線：有照明且開啟；",
        "事故類型：車與車／其他；",
        "當事者 1：機車／普通重型（左轉彎）",
        "當事者 2：大貨車／自用（右轉彎）",
        "當事者 3：人／乘客（其他）",
        "當事者 4：人／乘客（其他）",
        "警方肇因研判（警方的研判，不是直接證據）：主要 其他不當駕車行為；當事者 1（個別）其他不當駕車行為；"
        "當事者 2（個別）其他不當駕車行為；當事者 3（個別）尚未發現肇事因素；當事者 4（個別）尚未發現肇事因素"]


# ── 新聞事故的日期、時段、車種、死傷（T026，FR-009；research R6） ───────────────────

PUB = "2026-09-22T09:30:00+00:00"  # 台北 2026-09-22 17:30


@pytest.mark.parametrize("published, want", [
    pytest.param(PUB, "2026-09-22", id="有時區"),
    pytest.param("2026-09-21T16:30:00+00:00", "2026-09-22", id="UTC 前一天、台北已是當天"),
    pytest.param("2026-09-21T16:30:00Z", "2026-09-22", id="Z"),
    pytest.param("2026-09-21T15:59:00+00:00", "2026-09-21", id="台北還沒過午夜"),
    pytest.param("2026-09-21T16:30:00", "2026-09-22", id="沒有時區當成 UTC"),
    pytest.param(None, None, id="沒有發布時間"),
    pytest.param("不是時間", None, id="讀不懂的發布時間"),
])
def test_today_is_the_publication_day_in_taipei(published, want):
    text = "中山路與民生路口今天發生車禍。"
    assert accident_date(text, text, published) == want


@pytest.mark.parametrize("word, want", [
    ("今天", "2026-09-22"), ("今日", "2026-09-22"), ("今晚", "2026-09-22"), ("今早", "2026-09-22"), ("今晨", "2026-09-22"),
    ("昨天", "2026-09-21"), ("昨日", "2026-09-21"), ("昨晚", "2026-09-21"), ("昨夜", "2026-09-21"), ("昨早", "2026-09-21"),
    ("昨晨", "2026-09-21"), ("前天", "2026-09-20"),
])
def test_each_relative_day_word_has_a_sentence_of_its_own(word, want):
    text = f"中山路與民生路口{word}發生車禍。"
    assert accident_date(text, text, PUB) == want


@pytest.mark.parametrize("text, published, want", [
    pytest.param("騎士昨（21）日晚間被撞。", PUB, "2026-09-21", id="全形括號"),
    pytest.param("騎士昨(21)日晚間被撞。", PUB, "2026-09-21", id="半形括號"),
    pytest.param("騎士今（22）日下午被撞。", PUB, "2026-09-22", id="今"),
    pytest.param("騎士前（20）日下午被撞。", PUB, "2026-09-20", id="前"),
    pytest.param("騎士昨（30）日晚間被撞。", "2026-10-01T02:00:00+00:00", "2026-09-30", id="跨月"),
    pytest.param("騎士昨（31）日晚間被撞。", "2026-10-01T02:00:00+00:00", None, id="上個月沒有 31 號"),
    pytest.param("騎士昨（19）日晚間被撞。", PUB, "2026-09-19", id="號數為準、不看昨"),
])
def test_the_day_number_in_brackets_wins(text, published, want):
    assert accident_date(text, text, published) == want


# aa3bd77-2 第三輪（已定 2026-12-06）：全文的日期詞要推出同一天，原句的日期不再蓋過別句
def test_a_different_day_word_in_another_sentence_makes_the_date_conflicting():
    quote = "中山路與民生路口昨天發生車禍。"
    assert accident_date_reason(f"騎士今天仍在加護病房。{quote}", quote, PUB) == (None, "conflicting_dates")


# aa3bd77-2（已定 2026-12-06）：日期只從原句推，原句沒有日期詞就是未知，不退到全文；別句不一致時是衝突
@pytest.mark.parametrize("rest, reason", [pytest.param("騎士昨天下班途中。昨晚送醫。", "no_date_word", id="別句的日期詞一致"),
                                          pytest.param("騎士昨天被撞，今天不治。", "conflicting_dates", id="別句的日期詞衝突")])
def test_without_a_date_word_in_the_quote_the_rest_of_the_text_is_not_used(rest, reason):
    quote = "中山路與民生路口發生車禍。"
    assert accident_date_reason(f"{quote}{rest}", quote, PUB) == (None, reason)


# 報導用語（詞表已定 2026-12-06，含同字異寫的公佈、發佈）：含報導用語的分句裡的日期詞不算事故日期
REPORTING_WORDS = ["表示", "指出", "說明", "說", "調查", "提醒", "呼籲", "了解", "據悉", "透露", "證實", "強調", "發布", "公布",
                   "公佈", "發佈"]


@pytest.mark.parametrize("word", REPORTING_WORDS)
def test_a_day_word_in_a_reporting_clause_is_not_the_accident_date(word):
    text = f"一名騎士在中山路與民生路口被撞，警方今天{word}此事。"
    assert accident_date_reason(text, locate(text)["quote"], PUB) == (None, "no_date_word")


# 分句照死傷那套切：「，。；！？」與換行；報導用語只拿掉它所在的那個分句
@pytest.mark.parametrize("sep", ["，", ",", "。", "；", ";", "！", "!", "？", "?", "\n"])
def test_only_the_reporting_clause_is_set_aside(sep):
    text = f"一名騎士今天上午在中山路與民生路口被撞{sep}警方表示仍在調查"
    assert accident_date_reason(text, text, PUB) == ("2026-09-22", None)


@pytest.mark.parametrize("text, want", [
    pytest.param("一名騎士昨晚騎車外出。警方今天表示，事故在中山路與民生路口發生。", (None, "conflicting_dates"), id="別句的昨晚"),
    pytest.param("一名騎士禮拜天凌晨在中山路與民生路口被撞，警方今天表示仍在調查。", (None, "no_date_word"), id="禮拜天凌晨"),
    pytest.param("一名騎士今天上午在中山路與民生路口被撞。", ("2026-09-22", None), id="只有今天上午"),
    pytest.param("一名騎士昨（21）日晚間在中山路與民生路口被撞，警方今（22）日表示仍在調查。", (None, "conflicting_dates"),
                 id="報導日與事故日不同是代價"),
    pytest.param("一名騎士今天上午在中山路與民生路口被撞，警方今天表示仍在調查。", ("2026-09-22", None), id="報導分句的日期一致"),
    pytest.param("一名騎士昨晚在中山路與民生路口被撞，警方今天表示仍在調查。", (None, "conflicting_dates"), id="報導分句也要一致"),
])
def test_the_rulings_examples_for_reporting_clauses_and_agreement(text, want):
    assert accident_date_reason(text, locate(text)["quote"], PUB) == want


# 原因的先後：推不出的寫法先於日期詞衝突與沒有那一天
@pytest.mark.parametrize("text, published", [
    pytest.param("騎士22日晚間外出。中山路與民生路口昨天發生車禍，騎士今天不治。", PUB, id="先於衝突"),
    pytest.param("騎士22日晚間外出。中山路與民生路口昨（31）日發生車禍。", "2026-10-01T02:00:00+00:00", id="先於沒有那一天"),
])
def test_a_vague_date_comes_before_the_agreement_check(text, published):
    assert accident_date_reason(text, locate(text)["quote"], published) == (None, "vague_date")


def test_a_day_that_does_not_exist_in_another_sentence_wins_over_the_quote():
    text = "騎士昨（31）日曾經過此地。中山路與民生路口今天發生車禍。"
    assert accident_date_reason(text, locate(text)["quote"], "2026-10-01T02:00:00+00:00") == (None, "no_such_day")


# 標題＋摘要時原句可能不在去掉媒體名的全文裡（第一行「 - 」之後的句子），它的日期詞也要跟全文一致
def test_the_quote_takes_part_in_the_agreement_even_outside_the_whole_text():
    text = "副題 - 記者報導。中山路與民生路口今天發生車禍。\n騎士昨晚騎車外出。"
    loc = locate(text, source="title_summary")
    assert loc["quote"] == "中山路與民生路口今天發生車禍。"
    assert accident_date_reason(text, loc["quote"], PUB, source="title_summary") == (None, "conflicting_dates")


# 提案 2026-12-06：前天氣、今日本、昨日本分不出是不是日期詞（「事發前天氣晴朗」不是，「昨日本人」是），算推不出的寫法
@pytest.mark.parametrize("text", [
    pytest.param("一名騎士今天上午在中山路與民生路口被撞，出發前天氣晴朗。", id="前天氣"),
    pytest.param("一名騎士昨天在中山路與民生路口被撞，騎的是如今日本最常見的車款。", id="今日本"),
    pytest.param("一名騎士今天在中山路與民生路口被撞，撞歪路旁的昨日本舖招牌。", id="昨日本"),
    pytest.param("一名騎士昨日本人駕車行經中山路與民生路口時被撞，今天上午家屬到場。", id="昨日本人"),
    pytest.param("事發前天氣晴朗，騎士在中山路與民生路口摔車。", id="事發前天氣晴朗"),
    pytest.param("騎士今日本來要上班，在中山路與民生路口被撞。", id="今日本來"),
])
def test_a_day_word_inside_another_word_makes_the_date_unknown(text):
    assert accident_date_reason(text, locate(text)["quote"], PUB) == (None, "vague_date")


def test_full_width_digits_in_another_sentence_are_normalised_before_the_vague_check():
    text = "騎士２２日晚間外出。中山路與民生路口今天發生車禍。"
    assert accident_date_reason(text, locate(text)["quote"], PUB) == (None, "vague_date")


def test_without_a_quote_the_date_is_unknown_even_if_the_text_has_a_day_word():
    assert accident_date_reason("中山路與民生路口今天發生車禍。", None, PUB) == (None, "no_date_word")


def test_without_a_quote_a_vague_date_in_the_text_still_says_vague():
    assert accident_date_reason("中山路與民生路口22日發生車禍。", None, PUB) == (None, "vague_date")


def test_two_dates_in_the_quote_are_unknown():
    quote = "中山路與民生路口昨天發生車禍，騎士今天不治。"
    assert accident_date(quote, quote, PUB) is None


def test_no_day_word_is_unknown():
    text = "中山路與民生路口發生車禍。"
    assert accident_date(text, text, PUB) is None


def test_a_bare_day_number_without_jin_or_zuo_is_unknown():
    text = "中山路與民生路口22日發生車禍。"
    assert accident_date(text, text, PUB) is None


TODAY_LATER = "，機車騎士送醫不治，警方今天表示仍在調查。"
# 第二輪審核之後補上的寫法（已定 2026-12-06）；大前天是提案
VAGUE_FORMS = ["22日晚間", "二十二日晚間", "9月22日晚間", "前晚", "週日凌晨", "周日凌晨", "星期日凌晨", "上週", "上周", "日前",
               "22號晚間", "二十二號晚間", "3天前", "三天前", "兩天前", "上星期", "上個月", "上月", "前日", "元旦", "大前天",
               "週一凌晨", "週二凌晨", "週三凌晨", "週四凌晨", "週五凌晨", "週六凌晨", "週末", "星期一凌晨", "星期二凌晨", "星期三凌晨",
               "星期四凌晨", "星期五凌晨", "星期六凌晨", "星期天凌晨"]


@pytest.mark.parametrize("vague", VAGUE_FORMS)
def test_each_date_form_that_cannot_be_worked_out_makes_the_date_unknown(vague):
    quote = f"中山路與民生路口{vague}發生車禍{TODAY_LATER}"
    assert accident_date_reason(quote, quote, PUB) == (None, "vague_date")


# aa3bd77-2：前一句的推不出的寫法不能被地點那句的「警方今天表示」蓋過；全文任何地方有都是未知
@pytest.mark.parametrize("vague", VAGUE_FORMS)
def test_a_vague_date_in_another_sentence_makes_the_date_unknown(vague):
    text = f"騎士{vague}騎車外出。中山路與民生路口發生車禍{TODAY_LATER}"
    assert accident_date_reason(text, locate(text)["quote"], PUB) == (None, "vague_date")


def test_da_qian_tian_alone_is_not_read_as_qian_tian():
    quote = "中山路與民生路口大前天發生車禍。"
    assert accident_date_reason(quote, quote, PUB) == (None, "vague_date")


def test_a_vague_date_in_the_quote_does_not_fall_back_to_the_text():
    quote = "中山路與民生路口前晚發生車禍。"
    assert accident_date_reason(f"{quote}騎士今天不治。", quote, PUB) == (None, "vague_date")


def test_a_vague_date_in_the_quote_wins_over_a_day_word_in_the_same_quote():
    quote = "中山路與民生路口前晚發生車禍，騎士今天不治。"
    assert accident_date_reason(f"記者報導。{quote}", quote, PUB) == (None, "vague_date")


def test_without_a_date_word_in_the_quote_a_vague_date_in_the_text_makes_it_unknown():
    quote = "中山路與民生路口發生車禍。"
    assert accident_date_reason(f"{quote}騎士22日送醫，今天不治。", quote, PUB) == (None, "vague_date")


# edbc952-3：日期詞先拿掉再找推不出的寫法，「今日前往」的「日前」不算
def test_a_day_word_is_taken_out_before_looking_for_a_vague_date():
    text = "騎士今日前往上班，今天上午在中山路與民生路口被撞。"
    assert accident_date_reason(text, locate(text)["quote"], PUB) == ("2026-09-22", None)


# 內文不去掉媒體名，「今日新聞」靠「今日」後面接「新聞」不算日期詞擋住，兩種來源結果相同
@pytest.mark.parametrize("source", ["title_summary", "body"])
def test_the_media_name_after_the_title_is_not_a_date_word(source):
    text = "男騎士自撞電桿不治 - NOWnews今日新聞\n中山路與民生路口發生車禍，機車騎士送醫不治。"
    loc = locate(text, source=source)
    assert accident_date_reason(text, loc["quote"], "2026-09-24T02:00:00Z", source=source) == (None, "no_date_word")
    title_only = "中山路與民生路口車禍 - NOWnews今日新聞"
    assert accident_date_reason(title_only, title_only, PUB, source=source) == (None, "no_date_word")


@pytest.mark.parametrize("text", [
    pytest.param("中山路與民生路口發生車禍，機車騎士送醫不治。\n（圖／NOWnews今日新聞）", id="圖說"),
    pytest.param("騎士自撞電桿不治\n騎士自撞電桿不治  NOWnews今日新聞\n中山路與民生路口發生車禍。", id="Google News 的摘要"),
])
def test_jinri_followed_by_xinwen_is_a_media_name_not_today(text):
    assert accident_date_reason(text, locate(text)["quote"], PUB) == (None, "no_date_word")


def test_only_the_title_line_loses_what_follows_a_dash():
    text = "中山路與民生路口發生車禍。\n警方表示 - 騎士22日送醫，今天不治。"
    assert accident_date_reason(text, locate(text)["quote"], PUB, source="title_summary") == (None, "vague_date")


# 8285921-1：媒體名裡的推不出的寫法不算；標題只去掉最後一個「 - 」之後的字，前面的副標照看。
# 提案 2026-12-06：只有退回標題＋摘要時第一行才是標題；抓到的內文什麼都不去掉
@pytest.mark.parametrize("title, source, want", [
    pytest.param("騎士自撞送醫 - 週末快報", "title_summary", ("2026-09-22", None), id="媒體名裡的週末不算"),
    pytest.param("騎士自撞送醫 - 週末快報", "body", (None, "vague_date"), id="內文的週末照看"),
    pytest.param("騎士自撞送醫 - 前晚車禍 - 好報", "title_summary", (None, "vague_date"), id="最後一個連字號之前的副標照看"),
    pytest.param("騎士自撞送醫 - 前晚車禍 - 好報", "body", (None, "vague_date"), id="內文每一段都照看"),
])
def test_the_title_line_loses_only_the_media_name_before_the_vague_check(title, source, want):
    text = f"{title}\n中山路與民生路口今天發生車禍，騎士送醫。"
    assert accident_date_reason(text, locate(text)["quote"], PUB, source=source) == want


@pytest.mark.parametrize("source, want", [pytest.param("title_summary", ("2026-09-21", None), id="標題的媒體名去掉"),
                                          pytest.param("body", (None, "conflicting_dates"), id="內文不去掉")])
def test_a_title_quote_loses_its_media_name_before_the_day_words_are_read(source, want):
    text = "中山路與民生路口昨天車禍 - 今天快報\n騎士送醫後不治。"
    loc = locate(text, source=source)
    assert loc["quote"] == "中山路與民生路口昨天車禍 - 今天快報"
    assert accident_date_reason(text, loc["quote"], PUB, source=source) == want


# 第一行的「 - 」之後是原句時，原句不在去掉媒體名的全文裡，原句自己的推不出的寫法照樣要看
@pytest.mark.parametrize("source", ["title_summary", "body"])
def test_a_vague_date_in_a_quote_after_a_dash_on_the_first_line_is_still_seen(source):
    text = "副題 - 記者報導。中山路與民生路口22日發生車禍，警方今天表示仍在調查。"
    assert accident_date_reason(text, locate(text)["quote"], PUB, source=source) == (None, "vague_date")


@pytest.mark.parametrize("source", ["title_summary", "body"])
def test_a_body_quote_keeps_what_follows_a_dash(source):
    text = "騎士送醫後不治\n中山路與民生路口昨天發生車禍 - 騎士今天不治。"
    assert accident_date_reason(text, locate(text)["quote"], PUB, source=source) == (None, "conflicting_dates")


# 原句只在結尾是媒體名時才去掉它；內文句子裡別的「 - 」之後的日期詞照看
@pytest.mark.parametrize("source", ["title_summary", "body"])
def test_a_day_word_after_a_dash_that_is_not_the_media_name_is_kept(source):
    text = "騎士送醫 - 好報\n中山路與民生路口發生車禍 - 騎士今天送醫。"
    assert accident_date_reason(text, locate(text)["quote"], PUB, source=source) == ("2026-09-22", None)


# dea9c49-3（提案 2026-12-06）：標題行最後一個「 - 」之後的媒體名，結尾在後面哪一行都去掉；內文不去
@pytest.mark.parametrize("text, source, want", [
    pytest.param("中山路與民生路口昨天車禍 - 今日快報\n中山路與民生路口昨天車禍 - 今日快報", "title_summary",
                 ("2026-09-21", None), id="摘要重複標題"),
    pytest.param("中山路與民生路口昨天車禍 - 今日快報\n中山路與民生路口昨天車禍 - 今日快報", "body",
                 (None, "conflicting_dates"), id="內文不去"),
    pytest.param("中山路與民生路口昨天車禍 - 今日快報\n中山路與民生路口昨天車禍  今日快報", "title_summary",
                 ("2026-09-21", None), id="摘要用兩個空白接媒體名"),
    pytest.param("騎士自撞送醫 - 今日快報\n中山路與民生路口昨天發生車禍 - 今日快報", "title_summary",
                 ("2026-09-21", None), id="原句是後面那一行"),
    pytest.param("騎士自撞送醫 - 今日快報\n中山路與民生路口昨天發生車禍，今日快報記者追蹤。", "title_summary",
                 (None, "conflicting_dates"), id="不在行尾的不去"),
    pytest.param("中山路與民生路口昨天車禍 - 今天快報 \n騎士送醫後不治。", "title_summary", ("2026-09-21", None),
                 id="標題結尾有空白"),
])
def test_the_media_name_is_cut_wherever_it_ends_a_line(text, source, want):
    loc = locate(text, source=source)
    assert accident_date_reason(text, loc["quote"], PUB, source=source) == want


# edbc952-2：標題行沒有「 - 」就沒有媒體名，不會把整個標題行當成媒體名去掉
def test_a_title_line_without_a_dash_has_no_media_name():
    text = "騎士22日被撞送醫\n中山路與民生路口今天發生車禍，騎士送醫。"
    loc = locate(text, source="title_summary")
    assert accident_date_reason(text, loc["quote"], PUB, source="title_summary") == (None, "vague_date")


# 提案 2026-12-06：抓到的內文第一段不是標題，「 - 」之後的推不出的寫法照看（不寫來源就是 body）
def test_a_dash_in_a_fetched_body_does_not_hide_a_vague_date():
    text = "記者報導 - 騎士22日晚間騎車外出。中山路與民生路口發生車禍，警方今天表示仍在調查。"
    quote = locate(text)["quote"]
    assert accident_date_reason(text, quote, PUB, source="body") == (None, "vague_date")
    assert accident_date_reason(text, quote, PUB) == (None, "vague_date")


@pytest.mark.parametrize("source, want", [pytest.param("title_summary", "2026-09-22", id="標題的媒體名去掉"),
                                          pytest.param("body", None, id="內文不去掉")])
def test_accident_facts_passes_the_source_on(source, want):
    text = "騎士自撞送醫 - 週末快報\n中山路與民生路口今天發生車禍，騎士送醫。"
    assert accident_facts(text, locate(text)["quote"], PUB, source=source)["date"] == want
    assert accident_facts(text, locate(text)["quote"], PUB)["date"] is None


# 已知限制：通訊社的電頭（「台北22日電」）在原句裡時，旁邊有「今天」也是未知
def test_known_limit_a_wire_dateline_in_the_quote_makes_the_date_unknown():
    text = "（記者王小明台北22日電）台北市中山路與民生路口今天上午發生車禍，機車騎士送醫不治。"
    assert accident_date_reason(text, locate(text)["quote"], PUB) == (None, "vague_date")


@pytest.mark.parametrize("text, published, want", [
    pytest.param("中山路與民生路口今天發生車禍。", PUB, ("2026-09-22", None), id="推得出"),
    pytest.param("中山路與民生路口今天發生車禍。", None, (None, "no_published"), id="沒有發布時間"),
    pytest.param("中山路與民生路口今天發生車禍。", "不是時間", (None, "bad_published"), id="讀不懂的發布時間"),
    pytest.param("中山路與民生路口發生車禍。", PUB, (None, "no_date_word"), id="沒有日期詞"),
    pytest.param("中山路與民生路口昨天發生車禍，今天不治。", PUB, (None, "conflicting_dates"), id="日期詞衝突"),
    pytest.param("騎士昨（31）日晚間被撞。", "2026-10-01T02:00:00+00:00", (None, "no_such_day"), id="上個月沒有那一天"),
    pytest.param("騎士昨（31）日被撞，今天不治。", "2026-10-01T02:00:00+00:00", (None, "no_such_day"), id="沒有那一天優先於衝突"),
    pytest.param("中山路與民生路口22日發生車禍。", PUB, (None, "vague_date"), id="有推不出的日期寫法"),
])
def test_an_unknown_date_says_why(text, published, want):
    assert accident_date_reason(text, text, published) == want


@pytest.mark.parametrize("text, want", [
    ("今天傍晚5時18分許發生車禍。", "17:18"), ("今天17時18分發生車禍。", "17:18"), ("晚間9點發生車禍。", "21:00"),
    ("下午3時半發生車禍。", "15:30"), ("凌晨2時10分發生車禍。", "02:10"), ("中午12時發生車禍。", "12:00"),
    ("下午12時30分發生車禍。", "12:30"), ("晚上8時發生車禍。", "20:00"), ("上午8時發生車禍。", "08:00"),
    ("今天傍晚發生車禍。", "傍晚"), ("昨天深夜發生車禍。", "深夜"), ("昨天發生車禍。", None),
])
def test_time_is_a_clock_or_a_part_of_the_day(text, want):
    assert accident_time(text, None) == want


@pytest.mark.parametrize("word", ["凌晨", "清晨", "早上", "上午", "中午", "下午", "傍晚", "晚上", "晚間", "深夜", "半夜", "夜間"])
def test_each_part_of_the_day_has_a_sentence_of_its_own(word):
    assert accident_time(f"昨天{word}發生車禍。", None) == word


def test_a_number_before_dian_that_is_not_a_clock_falls_back_to_the_part_of_the_day():
    assert accident_time("駕駛違規累計50點，今天傍晚發生車禍。", None) == "傍晚"


def test_time_from_the_quote_first():
    quote = "中山路與民生路口今天傍晚發生車禍。"
    assert accident_time(f"記者8時趕到。{quote}", quote) == "傍晚"


# 新聞的車種詞 → 警方當事者的車種（大類別，或「大類別/子類別」）；不在表上的詞不抽
VEHICLE_TABLE = {
    "機車": {"機車"}, "摩托車": {"機車"}, "重機": {"機車"},
    "汽車": {"小客車(含客、貨兩用)", "小貨車", "大貨車", "大客車", "曳引車", "半聯結車", "全聯結車", "特種車"},
    "轎車": {"小客車(含客、貨兩用)"}, "小客車": {"小客車(含客、貨兩用)"}, "自小客": {"小客車(含客、貨兩用)"},
    "休旅車": {"小客車(含客、貨兩用)"}, "計程車": {"小客車(含客、貨兩用)"}, "小黃": {"小客車(含客、貨兩用)"},
    "貨車": {"小貨車", "大貨車", "曳引車", "半聯結車", "全聯結車"}, "小貨車": {"小貨車"}, "大貨車": {"大貨車"},
    "聯結車": {"曳引車", "半聯結車", "全聯結車"}, "曳引車": {"曳引車"}, "砂石車": {"大貨車", "曳引車", "半聯結車", "全聯結車"},
    "大客車": {"大客車"}, "遊覽車": {"大客車"}, "公車": {"大客車"}, "客運": {"大客車"}, "巴士": {"大客車"},
    "自行車": {"慢車"}, "腳踏車": {"慢車"}, "單車": {"慢車"}, "電動自行車": {"慢車"}, "微型電動二輪車": {"慢車"},
    "行人": {"人/行人"},
}


def test_the_vehicle_table():
    assert {w: set(k) for w, k in VEHICLE_KINDS.items()} == VEHICLE_TABLE


@pytest.mark.parametrize("word", list(VEHICLE_TABLE))
def test_each_vehicle_word_is_found(word):
    assert vehicles_in(f"現場有一輛{word}停著。") == [word]


@pytest.mark.parametrize("text, want", [
    pytest.param("機車與遊覽大客車碰撞，機車騎士送醫。", ["機車", "大客車"], id="最長的詞、重複只算一次"),
    pytest.param("一輛自小客車撞上路樹。", ["自小客"], id="自小客車"),
    pytest.param("騎士停在機車待轉區時被轎車撞上。", ["轎車"], id="機車待轉區不是機車"),
    pytest.param("警方呼籲汽機車駕駛注意。", [], id="汽機車"),
    pytest.param("機車道上一輛公車。", ["公車"], id="機車道"),
    pytest.param("騎經機車優先道時摔車。", [], id="機車優先道"),
    pytest.param("騎士騎機車行經中山路時被撞。", ["機車"], id="機車行經"),
    pytest.param("機車行駛中山路時被撞。", ["機車"], id="機車行駛"),
    pytest.param("司機車速過快撞上路樹。", [], id="司機車速"),
    pytest.param("轎車停在公車站旁。", ["轎車"], id="公車站"),
    pytest.param("公車專用道上的轎車。", ["轎車"], id="公車專用道"),
    pytest.param("客運站前的轎車。", ["轎車"], id="客運站"),
    pytest.param("自行車道旁的轎車。", ["轎車"], id="自行車道"),
    pytest.param("腳踏車道旁的轎車。", ["轎車"], id="腳踏車道"),
    pytest.param("轎車駛過行人穿越道。", ["轎車"], id="行人穿越道"),
    pytest.param("救護車將騎士送醫。", [], id="不在表上"),
])
def test_vehicles_in_text(text, want):
    assert vehicles_in(text) == want


@pytest.mark.parametrize("text, want", [
    ("車禍釀1死2傷。", (1, 2)), ("車禍造成2死。", (2, None)), ("車禍3人受傷。", (None, 3)),
    ("車禍1人死亡、2人受傷。", (1, 2)), ("車禍死亡1人，受傷2人。", (1, 2)), ("車禍一死一傷。", (1, 1)),
    ("車禍兩人受傷。", (None, 2)), ("車禍十二人受傷。", (None, 12)), ("車禍1死1重傷。", (1, 1)),
    ("車禍3人輕重傷。", (None, 3)), ("車禍2人輕傷。", (None, 2)), ("車禍2人重傷。", (None, 2)), ("車禍2輕傷。", (None, 2)),
    ("車禍2人身亡。", (2, None)), ("車禍2人喪命。", (2, None)), ("車禍2人罹難。", (2, None)), ("車禍2人不治。", (2, None)),
    ("車禍3人傷亡。", (None, None)), ("車禍1死，另有3人傷亡。", (1, None)),
])
def test_numeric_deaths_and_injuries(text, want):
    assert casualties_in(text) == want


@pytest.mark.parametrize("text", [
    "騎士送醫不治。", "騎士當場身亡。", "騎士不幸喪命。", "騎士不幸罹難。", "這起死亡車禍。", "騎士當場死亡。", "騎士宣告死亡。",
])
def test_each_death_word_without_a_number_is_one_death(text):
    assert casualties_in(text) == (1, None)


@pytest.mark.parametrize("text, want", [
    pytest.param("所幸未造成人員死亡。", (None, None), id="死亡兩字不算"),
    pytest.param("騎士受傷送醫。", (None, None), id="受傷沒有數字不算"),
    pytest.param("車禍釀2死，其中乘客送醫不治。", (2, None), id="有數字就不看詞"),
    pytest.param("車禍釀1死，晚間增為2死。", (None, None), id="兩個不同的數不猜"),
    pytest.param("車禍1人受傷，另2人受傷。", (None, None), id="受傷也一樣"),
    pytest.param("車禍1死1傷，警方說這起1死1傷的車禍。", (1, 1), id="同一個數重複"),
    pytest.param("車禍送醫。", (None, None), id="沒寫"),
])
def test_casualty_edge_cases(text, want):
    assert casualties_in(text) == want


@pytest.mark.parametrize("text, want", [
    pytest.param("車內2人當場身亡。", (None, None), id="2人當場身亡"),
    pytest.param("兩名騎士當場死亡。", (None, None), id="兩名騎士"),
    pytest.param("2人送醫後不治。", (None, None), id="送醫後不治"),
    pytest.param("機車上的兄弟雙雙不治。", (None, None), id="雙雙"),
    pytest.param("3位乘客當場罹難。", (None, None), id="位"),
    pytest.param("一名騎士送醫不治。", (1, None), id="沒緊貼的人數全是一還是算一"),
    pytest.param("1名騎士送醫不治。", (1, None), id="1名"),
    pytest.param("一位騎士送醫不治。", (1, None), id="一位"),
    pytest.param("1位騎士送醫不治。", (1, None), id="1位"),
    pytest.param("車上一人當場死亡。", (1, None), id="一人"),
    pytest.param("車上1人當場死亡。", (1, None), id="1人"),
    pytest.param("兩名騎士送醫不治。", (None, None), id="兩名送醫不治"),
    pytest.param("一名騎士與兩名乘客送醫不治。", (None, None), id="有一個二以上就未知"),
    pytest.param("一名騎士受傷送醫。", (None, 1), id="受傷也是全是一算一"),
    pytest.param("兩名騎士受傷送醫。", (None, None), id="受傷有二以上未知"),
    pytest.param("車禍釀2死，另一名乘客也不治。", (None, None), id="算一的人數跟緊貼的數不同就不猜"),
    pytest.param("車禍釀1死1傷，另有2名乘客受傷。", (1, None), id="受傷也一樣"),
    pytest.param("車禍釀1死1傷，另有2名乘客也死亡。", (None, 1), id="緊貼的數之外又有死亡的人數"),
    pytest.param("65歲男子送醫不治。", (1, None), id="年齡不是人數"),
    pytest.param("發生一起死亡車禍。", (1, None), id="一起不是人數"),
    pytest.param("2名員警到場，騎士送醫不治。", (1, None), id="別的分句的人數不算"),
    pytest.param("車禍釀1死2名乘客受傷。", (None, None), id="人數緊接在緊貼的數後面也算沒緊貼"),
])
def test_a_head_count_not_next_to_the_death_or_injury_word_is_unknown(text, want):
    assert casualties_in(text) == want


# 已知限制：沒緊貼的人數各是一、但不只一個人時照樣算一（估少，比對會是 differs，不會接錯）
def test_known_limit_two_separate_ones_still_count_as_one():
    assert casualties_in("一名騎士與一名乘客送醫不治。") == (1, None)


# 已知限制：同一分句有受傷詞與死亡詞時，沒緊貼的「一名」兩邊都算（估多受傷，比對會是 differs，不會接錯）
def test_known_limit_one_head_in_a_clause_with_both_words_counts_for_both():
    assert casualties_in("一名騎士受傷送醫後不治。") == (1, 1)


def test_jiu_si_yi_sheng_is_not_a_death():
    assert casualties_in("騎士九死一生，送醫後已無大礙。") == (None, None)


@pytest.mark.parametrize("marker", ["去年", "前年", "今年以來", "今年已", "累計", "歷年", "統計", "年來", "同期"])
def test_each_statistics_marker_keeps_its_clause_out(marker):
    assert casualties_in(f"騎士送醫不治。這個路口{marker}3人死亡、5人受傷。") == (1, None)


# 已知限制：統計的詞在前一個分句（「今年以來，」）時，後面那個分句的人數照算
def test_known_limit_a_statistics_marker_in_an_earlier_clause_is_not_seen():
    assert casualties_in("騎士送醫不治。今年以來，該路口已有3人死亡。") == (3, None)


def test_a_statistics_clause_does_not_count_its_death_words_either():
    assert casualties_in("騎士受傷送醫。今年以來已發生30起死亡車禍。") == (None, None)


def test_accident_facts_puts_the_five_together():
    text = "高雄市三民區中山路與民生路口今天傍晚5時18分發生車禍，機車與大客車碰撞，騎士送醫不治。"
    assert accident_facts(text, text, PUB) == {"date": "2026-09-22", "date_reason": None, "time": "17:18",
                                               "vehicles": ["機車", "大客車"], "deaths": 1, "injuries": None}


# ── 比對：四項都相符且只有一件才對上（T026，FR-009；data-model.md「比對結果」） ─────────────────

AT_JIURU = {"level": "intersection", "city": "高雄市", "district": "三民區", "roads": ["九如二路", "哈爾濱街"]}
JIURU_PLACE = "高雄市三民區九如二路 / 高雄市三民區哈爾濱街"


def police_event(date="2026-09-22", place=JIURU_PLACE, kinds=("機車/普通重型", "大客車/遊覽車"), deaths=1, injuries=0):
    return {"dataset": "a1_realtime", "date": date, "place": place, "deaths": deaths, "injuries": injuries,
            "parties": [{"kind": k, "action": "", "cause": ""} for k in kinds]}


def police(*events, latest="2026-10-26", earliest="2026-01-01"):
    return {"dataset": "a1_realtime", "earliest": earliest, "latest": latest, "records": list(events)}


def accident(date="2026-09-22", location=AT_JIURU, vehicles=("機車", "大客車"), deaths=1, injuries=None):
    return {"date": date, "location": location, "vehicles": list(vehicles), "deaths": deaths, "injuries": injuries}


ALL_OK = {"date": "ok", "road": "ok", "vehicle": "ok", "casualty": "ok"}


def test_four_ok_and_one_candidate_is_matched():
    ev = police_event()
    m = compare(accident(), police(ev, police_event(place="高雄市三民區九如二路100號前")))
    assert m == {"dataset": "a1_realtime", "status": "matched", "checks": ALL_OK, "candidates": 1, "event": ev}


@pytest.mark.parametrize("acc, checks", [
    pytest.param(accident(vehicles=()), {**ALL_OK, "vehicle": "unknown"}, id="車種未知"),
    pytest.param(accident(deaths=None), {**ALL_OK, "casualty": "unknown"}, id="死傷未知"),
    pytest.param(accident(vehicles=("機車", "轎車")), {**ALL_OK, "vehicle": "differs"}, id="車種不符"),
    pytest.param(accident(deaths=2), {**ALL_OK, "casualty": "differs"}, id="死亡不符"),
    pytest.param(accident(injuries=1), {**ALL_OK, "casualty": "differs"}, id="受傷不符"),
])
def test_unknown_or_differs_is_never_matched(acc, checks):
    m = compare(acc, police(police_event()))
    assert (m["status"], m["checks"], m["candidates"], m["event"]) == ("mismatched", checks, 1, None)


def test_two_candidates_that_both_fit_are_multiple():
    m = compare(accident(), police(police_event(), police_event()))
    assert m == {"dataset": "a1_realtime", "status": "multiple", "checks": {"date": "ok", "road": "ok"}, "candidates": 2,
                 "event": None}


# 已定 2026-12-06：縮小之後只剩一件、而那件併件時死傷或肇因不一致，當成找到多件，不看車種與死傷
@pytest.mark.parametrize("acc", [pytest.param(accident(), id="四項都會相符"),
                                 pytest.param(accident(vehicles=("轎車",), deaths=3), id="車種與死傷不符也不看")])
def test_one_candidate_whose_rows_disagree_is_multiple(acc):
    m = compare(acc, police({**police_event(), "conflict": True}))
    assert m == {"dataset": "a1_realtime", "status": "multiple", "checks": {"date": "ok", "road": "ok"}, "candidates": 1,
                 "event": None}


def test_a_disagreeing_event_that_is_narrowed_away_does_not_stop_a_match():
    ev = police_event()
    other_day = {**police_event(date="2026-09-21"), "conflict": True}
    other_place = {**police_event(place="高雄市三民區九如二路 / 高雄市三民區民族一路"), "conflict": True}
    assert compare(accident(), police(ev, other_day, other_place))["status"] == "matched"


def test_two_candidates_one_of_them_disagreeing_are_two_candidates():
    m = compare(accident(), police(police_event(), {**police_event(), "conflict": True}))
    assert (m["status"], m["candidates"]) == ("multiple", 2)


def test_unknown_date_is_mismatched_without_searching():
    m = compare(accident(date=None), police(police_event()))
    assert m == {"dataset": "a1_realtime", "status": "mismatched", "checks": {"date": "unknown"}, "candidates": 0,
                 "event": None}


def test_a_date_after_the_latest_is_no_record():
    m = compare(accident(date="2026-10-27"), police(police_event(date="2026-10-27"), latest="2026-10-26"))
    assert m == {"dataset": "a1_realtime", "status": "no_record", "checks": {}, "candidates": 0, "event": None}


def test_a_date_before_the_earliest_is_mismatched_with_the_date_unknown():
    m = compare(accident(date="2026-09-21"), police(police_event(date="2026-09-21"), earliest="2026-09-22"))
    assert m == {"dataset": "a1_realtime", "status": "mismatched", "checks": {"date": "unknown"}, "candidates": 0,
                 "event": None}


def test_the_earliest_day_itself_is_searched():
    m = compare(accident(date="2026-09-22"), police(police_event(date="2026-09-22"), earliest="2026-09-22"))
    assert m["status"] == "matched"


def test_the_latest_day_itself_is_searched():
    m = compare(accident(date="2026-10-26"), police(police_event(date="2026-10-26"), latest="2026-10-26"))
    assert m["status"] == "matched"


def test_no_candidate_says_whether_the_date_or_the_road_is_missing():
    on_other_day = compare(accident(), police(police_event(date="2026-09-21")))
    nowhere = compare(accident(), police(police_event(place="高雄市三民區九如二路 / 高雄市三民區民族一路")))
    assert (on_other_day["status"], on_other_day["checks"], on_other_day["candidates"]) == (
        "mismatched", {"date": "differs", "road": "ok"}, 0)
    assert (nowhere["status"], nowhere["checks"], nowhere["candidates"]) == ("mismatched", {"road": "differs"}, 0)


def test_city_and_district_narrow_the_candidates_when_known():
    elsewhere = police_event(place="台中市北區九如二路 / 台中市北區哈爾濱街")
    assert compare(accident(), police(police_event(), elsewhere))["status"] == "matched"
    no_admin = {**AT_JIURU, "city": None, "district": None}
    assert compare(accident(location=no_admin), police(police_event(), elsewhere))["status"] == "multiple"


def roads_at(place, roads):
    return place_has(place, {"city": None, "district": None, "roads": roads})


def test_a_bare_road_name_is_not_satisfied_by_a_district_name():
    assert not roads_at("桃園市八德區介壽路 / 桃園市八德區復興路", ["八德", "復興路"])


# 審核 aa3bd77 的重現：「信義、基隆路口」對到信義區松仁路與基隆路口那件，接錯
def test_xinyi_and_jilong_is_not_the_songren_crossing_in_xinyi_district():
    loc = locate("台北市信義區信義、基隆路口昨天上午發生車禍，轎車與機車碰撞，1人受傷。")
    acc = {**accident_facts("台北市信義區信義、基隆路口昨天上午發生車禍，轎車與機車碰撞，1人受傷。", loc["quote"],
                            "2026-09-22T01:00:00+00:00"), "location": loc}
    ev = police_event(date="2026-09-21", place="臺北市信義區松仁路 / 臺北市信義區基隆路",
                      kinds=("小客車(含客、貨兩用)/自用", "機車/普通重型"), deaths=0, injuries=1)
    m = compare(acc, police(ev))
    assert (m["status"], m["checks"]) == ("mismatched", {"road": "differs"})


# 第三輪審核的重現：地點那句的「警方今天表示」讓別的日子的事故對上發布日當天同一路口的另一件
@pytest.mark.parametrize("text", [
    pytest.param("一名騎士昨晚騎車外出。警方今天表示，事故在高雄市三民區九如二路與民族一路口，機車與大客車碰撞，騎士送醫不治。",
                 id="別句的昨晚"),
    pytest.param("高雄市三民區九如二路與民族一路口禮拜天凌晨發生車禍，機車與大客車碰撞，騎士送醫不治，警方今天表示仍在調查。",
                 id="禮拜天凌晨"),
    pytest.param("高雄市三民區九如二路與民族一路口前一晚發生車禍，機車與大客車碰撞，騎士送醫不治，警方今天表示仍在調查。",
                 id="前一晚"),
])
def test_a_reporting_today_does_not_match_a_decoy_on_the_publication_day(text):
    loc = locate(text)
    assert (loc["level"], loc["roads"]) == ("intersection", ["九如二路", "民族一路"])
    acc = {**accident_facts(text, loc["quote"], PUB), "location": loc}
    assert (acc["vehicles"], acc["deaths"]) == (["機車", "大客車"], 1)
    m = compare(acc, police(police_event(date="2026-09-22", place="高雄市三民區九如二路 / 高雄市三民區民族一路")))
    assert (m["status"], m["checks"]) == ("mismatched", {"date": "unknown"})


@pytest.mark.parametrize("place, roads, want", [
    pytest.param("臺北市信義區松仁路 / 臺北市信義區基隆路", ["信義", "基隆路"], False, id="區名不算路名"),
    pytest.param("臺北市信義區信義路五段 / 臺北市信義區基隆路一段", ["信義", "基隆路"], True, id="沒有路尾的路名後面接路尾"),
    pytest.param("臺中市南屯區公益里文心路 / 臺中市南屯區公益里五權西路", ["公益", "文心路"], False, id="里名不算路名"),
    pytest.param("臺中市南屯區公益路二段 / 臺中市南屯區文心路", ["公益", "文心路"], True, id="公益路二段"),
    pytest.param("臺北市中山區中山北路二段 / 臺北市中山區民生東路三段", ["中山", "民生東路"], True, id="方位接路，段在路尾之後"),
    pytest.param("高雄市三民區九如二路 / 高雄市三民區哈爾濱街", ["九如", "哈爾濱街"], False, id="數字接路不算"),
    pytest.param("高雄市前金區中正四路 / 高雄市前金區民生二路", ["中正", "民生二路"], False, id="中正不是中正四路"),
    pytest.param("高雄市前金區中正十路 / 高雄市前金區民生二路", ["中正", "民生二路"], False, id="中文數字的十也不算"),
    pytest.param("臺中市西屯區臺灣大道三段 / 臺中市西屯區文心路", ["台灣", "文心路"], True, id="大道"),
    pytest.param("新北市中和區中和街 / 新北市中和區永和路", ["中和", "永和路"], True, id="街"),
    pytest.param("臺北市中山區新民生路 / 臺北市中山區松江路", ["民生路", "松江路"], False, id="新民生路不是民生路"),
    pytest.param("民生路 / 松江路", ["民生路", "松江路"], True, id="字串開頭與斜線之後"),
])
def test_a_road_in_the_place_needs_a_left_edge_and_a_bare_name_needs_a_road_tail(place, roads, want):
    assert roads_at(place, roads) is want


@pytest.mark.parametrize("prefix", ["金門縣", "台中市", "臺中市南屯區", "苗栗縣三灣鄉", "彰化縣溪湖鎮", "臺中市南屯區公益里",
                                    "雲林縣莿桐鄉大美村"])
def test_each_left_edge_character_has_a_place_of_its_own(prefix):
    assert roads_at(f"{prefix}民生路 / {prefix}松江路", ["民生路", "松江路"])


# 8285921-3（已定 2026-12-06）：新聞的路名沒寫巷弄時，地點裡那條路後面緊接「數字＋巷／弄」不算含這條路
@pytest.mark.parametrize("place, roads, want", [
    pytest.param("高雄市苓雅區文化二路18巷 / 高雄市苓雅區光華一路", ["文化二路", "文化二路18巷"], False, id="巷那一邊不滿足路"),
    pytest.param("高雄市苓雅區文化二路18巷 / 高雄市苓雅區光華一路", ["文化二路", "光華一路"], False, id="阿拉伯數字的巷"),
    pytest.param("高雄市苓雅區文化二路十八巷 / 高雄市苓雅區光華一路", ["文化二路", "光華一路"], False, id="中文數字的巷"),
    pytest.param("高雄市苓雅區文化二路3弄 / 高雄市苓雅區光華一路", ["文化二路", "光華一路"], False, id="弄"),
    pytest.param("臺中市南屯區公益路二段18巷 / 臺中市南屯區大英街", ["公益路2段", "大英街"], False, id="段後面的巷"),
    pytest.param("高雄市苓雅區中正路18巷 / 高雄市苓雅區光華一路", ["中正", "光華一路"], False, id="沒有路尾的路名接路尾再接巷"),
    pytest.param("高雄市苓雅區文化二路18號 / 高雄市苓雅區光華一路", ["文化二路", "光華一路"], True, id="門牌不是巷"),
    pytest.param("高雄市苓雅區文化二路 / 高雄市苓雅區光華一路", ["文化二路", "光華一路"], True, id="沒有巷"),
    pytest.param("桃園市中壢區中央西路25巷3弄 / 桃園市中壢區中央西路", ["中央西路", "中央西路25巷"], True,
                 id="新聞寫了巷就不看後面"),
    # 提案 2026-12-06：中間隔一個段也一樣，新聞的承德路不對承德路五段18巷
    pytest.param("臺北市士林區承德路五段18巷 / 臺北市士林區中正路", ["承德路", "中正路"], False, id="段後面接巷"),
    pytest.param("臺北市士林區承德路五段十八巷 / 臺北市士林區中正路", ["承德路", "中正路"], False, id="段後面接中文數字的巷"),
    pytest.param("臺北市士林區承德路五段3弄 / 臺北市士林區中正路", ["承德路", "中正路"], False, id="段後面接弄"),
    pytest.param("高雄市苓雅區中正路一段18巷 / 高雄市苓雅區光華一路", ["中正", "光華一路"], False, id="沒有路尾的路名接段再接巷"),
    pytest.param("臺北市士林區承德路五段 / 臺北市士林區中正路", ["承德路", "中正路"], True, id="只有段"),
    pytest.param("臺北市大同區承德路三段 / 臺北市大同區民生西路", ["承德路", "民生西路"], True, id="段之後是斜線"),
    pytest.param("臺北市士林區承德路五段18號 / 臺北市士林區中正路", ["承德路", "中正路"], True, id="段後面接門牌"),
    pytest.param("臺北市士林區承德路五段18巷 / 臺北市士林區中正路", ["承德路5段", "中正路"], False, id="新聞寫了段照舊"),
    pytest.param("臺北市士林區承德路五段 / 臺北市士林區中正路", ["承德路5段", "中正路"], True, id="新聞寫了段、地點只有段"),
    # dea9c49-1：中文數字的百、零、〇各自一例
    pytest.param("高雄市苓雅區文化二路一百巷 / 高雄市苓雅區光華一路", ["文化二路", "光華一路"], False, id="一百巷"),
    pytest.param("高雄市苓雅區文化二路一百零八巷 / 高雄市苓雅區光華一路", ["文化二路", "光華一路"], False, id="一百零八巷"),
    pytest.param("高雄市苓雅區文化二路一〇八巷 / 高雄市苓雅區光華一路", ["文化二路", "光華一路"], False, id="一〇八巷"),
    # dea9c49-2：之與連字號的巷弄，段後面也一樣；門牌照樣算這條路
    pytest.param("高雄市苓雅區文化二路18之1巷 / 高雄市苓雅區光華一路", ["文化二路", "光華一路"], False, id="之巷"),
    pytest.param("高雄市苓雅區文化二路18-1巷 / 高雄市苓雅區光華一路", ["文化二路", "光華一路"], False, id="連字號巷"),
    pytest.param("高雄市苓雅區文化二路18之1弄 / 高雄市苓雅區光華一路", ["文化二路", "光華一路"], False, id="之弄"),
    pytest.param("臺北市士林區承德路五段18之1巷 / 臺北市士林區中正路", ["承德路", "中正路"], False, id="段後面的之巷"),
    pytest.param("臺北市士林區承德路五段18-1巷 / 臺北市士林區中正路", ["承德路", "中正路"], False, id="段後面的連字號巷"),
    pytest.param("高雄市苓雅區文化二路18之1號 / 高雄市苓雅區光華一路", ["文化二路", "光華一路"], True, id="之號是門牌"),
    pytest.param("高雄市苓雅區文化二路18-1號 / 高雄市苓雅區光華一路", ["文化二路", "光華一路"], True, id="連字號的門牌"),
])
def test_a_road_without_a_lane_is_not_found_inside_a_lane(place, roads, want):
    assert roads_at(place, roads) is want


# 已知限制：沒有路尾的路名後面接方位仍算同一條（中正對得到中正西路）
def test_known_limit_a_bare_road_name_followed_by_a_direction_is_the_same_road():
    assert roads_at("高雄市前金區中正西路 / 高雄市前金區民生二路", ["中正", "民生二路"])


# 8285921-4（提案，2026-12-06）：roads 是空的時不算含任何地點，第二道防線
def test_no_roads_contain_no_place():
    assert place_has(JIURU_PLACE, {"city": None, "district": None, "roads": []}) is False
    assert place_has(JIURU_PLACE, {"city": "高雄市", "district": "三民區", "roads": []}) is False


# 警方有些路口寫成「A與B路口」（11-08 的本機檔：A1 兩份 6.8～8.2% 的件、A2 十月 4.0%）：與之後也算左邊界（已定 2026-12-06）
@pytest.mark.parametrize("place, roads", [
    pytest.param("高雄市三民區九如二路與哈爾濱街口", ["九如二路", "哈爾濱街"], id="與之後的路名"),
    pytest.param("嘉義縣民雄鄉中樂村164線與文化路路口", ["文化路"], id="164線與文化路"),
])
def test_a_road_right_after_yu_in_the_police_place_is_found(place, roads):
    assert roads_at(place, roads)


@pytest.mark.parametrize("place, roads", [
    pytest.param("臺北市信義區松仁路與信義區界", ["信義", "松仁路"], id="與之後的區名"),
    pytest.param("臺中市南屯區文心路與公益里交界", ["公益", "文心路"], id="與之後的里名"),
    pytest.param("臺北市中山區松江路與新民生路口", ["民生路", "松江路"], id="與之後的新民生路"),
])
def test_yu_does_not_let_a_district_or_village_name_stand_for_a_bare_road(place, roads):
    assert not roads_at(place, roads)


@pytest.mark.parametrize("place, location, want", [
    pytest.param(JIURU_PLACE, AT_JIURU, True, id="路口兩條"),
    pytest.param("桃園市新屋區高鐵南路六段口 / 桃園市新屋區梅高路口",
                 {"city": "桃園市", "district": "新屋區", "roads": ["高鐵南路6段", "梅高路"]}, True, id="警方寫中文段"),
    pytest.param("新北市土城區明德路1段 / 新北市土城區青雲路",
                 {"city": None, "district": None, "roads": ["明德路1段", "青雲路"]}, True, id="警方寫數字段"),
    pytest.param("臺中市南屯區惠中里公益路二段 / 臺中市南屯區惠中里大英街",
                 {"city": "台中市", "district": "南屯區", "roads": ["公益路2段"]}, True, id="臺與台、路段一條"),
    pytest.param("臺北市士林區承德路五段 / 臺北市士林區中正路",
                 {"city": None, "district": None, "roads": ["承德路", "中正路"]}, True, id="新聞沒寫段"),
    pytest.param("臺北市士林區承德路 / 臺北市士林區中正路",
                 {"city": None, "district": None, "roads": ["承德路5段", "中正路"]}, False, id="警方沒寫段"),
    pytest.param("高雄市苓雅區文化二路18巷口 / 高雄市苓雅區文化二路",
                 {"city": None, "district": None, "roads": ["文化二路", "文化二路18巷"]}, True, id="巷"),
    pytest.param(JIURU_PLACE, {**AT_JIURU, "roads": ["九如二路", "民族一路"]}, False, id="少一條路"),
    pytest.param(JIURU_PLACE, {**AT_JIURU, "city": "台中市"}, False, id="縣市不同"),
    pytest.param(JIURU_PLACE, {**AT_JIURU, "district": "苓雅區"}, False, id="區不同"),
])
def test_place_has_every_road_and_the_known_admin_units(place, location, want):
    assert place_has(place, location) is want


@pytest.mark.parametrize("vehicles, kinds, want", [
    pytest.param(["遊覽車"], ["大客車/遊覽車"], "ok", id="大類別對到子類別"),
    pytest.param(["行人"], ["機車/普通重型", "人/行人"], "ok", id="行人"),
    pytest.param(["行人"], ["機車/普通重型", "人/乘客"], "differs", id="乘客不是行人"),
    pytest.param(["機車"], ["機車/普通重型", "大客車/遊覽車"], "ok", id="只核新聞寫到的"),
    pytest.param(["推土機"], ["機車/普通重型"], "unknown", id="不在表上的詞"),
    pytest.param(["推土機", "機車"], ["機車/普通重型"], "unknown", id="不在表上的詞加對得到的詞"),
    pytest.param(["推土機", "轎車"], ["機車/普通重型"], "differs", id="不符優先於未知"),
    pytest.param(["機車"], [""], "differs", id="沒有車種的當事者對不到"),
    pytest.param(["機車"], ["機車人/普通"], "differs", id="大類別要整個相同"),
    pytest.param([], ["機車/普通重型"], "unknown", id="沒寫車種"),
])
def test_vehicle_check(vehicles, kinds, want):
    assert vehicle_check(vehicles, [{"kind": k} for k in kinds]) == want


@pytest.mark.parametrize("deaths, injuries, want", [
    (1, 0, "ok"), (1, None, "ok"), (None, 0, "ok"), (None, None, "unknown"), (2, None, "differs"), (None, 3, "differs"),
    (1, 3, "differs"),
])
def test_casualty_check_only_checks_what_the_news_wrote(deaths, injuries, want):
    assert casualty_check(deaths, injuries, {"deaths": 1, "injuries": 0}) == want


@pytest.mark.parametrize("checks, want", [
    ({"date": "unknown"}, "mismatched_unknown_only"),
    ({**ALL_OK, "vehicle": "unknown", "casualty": "unknown"}, "mismatched_unknown_only"),
    ({**ALL_OK, "vehicle": "unknown", "casualty": "differs"}, "mismatched_differs"),
    ({"road": "differs"}, "mismatched_differs"),
])
def test_mismatched_splits_into_differs_and_unknown_only(checks, want):
    assert mismatch_kind({"status": "mismatched", "checks": checks}) == want
