"""The shared data dictionary, unit handling and the five industry packs. Expected values are worked out by hand."""
from __future__ import annotations

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import shoir_data_dictionary as dictionary
from shoir_data_dictionary import match_column, pack_report, to_canonical


@pytest.mark.parametrize("name, field", [
    ("Downtime (min)", "downtime"), ("Item Cost", "unit_cost_or_cost"), ("Department", "unmapped"), ("Impartial", "unmapped"),
    ("Party", "unmapped"), ("Rule", "unmapped"), ("Suitcase", "unmapped"), ("Resource", "unmapped"), ("Residue", "unmapped"),
    ("Factual", "unmapped"), ("Order Qty", "demand_qty"), ("orderQty", "demand_qty"), ("Order No", "order_id"),
    ("Required Date", "due_date"), ("Date of order", "timestamp"), ("Machine ID", "machine"), ("SKUs", "sku"),
    ("cost per unit", "unit_cost"), ("Work-Centre", "machine"), ("", "unmapped"), (7, "unmapped"),
])
def test_whole_words_decide_what_a_column_means(name, field):
    found = match_column(name).field
    assert found in {"unit_cost", "cost"} if field == "unit_cost_or_cost" else found == field


@pytest.mark.parametrize("name, unit, note", [
    ("Downtime (h)", "h", ""), ("downtime_hours", "h", ""), ("kWh", "kWh", ""), ("Energy [MWh]", "MWh", ""),
    ("Downtime", "", "No unit"), ("Energy (kW)", "kW", "not a unit of energy"), ("Power (mW)", "mW", "not known"),
    ("Downtime (shifts)", "shifts", "not known"),
])
def test_units_are_read_from_the_name_or_reported(name, unit, note):
    match = match_column(name)
    assert match.unit == unit
    assert note in match.note and bool(match.note) == bool(note)


def test_values_are_converted_next_to_the_untouched_source():
    source = pd.DataFrame({"Machine": ["A", "B", "C"], "Downtime (h)": [1.5, "x", None], "Energy (kW)": [1, 2, 3]})
    before = source.copy(deep=True)
    result, mapping = to_canonical(source)
    pd.testing.assert_frame_equal(source, before)
    pd.testing.assert_frame_equal(result[source.columns], before)
    assert result["canonical.downtime"].iloc[0] == 90.0  # 1.5 h
    assert result["canonical.downtime"].isna().tolist() == [False, True, True]
    rules = dict(zip(mapping["Original Column"], mapping["Rule"]))
    assert "1 values could not be read" in rules["Downtime (h)"]
    assert "canonical.energy" not in result and rules["Energy (kW)"].startswith("Left out")
    assert mapping["Dictionary"].eq(dictionary.DICTIONARY_VERSION).all()


def test_two_columns_for_one_field_need_a_choice():
    source = pd.DataFrame({"Old machine": ["a"], "New machine": ["b"]})
    result, mapping = to_canonical(source)
    assert list(result.columns) == list(source.columns)
    assert mapping["Rule"].str.contains("several columns").all()
    result, _ = to_canonical(source, chosen={"Old machine": "unmapped"})
    assert result["canonical.machine"].tolist() == ["b"]
    with pytest.raises(ValueError, match="not in the dictionary"):
        to_canonical(source, chosen={"Old machine": "nonsense"})


def test_a_field_chosen_by_hand_never_guesses_a_unit():
    source = pd.DataFrame({"T1": [2.0], "T2 (h)": [2.0]})
    assert "canonical.downtime" not in to_canonical(source, chosen={"T1": "downtime"})[0]
    assert to_canonical(source, chosen={"T2 (h)": "downtime"})[0]["canonical.downtime"].tolist() == [120.0]


def test_duplicate_column_names_do_not_mix_values():
    source = pd.DataFrame([[1, "m1"], [2, "m2"]], columns=["x", "x"]).set_axis(["Machine", "Machine"], axis=1)
    result, mapping = to_canonical(source)
    assert "canonical.machine" not in result and len(mapping) == 2


