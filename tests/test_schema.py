from data.schema import ALL_COLUMNS, FEATURE_COLUMNS, LABEL_COLUMNS, METADATA_COLUMNS


def test_feature_columns_are_unique_and_complete():
    assert len(FEATURE_COLUMNS) == len(set(FEATURE_COLUMNS)) == 13


def test_predictors_exclude_metadata_and_labels():
    banned = set(METADATA_COLUMNS) | set(LABEL_COLUMNS)
    assert not banned & set(FEATURE_COLUMNS)


def test_phase_is_metadata_not_a_predictor():
    assert "phase" in METADATA_COLUMNS
    assert "phase" not in FEATURE_COLUMNS


def test_all_columns_unique():
    assert len(ALL_COLUMNS) == len(set(ALL_COLUMNS)) == 20