PACK_DATA = {
    "Discrete manufacturing": (pd.DataFrame({"Job": ["J1", "J2"], "Press": ["P1", "P1"], "Output Qty": [180, 220], "NG Qty": [4, 6]}), 2.5),
    "Process and batch manufacturing": (pd.DataFrame({"Campaign": ["B1", "B2"], "Charge (t)": [1.0, 1.0], "Discharge (kg)": [900, 950]}), 92.5),
    "Warehouse and logistics": (pd.DataFrame({"Sales Order": ["S1", "S2"], "SKU": ["A", "B"], "Ordered Quantity": [100, 300], "Shipped Qty": [100, 260]}), 90.0),
    "Utilities and energy": (pd.DataFrame({"Feeder": ["F1", "F2"], "Outage (min)": [30, 90], "Period (h)": [10, 10]}), 90.0),
    "Healthcare operations": (pd.DataFrame({"Clinic": ["R1", "R2"], "Date": ["2026-01-01", "2026-01-02"], "Wait time (h)": [0.5, 1.0]}), 45.0),
}


@pytest.mark.parametrize("pack", dictionary.PACKS)
def test_each_pack_maps_its_own_source_layout_and_computes_its_measure(pack):
    source, expected = PACK_DATA[pack]
    canonical, mapping = to_canonical(source, pack)
    missing, measures = pack_report(canonical, pack)
    assert missing == []
    assert measures["Value"].tolist() == [pytest.approx(expected)]
    assert pack in mapping["Dictionary"].iloc[0]
    pd.testing.assert_frame_equal(canonical[source.columns], source)


def test_a_pack_changes_neither_the_general_dictionary_nor_another_pack():
    general = dictionary.dictionary_frame()
    results = {pack: to_canonical(data, pack)[0] for pack, (data, _) in PACK_DATA.items()}
    for pack in reversed(list(PACK_DATA)):
        pd.testing.assert_frame_equal(to_canonical(PACK_DATA[pack][0], pack)[0], results[pack])
    pd.testing.assert_frame_equal(dictionary.dictionary_frame(), general)
    assert match_column("Reactor").field == "unmapped"
    assert match_column("Reactor", "Warehouse and logistics").field == "unmapped"


@pytest.mark.parametrize("orders, shipped, reason", [
    ([0, 0], [0, 0], "is zero"), ([10, 10], [-1, 2], "Negative"), (["a", None], [1, 2], "No row"),
])
def test_a_measure_without_usable_data_gives_a_reason_and_no_number(orders, shipped, reason):
    canonical, _ = to_canonical(pd.DataFrame({"Ordered Quantity": orders, "Shipped Qty": shipped}), "Warehouse and logistics")
    row = pack_report(canonical, "Warehouse and logistics")[1].iloc[0]
    assert pd.isna(row["Value"]) and reason in row["Reason"]


def test_an_outage_longer_than_the_period_gives_no_availability():
    canonical, _ = to_canonical(pd.DataFrame({"Outage (h)": [30], "Period (h)": [24]}), "Utilities and energy")
    row = pack_report(canonical, "Utilities and energy")[1].iloc[0]
    assert pd.isna(row["Value"]) and "larger" in row["Reason"]


def test_every_word_of_the_dictionary_points_to_its_own_field():
    for pack in ("", *dictionary.PACKS):
        for name, item in dictionary.fields_of(pack).items():
            for word in item.words:
                assert match_column(word, pack).field == name, (pack, word)


def test_all_screens_use_the_same_dictionary():
    from shoir_160 import smart_map_columns
    from shoir_engineering_os import digital_thread_contract
    from shoir_enterprise_layer import infer_canonical_schema

    source = pd.DataFrame({"Department": ["x"], "Downtime (min)": [3], "Item Cost": [2]})
    assert smart_map_columns(source)["Canonical Field"].tolist() == ["unmapped", "downtime", "cost"]
    assert infer_canonical_schema(source) == {"maintenance_metric": "Downtime (min)", "cost_metric": "Item Cost"}
    thread = digital_thread_contract(source)
    assert thread.loc[thread["Status"] == "Mapped", "Entity"].tolist() == ["Maintenance", "Cost"]


def _screen():
    import pandas as pd
    from shoir_160 import _render_column_meaning

    _render_column_meaning(pd.DataFrame({"Feeder": ["F1"], "Outage (min)": [60], "Period (h)": [10]}), "made-up data", "fingerprint-1")


def test_the_screen_shows_the_pack_measure_and_keeps_it_on_the_next_run():
    at = AppTest.from_function(_screen, default_timeout=30).run()
    assert not at.exception
    at.selectbox(key="os160_pack").select("Utilities and energy").run()
    assert not at.exception
    assert any("made-up data only" in item.value for item in at.caption)
    for _ in range(2):
        measures = next(item.value for item in at.dataframe if "Measure" in item.value.columns)
        assert measures["Value"].tolist() == [90.0]
        at.run()
    assert not at.exception


@pytest.mark.parametrize("column", ["Downtime per day", "Downtime by day", "Downtime last day", "Downtime per hour", "Labor hours per day",
                                    "Downtime each day", "Labor hours/day", "Labor hours day", "Downtime/day",
                                    "Downtime during day", "Downtime current day", "Downtime per working day", "Downtime per 8 h", "Downtime over 24 h", "Emissions per kWh", "Downtime average day", "Downtime total day", "Power mW", "Energy (mWh)", "Energy mWh", "Power (mW)"])
def test_a_period_or_a_thousandth_is_not_taken_for_the_unit(column):
    table, mapping = dictionary.to_canonical(pd.DataFrame({column: [2.0]}))
    assert list(table.columns) == [column], mapping.to_dict("records")


def test_mega_units_are_still_converted():
    for column, expected in (("Energy (MWh)", 2000.0), ("Energy MWh", 2000.0), ("Power (MW)", 2000.0), ("Downtime (h)", 120.0), ("Downtime hours", 120.0),
                             ("Downtime in h", 120.0), ("Downtime_in_min", 2.0), ("Energy in kWh", 2.0), ("Lead time in days", 2.0), ("Machine kWh", 2.0), ("Downtime hour", 120.0), ("Labor hour", 2.0), ("Cycle time minute", 120.0), ("Energy consumption MWh", 2000.0), ("Downtime planned min", 2.0)):
        table, _ = dictionary.to_canonical(pd.DataFrame({column: [2.0]}))
        assert table.iloc[0, 1] == pytest.approx(expected), column


@pytest.mark.parametrize("values", [
    pd.Series(pd.to_timedelta(["2h", "3h"])), pd.Series(pd.to_datetime(["2026-01-01", "2026-01-02"])), pd.Series([pd.Timedelta("2h"), True], dtype=object),
    pd.Series([True, False]), pd.Series([float("inf"), float("-inf")]), pd.Series(pd.to_datetime(["2026-01-01", "2026-01-02"], utc=True)),
])
def test_values_that_are_not_numbers_become_blank_and_are_counted(values):
    table, mapping = dictionary.to_canonical(pd.DataFrame({"Downtime (h)": values}))
    assert table.iloc[:, 1].isna().all() and "2 values could not be read" in mapping["Rule"].iloc[0]


def test_numbers_without_a_finite_value_are_blank():
    assert dictionary.numbers_in(pd.Series([10**400, 1 + 2j, "3", 4], dtype=object)).tolist()[2:] == [3.0, 4.0]
    assert dictionary.numbers_in(pd.Series([10**400, 1 + 2j, "1e400"], dtype=object)).isna().all() and dictionary.numbers_in(pd.Series([1 + 2j])).isna().all()


def test_a_measure_needs_finite_numbers_and_no_row_with_more_outage_than_time():
    def measure(pack, **columns):
        return dictionary.pack_report(pd.DataFrame({dictionary.PREFIX + name: values for name, values in columns.items()}), pack)[1].iloc[0]

    warehouse, utilities = "Warehouse and logistics", "Utilities and energy"
    endless = measure(warehouse, shipped_qty=[float("inf")], demand_qty=[1.0])
    dates = pd.to_datetime(["2026-01-01"])
    for row in (endless, measure(warehouse, shipped_qty=dates, demand_qty=dates)):
        assert pd.isna(row["Value"]) and row["Reason"]
    hidden = measure(utilities, downtime=[1800.0, 0.0], period_time=[1440.0, 1440.0])
    assert pd.isna(hidden["Value"]) and "at least one row" in hidden["Reason"]
    assert measure(utilities, downtime=[144.0, 0.0], period_time=[1440.0, 1440.0])["Value"] == pytest.approx(95.0)


def test_times_are_turned_into_utc_only_when_a_person_names_the_zone():
    source = pd.DataFrame({"Timestamp": ["2026-04-03 14:30", "2026-04-03T14:30:15+01:00", "2026-04-03 14:30Z", "03/04/2026 14:30", "2026-04-03", 5, None]})
    kept, mapping = to_canonical(source)
    assert kept["canonical.timestamp"].tolist()[:6] == source["Timestamp"].tolist()[:6] and mapping["Rule"].iloc[0] == "Copied; no time zone chosen"
    result, mapping = to_canonical(source, time_zone="Asia/Riyadh")
    assert result["canonical.timestamp"].tolist() == ["2026-04-03T11:30:00Z", "2026-04-03T13:30:15Z", "2026-04-03T14:30:00Z", None, None, None, None]
    assert mapping["Rule"].iloc[0].startswith("Asia/Riyadh to UTC; 3 values are blank")
    pd.testing.assert_series_equal(result["Timestamp"], source["Timestamp"])


def test_an_hour_of_the_clock_change_is_not_guessed():
    from shoir_data_dictionary import times_in_utc

    times = pd.Series(pd.to_datetime(["2026-03-29 01:30", "2026-03-29 02:30", "2026-10-25 02:30", "2026-10-25 03:30", None]))
    result, unread = times_in_utc(times, "Europe/Berlin")  # On 29 March 02:30 does not exist, on 25 October it comes twice.
    assert result.tolist() == ["2026-03-29T00:30:00Z", None, None, "2026-10-25T02:30:00Z", None] and unread == 2


def test_a_column_of_dates_has_no_time_zone():
    from shoir_data_dictionary import times_in_utc

    result, unread = times_in_utc(pd.Series(pd.to_datetime(["2026-03-29", "2026-03-30"])), "Asia/Riyadh")
    assert result.isna().all() and unread == 2
    assert times_in_utc(pd.Series([], dtype="datetime64[ns]"), "UTC")[1] == 0
    assert times_in_utc(pd.Series(pd.to_datetime(["2026-03-29T10:00+02:00"])), "Asia/Riyadh")[0].tolist() == ["2026-03-29T08:00:00Z"]


def _times_page():
    import pandas as pd

    from shoir_160 import _render_column_meaning

    _render_column_meaning(pd.DataFrame({"Machine": ["M1"], "Timestamp": ["2026-04-03 14:30"]}), "made-up data", "fingerprint-2")


def test_the_time_zone_is_asked_for_on_the_screen_only_when_there_are_times():
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_function(_times_page, default_timeout=30).run()

    def zone():
        return next(box for box in at.selectbox if str(box.key).startswith("os160_zone_"))

    assert not at.exception and zone().value.startswith("Not known")
    zone().select("Asia/Riyadh").run()
    assert not at.exception
    assert any("Asia/Riyadh to UTC" in str(table.value.to_dict()) for table in at.dataframe)
    at = AppTest.from_function(_screen, default_timeout=30).run()
    assert not [box for box in at.selectbox if str(box.key).startswith("os160_zone_")]


def test_no_time_zone_with_a_turned_sign_is_offered():
    from shoir_data_dictionary import TIME_ZONES

    assert "Asia/Riyadh" in TIME_ZONES and not [name for name in TIME_ZONES if name.startswith("Etc/")]
